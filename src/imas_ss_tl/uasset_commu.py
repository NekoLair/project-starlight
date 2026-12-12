"""UE4 Commu, SNS & Song Lyrics DataTable adapter via UAssetGUI JSON.

Starlit Season stores localization and lyric DataTables in UE4.24 assets:

- Commu scripts: ``StarlitSeason/Content/Commu/Localize/**/CML_*.uasset``
  (row struct ``MD_CommuScriptLocalize``, columns ``Character`` / ``Japanese`` / ...)
- SNS / Mobile messages: ``StarlitSeason/Content/MD/SNS/Localize/idol_contact_chr_*.uasset``
  (row struct ``SNSLocalizeTableBase``, columns ``Character`` / ``Japanese`` / ...)
- Song Lyrics: ``StarlitSeason/Content/MD/Live/Lyric/MD_Lyric_Sng*.uasset``
  (row struct ``MD_Lyric``, columns ``Lyric`` / ``DisplayTime`` / ``HiddenTime``)

This module stays 100% pure Python stdlib and interoperates with ``UAssetGUI.exe``
(``tojson`` / ``fromjson``) to round-trip ``.uasset`` + ``.uexp`` files bit-for-bit.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from typing import Any

from .catalog import COMPLETED_STATUSES, TranslationCatalog, TranslationEntry

DEFAULT_UE_VERSION = "VER_UE4_24"
COMMU_STRUCT_TYPE = "MD_CommuScriptLocalize"
SNS_STRUCT_TYPE = "SNSLocalizeTableBase"
LYRICS_STRUCT_TYPE = "MD_Lyric"
DEFAULT_SOURCE_COLUMN = "Japanese"
LYRICS_TEXT_COLUMN = "Lyric"
SPEAKER_COLUMN = "Character"


@dataclass
class CommuApplyReport:
    """Summary of applying a translation catalog onto a Commu DataTable JSON."""

    table_name: str
    total_rows: int
    applied_rows: int
    untranslated_fallback_rows: int
    missing_catalog_rows: int


def uasset_to_json(
    uasset_path: str | Path,
    output_json: str | Path,
    uassetgui_exe: str | Path,
    *,
    ue_version: str = DEFAULT_UE_VERSION,
) -> Path:
    """Invoke ``UAssetGUI.exe tojson`` to serialize a UE4 ``.uasset`` to JSON."""
    src = Path(uasset_path)
    dst = Path(output_json)
    exe = Path(uassetgui_exe)
    if not src.exists():
        raise FileNotFoundError(f"Input .uasset not found: {src}")
    if not exe.exists():
        raise FileNotFoundError(f"UAssetGUI executable not found: {exe}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [str(exe), "tojson", str(src), str(dst), ue_version],
        check=True,
        capture_output=True,
        text=True,
    )
    if not dst.exists():
        raise RuntimeError(f"UAssetGUI tojson did not produce output file: {dst}")
    return dst


def json_to_uasset(
    input_json: str | Path,
    output_uasset: str | Path,
    uassetgui_exe: str | Path,
) -> Path:
    """Invoke ``UAssetGUI.exe fromjson`` to compile a UAssetGUI JSON back to ``.uasset`` + ``.uexp``."""
    src = Path(input_json)
    dst = Path(output_uasset)
    exe = Path(uassetgui_exe)
    if not src.exists():
        raise FileNotFoundError(f"Input UAssetGUI JSON not found: {src}")
    if not exe.exists():
        raise FileNotFoundError(f"UAssetGUI executable not found: {exe}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [str(exe), "fromjson", str(src), str(dst)],
        check=True,
        capture_output=True,
        text=True,
    )
    if not dst.exists():
        raise RuntimeError(f"UAssetGUI fromjson did not produce output file: {dst}")
    return dst


def _find_datatable_export(asset_data: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Return ``(table_object_name, rows)`` from the first DataTableExport."""
    exports = asset_data.get("Exports")
    if not isinstance(exports, list):
        raise ValueError("Invalid UAssetGUI JSON: missing 'Exports' list.")

    for export in exports:
        if not isinstance(export, dict):
            continue
        table = export.get("Table")
        if isinstance(table, dict) and isinstance(table.get("Data"), list):
            table_name = str(export.get("ObjectName") or "CommuTable")
            return table_name, table["Data"]

    raise ValueError("No DataTableExport with Table.Data found in UAssetGUI JSON.")


def _find_row_property(row: dict[str, Any], prop_name: str) -> dict[str, Any] | None:
    props = row.get("Value")
    if not isinstance(props, list):
        return None
    for prop in props:
        if isinstance(prop, dict) and prop.get("Name") == prop_name:
            return prop
    return None


def extract_commu_catalog_from_data(
    asset_data: dict[str, Any],
    *,
    category: str = "",
    description: str = "",
    source_column: str = DEFAULT_SOURCE_COLUMN,
    speaker_column: str = SPEAKER_COLUMN,
    table_kind: str = "Commu",
) -> TranslationCatalog:
    """Extract a ``TranslationCatalog`` from parsed UAssetGUI Commu/SNS DataTable JSON."""
    table_name, rows = _find_datatable_export(asset_data)
    cat_name = category or table_name.lower()
    cat_desc = description or f"Extracted from UE4 {table_kind} DataTable {table_name} ({len(rows)} rows)."

    entries: list[TranslationEntry] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_key = str(row.get("Name") or "")
        if not row_key:
            continue

        src_prop = _find_row_property(row, source_column)
        if src_prop is None:
            continue
        raw_source = src_prop.get("Value")
        source_text = "" if raw_source is None else str(raw_source)

        speaker_text = ""
        spk_prop = _find_row_property(row, speaker_column)
        if spk_prop is not None and spk_prop.get("Value") is not None:
            speaker_text = str(spk_prop["Value"])

        context_text = ""
        disp_prop = _find_row_property(row, "DisplayTime")
        hide_prop = _find_row_property(row, "HiddenTime")
        if (
            disp_prop is not None
            and hide_prop is not None
            and isinstance(disp_prop.get("Value"), (int, float))
            and isinstance(hide_prop.get("Value"), (int, float))
        ):
            context_text = f"{float(disp_prop['Value']):.2f}s-{float(hide_prop['Value']):.2f}s"

        entries.append(
            TranslationEntry(
                namespace=table_name,
                key=row_key,
                source=source_text,
                target="",
                status="untranslated",
                speaker=speaker_text,
                context=context_text,
            )
        )

    return TranslationCatalog(
        category=cat_name,
        description=cat_desc,
        entries=entries,
    )


def extract_commu_catalog(
    uasset_json_path: str | Path,
    *,
    category: str = "",
    description: str = "",
    source_column: str = DEFAULT_SOURCE_COLUMN,
    table_kind: str = "Commu",
) -> TranslationCatalog:
    """Load a UAssetGUI JSON file and extract its Commu/SNS DataTable into a catalog."""
    path = Path(uasset_json_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    return extract_commu_catalog_from_data(
        data,
        category=category or path.stem.lower(),
        description=description,
        source_column=source_column,
        table_kind=table_kind,
    )


def apply_commu_catalog_to_data(
    asset_data: dict[str, Any],
    catalog: TranslationCatalog,
    *,
    target_column: str = DEFAULT_SOURCE_COLUMN,
    include_draft: bool = False,
) -> tuple[dict[str, Any], CommuApplyReport]:
    """Return a modified copy of ``asset_data`` with translated strings injected."""
    updated = copy.deepcopy(asset_data)
    table_name, rows = _find_datatable_export(updated)

    by_ns_key: dict[tuple[str, str], TranslationEntry] = {}
    by_key: dict[str, TranslationEntry] = {}
    for entry in catalog.entries:
        by_ns_key[(entry.namespace, entry.key)] = entry
        by_key.setdefault(entry.key, entry)

    allowed_statuses = set(COMPLETED_STATUSES)
    if include_draft:
        allowed_statuses.add("draft")

    applied = 0
    fallback = 0
    missing = 0

    for row in rows:
        if not isinstance(row, dict):
            continue
        row_key = str(row.get("Name") or "")
        entry = by_ns_key.get((table_name, row_key)) or by_key.get(row_key)
        if entry is None:
            missing += 1
            continue

        if entry.status in allowed_statuses and entry.target:
            prop = _find_row_property(row, target_column)
            if prop is not None:
                prop["Value"] = entry.target
                applied += 1
                continue
        fallback += 1

    report = CommuApplyReport(
        table_name=table_name,
        total_rows=len(rows),
        applied_rows=applied,
        untranslated_fallback_rows=fallback,
        missing_catalog_rows=missing,
    )
    return updated, report


def apply_commu_catalog(
    uasset_json_path: str | Path,
    catalog: TranslationCatalog,
    output_json_path: str | Path,
    *,
    target_column: str = DEFAULT_SOURCE_COLUMN,
    include_draft: bool = False,
) -> CommuApplyReport:
    """Apply a ``TranslationCatalog`` to a UAssetGUI JSON file and write the updated JSON."""
    src = Path(uasset_json_path)
    dst = Path(output_json_path)
    data = json.loads(src.read_text(encoding="utf-8"))
    updated, report = apply_commu_catalog_to_data(
        data,
        catalog,
        target_column=target_column,
        include_draft=include_draft,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def extract_field_keyed_catalog_from_data(
    asset_data: dict[str, Any],
    *,
    columns: list[str],
    category: str = "",
    description: str = "",
    table_kind: str = "MiscMD",
    skip_empty: bool = True,
) -> TranslationCatalog:
    """Extract a multi-column field-keyed ``TranslationCatalog`` (keys: ``<row>.<col>``)."""
    table_name, rows = _find_datatable_export(asset_data)
    cat_name = category or table_name.lower()
    cat_desc = description or f"Extracted from UE4 {table_kind} DataTable {table_name} ({len(rows)} rows)."

    entries: list[TranslationEntry] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_key = str(row.get("Name") or "")
        if not row_key:
            continue
        for col in columns:
            prop = _find_row_property(row, col)
            if prop is None:
                continue
            raw_val = prop.get("Value")
            source_text = "" if raw_val is None else str(raw_val)
            if skip_empty and not source_text:
                continue
            entries.append(
                TranslationEntry(
                    namespace=table_name,
                    key=f"{row_key}.{col}",
                    source=source_text,
                    target="",
                    status="untranslated",
                )
            )

    return TranslationCatalog(
        category=cat_name,
        description=cat_desc,
        entries=entries,
    )


def extract_field_keyed_catalog(
    uasset_json_path: str | Path,
    *,
    columns: list[str],
    category: str = "",
    description: str = "",
    table_kind: str = "MiscMD",
    skip_empty: bool = True,
) -> TranslationCatalog:
    """Load a UAssetGUI JSON file and extract specified columns as ``<row>.<col>`` entries."""
    path = Path(uasset_json_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    return extract_field_keyed_catalog_from_data(
        data,
        columns=columns,
        category=category or path.stem.lower(),
        description=description,
        table_kind=table_kind,
        skip_empty=skip_empty,
    )


def apply_field_keyed_catalog_to_data(
    asset_data: dict[str, Any],
    catalog: TranslationCatalog,
    *,
    include_draft: bool = False,
) -> tuple[dict[str, Any], CommuApplyReport]:
    """Apply a field-keyed ``TranslationCatalog`` (keys: ``<row>.<col>``) onto a DataTable JSON.

    Only rows and columns explicitly referenced by completed catalog entries are modified;
    all other rows and columns remain untouched.
    """
    updated = copy.deepcopy(asset_data)
    table_name, rows = _find_datatable_export(updated)

    rows_by_name: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("Name"):
            rows_by_name[str(row["Name"])] = row

    allowed_statuses = set(COMPLETED_STATUSES)
    if include_draft:
        allowed_statuses.add("draft")

    applied = 0
    fallback = 0
    missing = 0

    for entry in catalog.entries:
        if "." not in entry.key:
            missing += 1
            continue
        row_key, col_name = entry.key.rsplit(".", 1)
        row = rows_by_name.get(row_key)
        if row is None:
            missing += 1
            continue
        prop = _find_row_property(row, col_name)
        if prop is None:
            missing += 1
            continue
        if entry.status in allowed_statuses and entry.target:
            prop["Value"] = entry.target
            applied += 1
        else:
            fallback += 1

    report = CommuApplyReport(
        table_name=table_name,
        total_rows=len(catalog.entries),
        applied_rows=applied,
        untranslated_fallback_rows=fallback,
        missing_catalog_rows=missing,
    )
    return updated, report


def apply_field_keyed_catalog(
    uasset_json_path: str | Path,
    catalog: TranslationCatalog,
    output_json_path: str | Path,
    *,
    include_draft: bool = False,
) -> CommuApplyReport:
    """Apply a field-keyed ``TranslationCatalog`` to a UAssetGUI JSON file and write output."""
    src = Path(uasset_json_path)
    dst = Path(output_json_path)
    data = json.loads(src.read_text(encoding="utf-8"))
    updated, report = apply_field_keyed_catalog_to_data(
        data,
        catalog,
        include_draft=include_draft,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
