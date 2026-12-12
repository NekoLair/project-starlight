"""Patch build pipeline: compiles catalogs into UE4 `.locres` staging tree, manifest, and `.pak`/`.sig`."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from .catalog import (
    COMPLETED_STATUSES,
    TranslationCatalog,
    compute_stats,
    load_all_catalogs,
    load_catalog,
    locres_entries_from_catalogs,
)
from .font_patch import CompiledFontAsset, stage_font_overrides
from .locres import VERSION_OPTIMIZED, write_locres
from .uasset_commu import (
    DEFAULT_SOURCE_COLUMN,
    DEFAULT_UE_VERSION,
    LYRICS_TEXT_COLUMN,
    apply_commu_catalog,
    apply_field_keyed_catalog,
    json_to_uasset,
    uasset_to_json,
)
from .validator import load_glossary, validate_catalogs


@dataclass
class CompiledLocres:
    target: str
    relative_path: str
    path: Path
    entries_compiled: int
    size_bytes: int
    sha256: str


@dataclass
class CompiledCommuAsset:
    table_name: str
    relative_path: str
    path: Path
    rows_total: int
    rows_translated: int
    size_bytes: int
    sha256: str


@dataclass
class BuildResult:
    staging_dir: Path
    locres_path: Path
    manifest_path: Path
    meta_ini_path: Path
    pak_path: Path | None
    entries_compiled: int
    locres_sha256: str
    stats: dict[str, Any]
    warnings: list[str]
    locres_files: list[CompiledLocres] = field(default_factory=list)
    commu_files: list[CompiledCommuAsset] = field(default_factory=list)
    sns_files: list[CompiledCommuAsset] = field(default_factory=list)
    lyrics_files: list[CompiledCommuAsset] = field(default_factory=list)
    misc_md_files: list[CompiledCommuAsset] = field(default_factory=list)
    font_files: list[CompiledFontAsset] = field(default_factory=list)
    sig_path: Path | None = None


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def load_project_config(config_path: str | Path = "config/project.json") -> dict[str, Any]:
    path = Path(config_path)
    config = json.loads(path.read_text(encoding="utf-8"))
    local_override = path.parent / "local.json"
    if local_override.exists():
        override_data = json.loads(local_override.read_text(encoding="utf-8"))
        config = _deep_merge(config, override_data)
    return config


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_mo2_meta_ini(path: Path, project_name: str, version: str) -> Path:
    content = (
        "[General]\n"
        "modID=0\n"
        f"name={project_name}\n"
        f"modName={project_name}\n"
        f"version={version}\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


def _invoke_packer(
    tool: str,
    executable: str,
    staging_dir: Path,
    pak_output: Path,
    extra_args: list[str],
) -> Path:
    pak_output.parent.mkdir(parents=True, exist_ok=True)
    tool_lower = tool.lower()
    if tool_lower == "repak":
        cmd = [executable, "pack", *extra_args, str(staging_dir), str(pak_output)]
    elif tool_lower == "unrealpak":
        filelist = pak_output.with_suffix(".filelist.txt")
        lines = []
        for file_path in sorted(staging_dir.rglob("*")):
            if file_path.is_file():
                rel = file_path.relative_to(staging_dir).as_posix()
                lines.append(f'"{file_path.resolve()}" "../../../{rel}"')
        filelist.write_text("\n".join(lines) + "\n", encoding="utf-8")
        cmd = [executable, str(pak_output), f"-Create={filelist}", *extra_args]
    else:
        raise ValueError(f"Unsupported packer tool {tool!r}; expected 'repak' or 'unrealpak'.")

    subprocess.run(cmd, check=True)
    return pak_output


def _group_catalogs_by_target(
    catalogs: list[TranslationCatalog],
    config: dict[str, Any],
) -> list[tuple[str, str, list[TranslationCatalog]]]:
    """Resolve catalogs into (target_name, relative_locres_path, catalogs) groups."""
    game_cfg = config["game"]
    targets_cfg: dict[str, dict[str, Any]] | None = game_cfg.get("locres_targets")

    if not targets_cfg:
        rel = game_cfg["locres_relative_path"]
        return [("Game", rel, catalogs)]

    ns_to_target: dict[str, str] = {}
    for target_name, meta in targets_cfg.items():
        for ns in meta.get("namespaces", []):
            ns_to_target[ns] = target_name

    grouped: dict[str, list[TranslationCatalog]] = {}
    fallback_catalogs: list[TranslationCatalog] = []

    for catalog in catalogs:
        target = catalog.locres_target if catalog.locres_target in targets_cfg else ""
        if not target and catalog.entries:
            first_ns = catalog.entries[0].namespace
            target = ns_to_target.get(first_ns, "")
        if target:
            grouped.setdefault(target, []).append(catalog)
        else:
            fallback_catalogs.append(catalog)

    results: list[tuple[str, str, list[TranslationCatalog]]] = []
    for target_name, meta in targets_cfg.items():
        cats = grouped.get(target_name, [])
        if cats:
            results.append((target_name, meta["relative_path"], cats))

    if fallback_catalogs:
        results.append(("Game", game_cfg["locres_relative_path"], fallback_catalogs))

    return results


def _datatable_cache_key(
    *,
    src_uasset: Path,
    cat_file: Path,
    target_column: str,
    field_keyed: bool,
    ue_version: str,
) -> str:
    """Compute a deterministic SHA-256 cache key for a compiled DataTable asset."""
    digest = hashlib.sha256()
    digest.update(f"v1|col={target_column}|fk={int(field_keyed)}|ue={ue_version}\0".encode("utf-8"))
    digest.update(b"uasset:")
    with src_uasset.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    src_uexp = src_uasset.with_suffix(".uexp")
    if src_uexp.exists():
        digest.update(b"\0uexp:")
        with src_uexp.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
    else:
        digest.update(b"\0no-uexp")
    digest.update(b"\0catalog:")
    with cat_file.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_copy_to_cache(src: Path, dst: Path) -> None:
    """Atomically copy ``src`` into ``dst`` inside the cache directory."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.", suffix=".tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src, tmp_path)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_json(dst: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON metadata into the cache directory."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.", suffix=".tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _compile_datatable_assets(
    *,
    root: Path,
    staging_dir: Path,
    translations_dir_rel: str | None,
    source_dir_cfg: str | None,
    uassetgui_exe: str | None,
    stage_content_root: str,
    label: str,
    ue_version: str,
    warnings: list[str],
    target_column: str = DEFAULT_SOURCE_COLUMN,
    field_keyed: bool = False,
    cache_dir: Path | None = None,
    max_workers: int | None = None,
) -> list[CompiledCommuAsset]:
    """Compile all populated Commu/SNS DataTable catalogs into ``staging_dir`` in parallel."""
    if not (translations_dir_rel and uassetgui_exe and source_dir_cfg):
        return []

    cat_dir = root / translations_dir_rel
    src_root = Path(source_dir_cfg)
    if not src_root.is_absolute():
        src_root = root / src_root
    uassetgui_path = Path(uassetgui_exe)
    if not (cat_dir.exists() and src_root.exists() and uassetgui_path.exists()):
        return []

    jobs: list[tuple[Path, Path, Path, TranslationCatalog]] = []
    for cat_file in sorted(cat_dir.rglob("*.json")):
        cat = load_catalog(cat_file)
        has_translated = any(e.status in COMPLETED_STATUSES and e.target for e in cat.entries)
        if not has_translated:
            continue
        rel_uasset = cat_file.relative_to(cat_dir).with_suffix(".uasset")
        src_uasset = src_root / rel_uasset
        if not src_uasset.exists():
            warnings.append(f"[WARN] {label} base asset missing for {cat_file.name}: {src_uasset}")
            continue
        jobs.append((cat_file, rel_uasset, src_uasset, cat))

    if not jobs:
        return []

    def _compile_job(job: tuple[Path, Path, Path, TranslationCatalog]) -> CompiledCommuAsset:
        cat_file, rel_uasset, src_uasset, cat = job
        stage_rel = Path(stage_content_root) / rel_uasset
        stage_uasset = staging_dir / stage_rel
        stage_uexp = stage_uasset.with_suffix(".uexp")

        cache_key: str | None = None
        if cache_dir is not None:
            cache_key = _datatable_cache_key(
                src_uasset=src_uasset,
                cat_file=cat_file,
                target_column=target_column,
                field_keyed=field_keyed,
                ue_version=ue_version,
            )
            cached_uasset = cache_dir / f"{cache_key}.uasset"
            cached_uexp = cache_dir / f"{cache_key}.uexp"
            cached_meta = cache_dir / f"{cache_key}.meta.json"
            if cached_uasset.exists() and cached_meta.exists():
                try:
                    meta = json.loads(cached_meta.read_text(encoding="utf-8"))
                    has_uexp = bool(meta.get("has_uexp", False))
                    if not has_uexp or cached_uexp.exists():
                        stage_uasset.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(cached_uasset, stage_uasset)
                        if has_uexp:
                            shutil.copy2(cached_uexp, stage_uexp)
                        return CompiledCommuAsset(
                            table_name=str(meta["table_name"]),
                            relative_path=stage_rel.as_posix(),
                            path=stage_uasset,
                            rows_total=int(meta["rows_total"]),
                            rows_translated=int(meta["rows_translated"]),
                            size_bytes=stage_uasset.stat().st_size,
                            sha256=_sha256_file(stage_uasset),
                        )
                except (OSError, ValueError, KeyError):
                    pass

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            base_json = tmp_dir / f"{cat_file.stem}.base.json"
            mod_json = tmp_dir / f"{cat_file.stem}.mod.json"
            uasset_to_json(src_uasset, base_json, uassetgui_path, ue_version=ue_version)
            if field_keyed:
                report = apply_field_keyed_catalog(base_json, cat, mod_json)
            else:
                report = apply_commu_catalog(base_json, cat, mod_json, target_column=target_column)
            json_to_uasset(mod_json, stage_uasset, uassetgui_path)

            if cache_dir is not None and cache_key is not None:
                cached_uasset = cache_dir / f"{cache_key}.uasset"
                cached_uexp = cache_dir / f"{cache_key}.uexp"
                cached_meta = cache_dir / f"{cache_key}.meta.json"
                _atomic_copy_to_cache(stage_uasset, cached_uasset)
                has_uexp = stage_uexp.exists()
                if has_uexp:
                    _atomic_copy_to_cache(stage_uexp, cached_uexp)
                _atomic_write_json(
                    cached_meta,
                    {
                        "table_name": report.table_name,
                        "rows_total": report.total_rows,
                        "rows_translated": report.applied_rows,
                        "has_uexp": has_uexp,
                    },
                )

            return CompiledCommuAsset(
                table_name=report.table_name,
                relative_path=stage_rel.as_posix(),
                path=stage_uasset,
                rows_total=report.total_rows,
                rows_translated=report.applied_rows,
                size_bytes=stage_uasset.stat().st_size,
                sha256=_sha256_file(stage_uasset),
            )

    default_workers = min(4, max(1, (os.cpu_count() or 2) // 2))
    worker_limit = max(1, int(max_workers)) if max_workers is not None else default_workers
    effective_workers = min(worker_limit, len(jobs))
    with ThreadPoolExecutor(max_workers=effective_workers) as pool:
        return list(pool.map(_compile_job, jobs))


def build_patch(
    *,
    project_root: str | Path = ".",
    config_path: str | Path = "config/project.json",
    output_dir: str | Path | None = None,
    locres_version: int | None = None,
    skip_validate: bool = False,
    packer_tool: str | None = None,
    packer_executable: str | None = None,
    sig_source: str | Path | None = None,
    use_cache: bool = True,
) -> BuildResult:
    root = Path(project_root).resolve()
    cfg_file = Path(config_path)
    if not cfg_file.is_absolute():
        cfg_file = root / cfg_file
    config = load_project_config(cfg_file)

    translations_dir = root / config["paths"]["translations_dir"]
    glossary_file = root / config["paths"]["glossary_file"]
    catalogs = load_all_catalogs(translations_dir)

    validation_cfg = config.get("validation", {})
    warnings: list[str] = []

    if not skip_validate:
        glossary = load_glossary(glossary_file)
        issues = validate_catalogs(
            catalogs,
            default_max_line_length=validation_cfg.get("default_max_line_length", 0),
            default_max_lines=validation_cfg.get("default_max_lines", 0),
            glossary_terms=glossary,
        )
        errors = [i for i in issues if i.severity == "error"]
        warnings = [i.format() for i in issues if i.severity == "warning"]
        if errors:
            formatted = "\n".join(e.format() for e in errors)
            raise ValueError(f"Validation failed with {len(errors)} error(s):\n{formatted}")

    build_base = Path(output_dir) if output_dir else (root / config["paths"]["build_dir"])
    if not build_base.is_absolute():
        build_base = root / build_base
    staging_dir = build_base / "staging"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    allow_untranslated = validation_cfg.get("allow_untranslated_in_build", True)
    version = locres_version or int(config.get("locres", {}).get("format_version", VERSION_OPTIMIZED))

    target_groups = _group_catalogs_by_target(catalogs, config)
    compiled_files: list[CompiledLocres] = []
    total_compiled = 0

    for target_name, rel_str, target_catalogs in target_groups:
        entries = locres_entries_from_catalogs(
            target_catalogs, allow_untranslated=allow_untranslated
        )
        if not entries:
            continue
        locres_rel = Path(rel_str)
        locres_path = staging_dir / locres_rel
        write_locres(locres_path, entries, version=version)
        sha = _sha256_file(locres_path)
        compiled_files.append(
            CompiledLocres(
                target=target_name,
                relative_path=locres_rel.as_posix(),
                path=locres_path,
                entries_compiled=len(entries),
                size_bytes=locres_path.stat().st_size,
                sha256=sha,
            )
        )
        total_compiled += len(entries)

    if not compiled_files:
        # Always produce at least an empty fallback locres when catalogs are empty.
        locres_rel = Path(config["game"]["locres_relative_path"])
        locres_path = staging_dir / locres_rel
        write_locres(locres_path, [], version=version)
        compiled_files.append(
            CompiledLocres(
                target="Game",
                relative_path=locres_rel.as_posix(),
                path=locres_path,
                entries_compiled=0,
                size_bytes=locres_path.stat().st_size,
                sha256=_sha256_file(locres_path),
            )
        )

    primary = compiled_files[0]
    stats = compute_stats(catalogs)

    tools_cfg = config.get("tools", {})
    uassetgui_exe = tools_cfg.get("uassetgui")
    uassetgui_max_workers = tools_cfg.get("uassetgui_max_workers")
    datatable_cache_dir = (build_base / ".cache" / "datatable_cache") if use_cache else None
    paths_cfg = config.get("paths", {})
    commu_cfg = config.get("commu", {})
    sns_cfg = config.get("sns", {})
    lyrics_cfg = config.get("lyrics", {})
    misc_md_cfg = config.get("misc_md", {})

    compiled_commu = _compile_datatable_assets(
        root=root,
        staging_dir=staging_dir,
        translations_dir_rel=paths_cfg.get("commu_translations_dir"),
        source_dir_cfg=commu_cfg.get("source_dir"),
        uassetgui_exe=uassetgui_exe,
        stage_content_root="StarlitSeason/Content/Commu/Localize",
        label="Commu",
        ue_version=commu_cfg.get("ue_version", DEFAULT_UE_VERSION),
        warnings=warnings,
        cache_dir=datatable_cache_dir,
        max_workers=uassetgui_max_workers,
    )

    compiled_sns = _compile_datatable_assets(
        root=root,
        staging_dir=staging_dir,
        translations_dir_rel=paths_cfg.get("sns_translations_dir"),
        source_dir_cfg=sns_cfg.get("source_dir"),
        uassetgui_exe=uassetgui_exe,
        stage_content_root="StarlitSeason/Content/MD/SNS/Localize",
        label="SNS",
        ue_version=sns_cfg.get("ue_version", commu_cfg.get("ue_version", DEFAULT_UE_VERSION)),
        warnings=warnings,
        cache_dir=datatable_cache_dir,
        max_workers=uassetgui_max_workers,
    )

    compiled_lyrics = _compile_datatable_assets(
        root=root,
        staging_dir=staging_dir,
        translations_dir_rel=paths_cfg.get("lyrics_translations_dir"),
        source_dir_cfg=lyrics_cfg.get("source_dir"),
        uassetgui_exe=uassetgui_exe,
        stage_content_root="StarlitSeason/Content/MD/Live/Lyric",
        label="Lyrics",
        ue_version=lyrics_cfg.get("ue_version", commu_cfg.get("ue_version", DEFAULT_UE_VERSION)),
        warnings=warnings,
        target_column=LYRICS_TEXT_COLUMN,
        cache_dir=datatable_cache_dir,
        max_workers=uassetgui_max_workers,
    )

    compiled_misc_md = _compile_datatable_assets(
        root=root,
        staging_dir=staging_dir,
        translations_dir_rel=paths_cfg.get("misc_md_translations_dir"),
        source_dir_cfg=misc_md_cfg.get("source_dir"),
        uassetgui_exe=uassetgui_exe,
        stage_content_root="StarlitSeason/Content/MD",
        label="MiscMD",
        ue_version=misc_md_cfg.get("ue_version", commu_cfg.get("ue_version", DEFAULT_UE_VERSION)),
        warnings=warnings,
        field_keyed=True,
        cache_dir=datatable_cache_dir,
        max_workers=uassetgui_max_workers,
    )

    compiled_fonts = stage_font_overrides(
        config.get("fonts"),
        root=root,
        staging_dir=staging_dir,
        warnings=warnings,
    )

    meta_ini_path = _write_mo2_meta_ini(
        build_base / "meta.ini",
        config["project_name"],
        config["patch_version"],
    )

    packer_cfg = config.get("packer", {})
    tool = packer_tool or packer_cfg.get("tool")
    executable = packer_executable or packer_cfg.get("executable")
    resolved_sig_src = sig_source or packer_cfg.get("sig_source")

    pak_path: Path | None = None
    sig_path: Path | None = None
    if tool and executable:
        pak_out = build_base / config["game"]["pak_filename"]
        pak_path = _invoke_packer(
            tool=tool,
            executable=executable,
            staging_dir=staging_dir,
            pak_output=pak_out,
            extra_args=list(packer_cfg.get("extra_args", [])),
        )
        if resolved_sig_src:
            src_sig = Path(resolved_sig_src)
            if src_sig.exists():
                sig_path = pak_path.with_suffix(".sig")
                shutil.copy2(src_sig, sig_path)

    manifest = {
        "project_name": config["project_name"],
        "patch_version": config["patch_version"],
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "game": config["game"],
        "locres": {
            "relative_path": primary.relative_path,
            "format_version": version,
            "entries_compiled": total_compiled,
            "size_bytes": primary.size_bytes,
            "sha256": primary.sha256,
        },
        "locres_files": [
            {
                "target": item.target,
                "relative_path": item.relative_path,
                "format_version": version,
                "entries_compiled": item.entries_compiled,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_files
        ],
        "commu_files": [
            {
                "table_name": item.table_name,
                "relative_path": item.relative_path,
                "rows_total": item.rows_total,
                "rows_translated": item.rows_translated,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_commu
        ],
        "sns_files": [
            {
                "table_name": item.table_name,
                "relative_path": item.relative_path,
                "rows_total": item.rows_total,
                "rows_translated": item.rows_translated,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_sns
        ],
        "lyrics_files": [
            {
                "table_name": item.table_name,
                "relative_path": item.relative_path,
                "rows_total": item.rows_total,
                "rows_translated": item.rows_translated,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_lyrics
        ],
        "misc_md_files": [
            {
                "table_name": item.table_name,
                "relative_path": item.relative_path,
                "rows_total": item.rows_total,
                "rows_translated": item.rows_translated,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_misc_md
        ],
        "font_files": [
            {
                "slot_name": item.slot_name,
                "relative_path": item.relative_path,
                "source_name": item.source_name,
                "normalized": item.normalized,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in compiled_fonts
        ],
        "pak_generated": str(pak_path) if pak_path else None,
        "sig_generated": str(sig_path) if sig_path else None,
        "stats": stats,
    }
    manifest_path = build_base / "patch_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return BuildResult(
        staging_dir=staging_dir,
        locres_path=primary.path,
        manifest_path=manifest_path,
        meta_ini_path=meta_ini_path,
        pak_path=pak_path,
        sig_path=sig_path,
        entries_compiled=total_compiled,
        locres_sha256=primary.sha256,
        stats=stats,
        warnings=warnings,
        locres_files=compiled_files,
        commu_files=compiled_commu,
        sns_files=compiled_sns,
        lyrics_files=compiled_lyrics,
        misc_md_files=compiled_misc_md,
        font_files=compiled_fonts,
    )
