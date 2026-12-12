"""Command-line interface for THE iDOLM@STER: STARLIT SEASON translation toolchain."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

from . import __version__
from .builder import build_patch, load_project_config
from .catalog import (
    catalog_from_locres,
    compute_stats,
    export_catalog_csv,
    import_catalog_csv,
    load_all_catalogs,
    load_catalog,
    merge_catalogs,
    save_catalog,
)
from .locres import read_locres
from .uasset_commu import (
    DEFAULT_SOURCE_COLUMN,
    DEFAULT_UE_VERSION,
    LYRICS_TEXT_COLUMN,
    apply_commu_catalog,
    apply_field_keyed_catalog,
    extract_commu_catalog,
    extract_field_keyed_catalog,
    json_to_uasset,
    uasset_to_json,
)
from .validator import load_glossary, validate_catalogs


def _render_bar(percent: float, width: int = 24) -> str:
    filled = int(round((percent / 100.0) * width))
    filled = max(0, min(width, filled))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def _cmd_inspect(args: argparse.Namespace) -> int:
    resource = read_locres(args.locres_file)
    namespaces = resource.namespaces()
    print(f"File:       {args.locres_file}")
    print(f"Version:    {resource.version}")
    print(f"Namespaces: {len(namespaces)}")
    print(f"Entries:    {len(resource.entries)}")
    for ns in namespaces[:20]:
        count = sum(1 for e in resource.entries if e.namespace == ns)
        label = ns if ns else "<default>"
        print(f"  - {label}: {count} entries")
    if len(namespaces) > 20:
        print(f"  ... ({len(namespaces) - 20} more namespaces)")
    return 0


def _cmd_extract(args: argparse.Namespace) -> int:
    resource = read_locres(args.locres_file)
    category = args.category or Path(args.locres_file).stem
    catalog = catalog_from_locres(resource, category=category)
    out = Path(args.output)
    if out.suffix.lower() == ".csv":
        export_catalog_csv(catalog, out)
    else:
        save_catalog(catalog, out)
    print(f"Extracted {len(catalog.entries)} entries to {out}")
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    existing = load_catalog(args.target_catalog)
    src_path = Path(args.source_catalog)
    if src_path.suffix.lower() == ".csv":
        incoming = import_catalog_csv(src_path, category=existing.category)
    else:
        incoming = load_catalog(src_path)

    merged, report = merge_catalogs(existing, incoming)
    save_catalog(merged, args.target_catalog)
    print(
        f"Merged into {args.target_catalog}: "
        f"+{report.added} added, ~{report.updated_fuzzy} marked fuzzy, "
        f"={report.unchanged} unchanged, {report.retained_extra} retained."
    )
    return 0


def _cmd_export_csv(args: argparse.Namespace) -> int:
    catalog = load_catalog(args.catalog)
    export_catalog_csv(catalog, args.output)
    print(f"Exported {len(catalog.entries)} entries to {args.output}")
    return 0


def _cmd_import_csv(args: argparse.Namespace) -> int:
    target = Path(args.output)
    category = args.category or target.stem
    description = args.description or f"Imported from {Path(args.csv_file).name}"
    if target.exists():
        existing = load_catalog(target)
        category = args.category or existing.category
        description = args.description or existing.description
    catalog = import_catalog_csv(args.csv_file, category=category, description=description)
    save_catalog(catalog, target)
    print(f"Imported {len(catalog.entries)} entries into {target}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    config = load_project_config(args.config)
    catalogs_dir = Path(args.translations_dir or config["paths"]["translations_dir"])
    catalogs = load_all_catalogs(catalogs_dir)
    if not catalogs:
        print(f"No translation catalogs found in {catalogs_dir}", file=sys.stderr)
        return 1

    glossary = load_glossary(config["paths"]["glossary_file"]) if args.check_glossary else None
    val_cfg = config.get("validation", {})
    issues = validate_catalogs(
        catalogs,
        default_max_line_length=val_cfg.get("default_max_line_length", 58),
        default_max_lines=val_cfg.get("default_max_lines", 3),
        glossary_terms=glossary,
    )

    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]

    for issue in issues:
        print(issue.format())

    print(
        f"Validation finished across {len(catalogs)} catalog(s): "
        f"{len(errors)} error(s), {len(warnings)} warning(s)."
    )
    if errors or (args.strict and warnings):
        return 1
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    config = load_project_config(args.config)
    catalogs_dir = Path(args.translations_dir or config["paths"]["translations_dir"])
    catalogs = load_all_catalogs(catalogs_dir)
    stats = compute_stats(catalogs)

    if args.json:
        print(json.dumps(stats, indent=2, ensure_ascii=False))
        return 0

    print(f"=== {config['project_name']} ({config['patch_version']}) ===")
    print(
        f"Overall: {_render_bar(stats['percent'])} "
        f"{stats['completed']}/{stats['total']} ({stats['percent']:.2f}%)"
    )
    by_status = stats["by_status"]
    print(
        "Status:  "
        + ", ".join(f"{k}={by_status[k]}" for k in ("proofread", "translated", "draft", "fuzzy", "untranslated"))
    )
    print("\nBy catalog:")
    for item in stats["files"]:
        print(
            f"  {item['category']:<18} {_render_bar(item['percent'], 16)} "
            f"{item['completed']:>4}/{item['total']:<4} ({item['percent']:>6.2f}%)"
        )
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    result = build_patch(
        config_path=args.config,
        output_dir=args.output_dir,
        locres_version=args.locres_version,
        skip_validate=args.skip_validate,
        packer_tool=args.packer_tool,
        packer_executable=args.packer_executable,
        sig_source=args.sig_source,
        use_cache=not args.no_cache,
    )
    for warning in result.warnings:
        print(warning)
    for compiled in result.locres_files:
        print(
            f"Built UE4 .locres [{compiled.target}]: {compiled.path} "
            f"({compiled.entries_compiled} entries, sha256={compiled.sha256[:16]}...)"
        )
    for commu in result.commu_files:
        print(
            f"Built UE4 Commu [{commu.table_name}]: {commu.path} "
            f"({commu.rows_translated}/{commu.rows_total} rows, sha256={commu.sha256[:16]}...)"
        )
    for sns in result.sns_files:
        print(
            f"Built UE4 SNS [{sns.table_name}]: {sns.path} "
            f"({sns.rows_translated}/{sns.rows_total} rows, sha256={sns.sha256[:16]}...)"
        )
    for lyric in result.lyrics_files:
        print(
            f"Built UE4 Lyrics [{lyric.table_name}]: {lyric.path} "
            f"({lyric.rows_translated}/{lyric.rows_total} rows, sha256={lyric.sha256[:16]}...)"
        )
    for misc in result.misc_md_files:
        print(
            f"Built UE4 MiscMD [{misc.table_name}]: {misc.path} "
            f"({misc.rows_translated}/{misc.rows_total} rows, sha256={misc.sha256[:16]}...)"
        )
    for font in result.font_files:
        mode = "normalized" if font.normalized else "raw"
        print(
            f"Staged UE4 Font [{font.slot_name}]: {font.path} "
            f"({font.source_name}, {mode}, sha256={font.sha256[:16]}...)"
        )
    print(f"Total entries compiled: {result.entries_compiled}")
    print(f"Manifest:               {result.manifest_path}")
    print(f"MO2 meta.ini:           {result.meta_ini_path}")
    if result.pak_path:
        print(f"Packed .pak mod:        {result.pak_path}")
        if result.sig_path:
            print(f"Paired .sig file:       {result.sig_path}")
    else:
        print(
            "Next step: Pack staging folder with repak or UnrealPak into a .pak mod, "
            "pair with a .sig file, and place in ~mods."
        )
    return 0


def _resolve_uassetgui(args: argparse.Namespace) -> str:
    if getattr(args, "uassetgui", None):
        return str(args.uassetgui)
    config = load_project_config(args.config)
    configured = config.get("tools", {}).get("uassetgui")
    if configured:
        return str(configured)
    raise ValueError(
        "UAssetGUI.exe path is required for .uasset input/output. "
        "Pass --uassetgui <path> or configure tools.uassetgui in config/local.json."
    )


def _cmd_datatable_extract(
    args: argparse.Namespace,
    *,
    table_kind: str,
    source_column: str = DEFAULT_SOURCE_COLUMN,
) -> int:
    src = Path(args.input_file)
    out = Path(args.output)
    if src.suffix.lower() == ".uasset":
        uassetgui = _resolve_uassetgui(args)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_json = Path(tmp) / f"{src.stem}.json"
            uasset_to_json(src, tmp_json, uassetgui, ue_version=args.ue_version)
            incoming = extract_commu_catalog(
                tmp_json,
                category=args.category or src.stem.lower(),
                source_column=source_column,
                table_kind=table_kind,
            )
    else:
        incoming = extract_commu_catalog(
            src,
            category=args.category or src.stem.lower(),
            source_column=source_column,
            table_kind=table_kind,
        )

    if args.merge and out.exists():
        existing = load_catalog(out)
        merged, report = merge_catalogs(existing, incoming)
        save_catalog(merged, out)
        print(
            f"Merged {table_kind} catalog {out}: "
            f"+{report.added} added, ~{report.updated_fuzzy} marked fuzzy, "
            f"={report.unchanged} unchanged, {report.retained_extra} retained."
        )
    else:
        save_catalog(incoming, out)
        print(f"Extracted {len(incoming.entries)} {table_kind} entries to {out}")
    return 0


def _cmd_commu_extract(args: argparse.Namespace) -> int:
    return _cmd_datatable_extract(args, table_kind="Commu")


def _cmd_sns_extract(args: argparse.Namespace) -> int:
    return _cmd_datatable_extract(args, table_kind="SNS")


def _cmd_lyrics_extract(args: argparse.Namespace) -> int:
    return _cmd_datatable_extract(args, table_kind="Lyrics", source_column=LYRICS_TEXT_COLUMN)


def _cmd_datatable_apply(
    args: argparse.Namespace,
    *,
    table_kind: str,
    target_column: str = DEFAULT_SOURCE_COLUMN,
) -> int:
    base = Path(args.base_file)
    catalog = load_catalog(args.catalog)
    out = Path(args.output)

    needs_uassetgui = base.suffix.lower() == ".uasset" or out.suffix.lower() == ".uasset"
    uassetgui = _resolve_uassetgui(args) if needs_uassetgui else ""

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if base.suffix.lower() == ".uasset":
            base_json = tmp_dir / f"{base.stem}.base.json"
            uasset_to_json(base, base_json, uassetgui, ue_version=args.ue_version)
        else:
            base_json = base

        if out.suffix.lower() == ".uasset":
            applied_json = tmp_dir / f"{out.stem}.applied.json"
            report = apply_commu_catalog(
                base_json,
                catalog,
                applied_json,
                target_column=target_column,
                include_draft=args.include_draft,
            )
            json_to_uasset(applied_json, out, uassetgui)
        else:
            report = apply_commu_catalog(
                base_json,
                catalog,
                out,
                target_column=target_column,
                include_draft=args.include_draft,
            )

    print(
        f"Applied {table_kind} catalog [{report.table_name}] -> {out}: "
        f"{report.applied_rows}/{report.total_rows} translated, "
        f"{report.untranslated_fallback_rows} fallback, "
        f"{report.missing_catalog_rows} missing."
    )
    return 0


def _cmd_find(args: argparse.Namespace) -> int:
    config = load_project_config(args.config)
    paths_cfg = config.get("paths", {})
    root = Path(args.config).resolve().parent.parent

    if args.translations_dir:
        search_dirs = [Path(args.translations_dir)]
    else:
        dir_keys = (
            "translations_dir",
            "commu_translations_dir",
            "sns_translations_dir",
            "lyrics_translations_dir",
            "misc_md_translations_dir",
        )
        search_dirs = []
        for dk in dir_keys:
            rel = paths_cfg.get(dk)
            if rel:
                p = Path(rel)
                if not p.is_absolute():
                    p = root / p
                if p.exists():
                    search_dirs.append(p)

    query = args.query if args.case_sensitive else args.query.lower()
    matches = 0
    truncated = False

    for base_dir in search_dirs:
        for catalog_path in sorted(base_dir.rglob("*.json")):
            catalog = load_catalog(catalog_path)
            try:
                rel_display = catalog_path.resolve().relative_to(root).as_posix()
            except ValueError:
                rel_display = catalog_path.as_posix()

            for entry in catalog.entries:
                haystacks: list[str] = []
                if args.field in ("both", "target"):
                    haystacks.append(entry.target)
                if args.field in ("both", "source"):
                    haystacks.append(entry.source)
                if args.field in ("both", "key"):
                    haystacks.append(entry.key)

                hit = any(
                    (query in h) if args.case_sensitive else (query in h.lower())
                    for h in haystacks
                )
                if not hit:
                    continue

                matches += 1
                if args.limit > 0 and matches > args.limit:
                    truncated = True
                    continue

                src_one = entry.source.replace("\r\n", "\\r\\n").replace("\n", "\\n")
                dst_one = entry.target.replace("\r\n", "\\r\\n").replace("\n", "\\n")
                print(f"[{rel_display}] {entry.key} ({entry.status})")
                print(f"  JP: {src_one}")
                print(f"  EN: {dst_one}")

    if matches == 0:
        print(f"No entries matched {args.query!r}.")
        return 1
    if truncated:
        print(f"Shown {args.limit} of {matches} matches (pass --limit 0 to show all).")
    else:
        print(f"Found {matches} matching entry(ies).")
    return 0


def _cmd_commu_apply(args: argparse.Namespace) -> int:
    return _cmd_datatable_apply(args, table_kind="Commu")


def _cmd_sns_apply(args: argparse.Namespace) -> int:
    return _cmd_datatable_apply(args, table_kind="SNS")


def _cmd_lyrics_apply(args: argparse.Namespace) -> int:
    return _cmd_datatable_apply(args, table_kind="Lyrics", target_column=LYRICS_TEXT_COLUMN)


def _cmd_misc_md_extract(args: argparse.Namespace) -> int:
    src = Path(args.input_file)
    out = Path(args.output)
    columns = [c.strip() for c in args.columns.split(",") if c.strip()]
    if src.suffix.lower() == ".uasset":
        uassetgui = _resolve_uassetgui(args)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_json = Path(tmp) / f"{src.stem}.json"
            uasset_to_json(src, tmp_json, uassetgui, ue_version=args.ue_version)
            incoming = extract_field_keyed_catalog(
                tmp_json,
                columns=columns,
                category=args.category or src.stem.lower(),
            )
    else:
        incoming = extract_field_keyed_catalog(
            src,
            columns=columns,
            category=args.category or src.stem.lower(),
        )

    if args.merge and out.exists():
        existing = load_catalog(out)
        merged, report = merge_catalogs(existing, incoming)
        save_catalog(merged, out)
        print(
            f"Merged MiscMD catalog {out}: "
            f"+{report.added} added, ~{report.updated_fuzzy} marked fuzzy, "
            f"={report.unchanged} unchanged, {report.retained_extra} retained."
        )
    else:
        save_catalog(incoming, out)
        print(f"Extracted {len(incoming.entries)} MiscMD entries to {out}")
    return 0


def _cmd_misc_md_apply(args: argparse.Namespace) -> int:
    base = Path(args.base_file)
    catalog = load_catalog(args.catalog)
    out = Path(args.output)

    needs_uassetgui = base.suffix.lower() == ".uasset" or out.suffix.lower() == ".uasset"
    uassetgui = _resolve_uassetgui(args) if needs_uassetgui else ""

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if base.suffix.lower() == ".uasset":
            base_json = tmp_dir / f"{base.stem}.base.json"
            uasset_to_json(base, base_json, uassetgui, ue_version=args.ue_version)
        else:
            base_json = base

        if out.suffix.lower() == ".uasset":
            applied_json = tmp_dir / f"{out.stem}.applied.json"
            report = apply_field_keyed_catalog(
                base_json, catalog, applied_json, include_draft=args.include_draft
            )
            json_to_uasset(applied_json, out, uassetgui)
        else:
            report = apply_field_keyed_catalog(
                base_json, catalog, out, include_draft=args.include_draft
            )

    print(
        f"Applied MiscMD catalog [{report.table_name}] -> {out}: "
        f"{report.applied_rows}/{report.total_rows} translated, "
        f"{report.untranslated_fallback_rows} fallback, "
        f"{report.missing_catalog_rows} missing."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imas-tl",
        description="THE iDOLM@STER: STARLIT SEASON English translation patch toolchain.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--config",
        default="config/project.json",
        help="Path to project.json (default: config/project.json)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect a UE4 .locres binary file")
    p_inspect.add_argument("locres_file", help="Path to .locres file")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_extract = sub.add_parser("extract", help="Extract a UE4 .locres binary to JSON or CSV")
    p_extract.add_argument("locres_file", help="Input .locres file")
    p_extract.add_argument("-o", "--output", required=True, help="Output .json or .csv path")
    p_extract.add_argument("--category", help="Catalog category name")
    p_extract.set_defaults(func=_cmd_extract)

    p_merge = sub.add_parser("merge", help="Merge newly extracted strings into a translation catalog")
    p_merge.add_argument("source_catalog", help="Newly extracted .json or .csv file")
    p_merge.add_argument("target_catalog", help="Existing translation .json file to update")
    p_merge.set_defaults(func=_cmd_merge)

    p_export = sub.add_parser("export-csv", help="Export a JSON translation catalog to CSV")
    p_export.add_argument("catalog", help="Input .json catalog")
    p_export.add_argument("output", help="Output .csv file")
    p_export.set_defaults(func=_cmd_export_csv)

    p_import = sub.add_parser("import-csv", help="Import a CSV spreadsheet back into JSON catalog")
    p_import.add_argument("csv_file", help="Input .csv file")
    p_import.add_argument("output", help="Output .json catalog")
    p_import.add_argument("--category", help="Override catalog category")
    p_import.add_argument("--description", help="Override catalog description")
    p_import.set_defaults(func=_cmd_import_csv)

    p_val = sub.add_parser("validate", help="Validate translation catalogs for QA issues")
    p_val.add_argument("--translations-dir", help="Override translations directory")
    p_val.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    p_val.add_argument(
        "--check-glossary",
        action="store_true",
        help="Check translated strings against translations/glossary.json",
    )
    p_val.set_defaults(func=_cmd_validate)

    p_stats = sub.add_parser("stats", help="Display translation progress statistics")
    p_stats.add_argument("--translations-dir", help="Override translations directory")
    p_stats.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    p_stats.set_defaults(func=_cmd_stats)

    p_build = sub.add_parser("build", help="Compile translations into a UE4 .locres staging build")
    p_build.add_argument("--output-dir", help="Override output build directory")
    p_build.add_argument(
        "--locres-version",
        type=int,
        choices=(1, 2),
        help="UE4 .locres binary version (1=Compact, 2=Optimized)",
    )
    p_build.add_argument("--skip-validate", action="store_true", help="Skip QA validation before build")
    p_build.add_argument("--packer-tool", choices=("repak", "unrealpak"), help="Optional pak tool")
    p_build.add_argument("--packer-executable", help="Path to repak or UnrealPak executable")
    p_build.add_argument("--sig-source", help="Path to base game .sig file to pair with .pak")
    p_build.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable incremental DataTable build cache and recompile all assets",
    )
    p_build.set_defaults(func=_cmd_build)

    p_cext = sub.add_parser(
        "commu-extract",
        help="Extract a UE4 Commu CML_*.uasset (or UAssetGUI JSON) into a translation catalog",
    )
    p_cext.add_argument("input_file", help="Input CML_*.uasset or UAssetGUI .json file")
    p_cext.add_argument("-o", "--output", required=True, help="Output catalog .json path")
    p_cext.add_argument("--category", help="Override catalog category name")
    p_cext.add_argument(
        "--merge",
        action="store_true",
        help="Non-destructively merge into existing output catalog if it exists",
    )
    p_cext.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset input)")
    p_cext.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_cext.set_defaults(func=_cmd_commu_extract)

    p_capp = sub.add_parser(
        "commu-apply",
        help="Apply a translated Commu catalog onto a CML_*.uasset or UAssetGUI JSON",
    )
    p_capp.add_argument("base_file", help="Base Japanese CML_*.uasset or UAssetGUI .json file")
    p_capp.add_argument("catalog", help="Translated catalog .json file")
    p_capp.add_argument("-o", "--output", required=True, help="Output .json or .uasset path")
    p_capp.add_argument(
        "--include-draft",
        action="store_true",
        help="Also apply entries with status 'draft'",
    )
    p_capp.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset I/O)")
    p_capp.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_capp.set_defaults(func=_cmd_commu_apply)

    p_sext = sub.add_parser(
        "sns-extract",
        help="Extract a UE4 SNS idol_contact_chr_*.uasset (or UAssetGUI JSON) into a translation catalog",
    )
    p_sext.add_argument("input_file", help="Input idol_contact_chr_*.uasset or UAssetGUI .json file")
    p_sext.add_argument("-o", "--output", required=True, help="Output catalog .json path")
    p_sext.add_argument("--category", help="Override catalog category name")
    p_sext.add_argument(
        "--merge",
        action="store_true",
        help="Non-destructively merge into existing output catalog if it exists",
    )
    p_sext.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset input)")
    p_sext.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_sext.set_defaults(func=_cmd_sns_extract)

    p_sapp = sub.add_parser(
        "sns-apply",
        help="Apply a translated SNS catalog onto an idol_contact_chr_*.uasset or UAssetGUI JSON",
    )
    p_sapp.add_argument("base_file", help="Base Japanese idol_contact_chr_*.uasset or UAssetGUI .json file")
    p_sapp.add_argument("catalog", help="Translated catalog .json file")
    p_sapp.add_argument("-o", "--output", required=True, help="Output .json or .uasset path")
    p_sapp.add_argument(
        "--include-draft",
        action="store_true",
        help="Also apply entries with status 'draft'",
    )
    p_sapp.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset I/O)")
    p_sapp.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_sapp.set_defaults(func=_cmd_sns_apply)

    p_lext = sub.add_parser(
        "lyrics-extract",
        help="Extract a UE4 Song Lyrics MD_Lyric_Sng*.uasset (or UAssetGUI JSON) into a catalog",
    )
    p_lext.add_argument("input_file", help="Input MD_Lyric_Sng*.uasset or UAssetGUI .json file")
    p_lext.add_argument("-o", "--output", required=True, help="Output catalog .json path")
    p_lext.add_argument("--category", help="Override catalog category name")
    p_lext.add_argument(
        "--merge",
        action="store_true",
        help="Non-destructively merge into existing output catalog if it exists",
    )
    p_lext.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset input)")
    p_lext.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_lext.set_defaults(func=_cmd_lyrics_extract)

    p_lapp = sub.add_parser(
        "lyrics-apply",
        help="Apply a translated Song Lyrics catalog onto an MD_Lyric_Sng*.uasset or UAssetGUI JSON",
    )
    p_lapp.add_argument("base_file", help="Base Japanese MD_Lyric_Sng*.uasset or UAssetGUI .json file")
    p_lapp.add_argument("catalog", help="Translated catalog .json file")
    p_lapp.add_argument("-o", "--output", required=True, help="Output .json or .uasset path")
    p_lapp.add_argument(
        "--include-draft",
        action="store_true",
        help="Also apply entries with status 'draft'",
    )
    p_lapp.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset I/O)")
    p_lapp.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_lapp.set_defaults(func=_cmd_lyrics_apply)

    p_mext = sub.add_parser(
        "misc-md-extract",
        help="Extract specified columns of a UE4 MD DataTable (.uasset or JSON) as <row>.<col> entries",
    )
    p_mext.add_argument("input_file", help="Input MD_*.uasset or UAssetGUI .json file")
    p_mext.add_argument("-o", "--output", required=True, help="Output catalog .json path")
    p_mext.add_argument(
        "--columns",
        required=True,
        help="Comma-separated column names to extract (e.g. Text_L,Text_C,Text_R,Text_Sub)",
    )
    p_mext.add_argument("--category", help="Override catalog category name")
    p_mext.add_argument(
        "--merge",
        action="store_true",
        help="Non-destructively merge into existing output catalog if it exists",
    )
    p_mext.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset input)")
    p_mext.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_mext.set_defaults(func=_cmd_misc_md_extract)

    p_mapp = sub.add_parser(
        "misc-md-apply",
        help="Apply a field-keyed (<row>.<col>) MiscMD catalog onto an MD_*.uasset or UAssetGUI JSON",
    )
    p_mapp.add_argument("base_file", help="Base Japanese MD_*.uasset or UAssetGUI .json file")
    p_mapp.add_argument("catalog", help="Translated field-keyed catalog .json file")
    p_mapp.add_argument("-o", "--output", required=True, help="Output .json or .uasset path")
    p_mapp.add_argument(
        "--include-draft",
        action="store_true",
        help="Also apply entries with status 'draft'",
    )
    p_mapp.add_argument("--uassetgui", help="Path to UAssetGUI.exe (required for .uasset I/O)")
    p_mapp.add_argument(
        "--ue-version",
        default=DEFAULT_UE_VERSION,
        help=f"UE version tag for UAssetGUI (default: {DEFAULT_UE_VERSION})",
    )
    p_mapp.set_defaults(func=_cmd_misc_md_apply)

    p_find = sub.add_parser(
        "find",
        help="Search across all translation catalogs by English text, Japanese text, or key",
    )
    p_find.add_argument("query", help="Substring to search for")
    p_find.add_argument(
        "--field",
        choices=("both", "target", "source", "key"),
        default="both",
        help="Which field(s) to search (default: both target, source, and key)",
    )
    p_find.add_argument(
        "--translations-dir",
        help="Optional single directory to search instead of all configured catalog directories",
    )
    p_find.add_argument(
        "--case-sensitive",
        action="store_true",
        help="Perform case-sensitive search",
    )
    p_find.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Maximum matches to print (0 for unlimited; default: 30)",
    )
    p_find.set_defaults(func=_cmd_find)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
