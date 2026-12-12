"""Translation catalog management (JSON/CSV I/O, merging, and progress stats)."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

from .locres import LocresEntry, LocresResource, ue4_str_crc32

VALID_STATUSES = ("untranslated", "draft", "fuzzy", "translated", "proofread")
COMPLETED_STATUSES = ("translated", "proofread")


@dataclass
class TranslationEntry:
    """Single translatable string with metadata and QA constraints."""

    namespace: str
    key: str
    source: str
    target: str = ""
    status: str = "untranslated"
    source_hash: int = 0
    speaker: str = ""
    context: str = ""
    max_length: int | None = None
    max_lines: int | None = None

    def __post_init__(self) -> None:
        if not self.source_hash and self.source:
            self.source_hash = ue4_str_crc32(self.source)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "namespace": self.namespace,
            "key": self.key,
            "source": self.source,
            "target": self.target,
            "status": self.status,
            "source_hash": self.source_hash,
        }
        if self.speaker:
            data["speaker"] = self.speaker
        if self.context:
            data["context"] = self.context
        if self.max_length is not None:
            data["max_length"] = self.max_length
        if self.max_lines is not None:
            data["max_lines"] = self.max_lines
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TranslationEntry":
        return cls(
            namespace=str(data.get("namespace", "")),
            key=str(data["key"]),
            source=str(data.get("source", "")),
            target=str(data.get("target", "")),
            status=str(data.get("status", "untranslated")),
            source_hash=int(data.get("source_hash", 0)),
            speaker=str(data.get("speaker", "")),
            context=str(data.get("context", "")),
            max_length=int(data["max_length"]) if data.get("max_length") not in (None, "") else None,
            max_lines=int(data["max_lines"]) if data.get("max_lines") not in (None, "") else None,
        )


@dataclass
class TranslationCatalog:
    """A collection of translatable strings belonging to a logical game category."""

    category: str
    description: str = ""
    entries: list[TranslationEntry] = field(default_factory=list)
    file_path: Path | None = None
    locres_target: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema_version": 1,
            "category": self.category,
            "description": self.description,
        }
        if self.locres_target:
            data["locres_target"] = self.locres_target
        data["entries"] = [entry.to_dict() for entry in self.entries]
        return data

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], file_path: Path | None = None
    ) -> "TranslationCatalog":
        entries = [TranslationEntry.from_dict(item) for item in data.get("entries", [])]
        return cls(
            category=str(data.get("category", file_path.stem if file_path else "general")),
            description=str(data.get("description", "")),
            entries=entries,
            file_path=file_path,
            locres_target=str(data.get("locres_target", "")),
        )


@dataclass
class MergeReport:
    added: int = 0
    updated_fuzzy: int = 0
    unchanged: int = 0
    retained_extra: int = 0


def load_catalog(path: str | Path) -> TranslationCatalog:
    file_path = Path(path)
    raw = json.loads(file_path.read_text(encoding="utf-8"))
    return TranslationCatalog.from_dict(raw, file_path=file_path)


def save_catalog(catalog: TranslationCatalog, path: str | Path) -> Path:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(
        json.dumps(catalog.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return file_path


def load_all_catalogs(directory: str | Path) -> list[TranslationCatalog]:
    root = Path(directory)
    if not root.exists():
        return []
    return [load_catalog(p) for p in sorted(root.rglob("*.json"))]


def catalog_from_locres(
    resource: LocresResource,
    *,
    category: str = "extracted",
    description: str = "Extracted from UE4 .locres",
) -> TranslationCatalog:
    entries = [
        TranslationEntry(
            namespace=e.namespace,
            key=e.key,
            source=e.text,
            target="",
            status="untranslated",
            source_hash=e.source_hash or ue4_str_crc32(e.text),
        )
        for e in resource.entries
    ]
    return TranslationCatalog(category=category, description=description, entries=entries)


def locres_entries_from_catalogs(
    catalogs: list[TranslationCatalog],
    *,
    allow_untranslated: bool = True,
) -> list[LocresEntry]:
    result: list[LocresEntry] = []
    for catalog in catalogs:
        for entry in catalog.entries:
            use_target = bool(entry.target) and entry.status != "untranslated"
            if use_target:
                text = entry.target
            elif allow_untranslated:
                text = entry.source
            else:
                continue
            result.append(
                LocresEntry(
                    namespace=entry.namespace,
                    key=entry.key,
                    text=text,
                    source_hash=entry.source_hash or ue4_str_crc32(entry.source),
                )
            )
    return result


def merge_catalogs(
    existing: TranslationCatalog, incoming: TranslationCatalog
) -> tuple[TranslationCatalog, MergeReport]:
    """Merge newly extracted source entries into an existing translation catalog."""
    existing_map: dict[tuple[str, str], TranslationEntry] = {
        (e.namespace, e.key): e for e in existing.entries
    }
    seen_keys: set[tuple[str, str]] = set()
    merged_entries: list[TranslationEntry] = []
    report = MergeReport()

    for inc in incoming.entries:
        uid = (inc.namespace, inc.key)
        seen_keys.add(uid)
        prev = existing_map.get(uid)
        if prev is None:
            merged_entries.append(
                TranslationEntry(
                    namespace=inc.namespace,
                    key=inc.key,
                    source=inc.source,
                    target=inc.target,
                    status=inc.status,
                    source_hash=inc.source_hash or ue4_str_crc32(inc.source),
                    speaker=inc.speaker,
                    context=inc.context,
                    max_length=inc.max_length,
                    max_lines=inc.max_lines,
                )
            )
            report.added += 1
        elif prev.source != inc.source:
            next_status = "fuzzy" if prev.target else "untranslated"
            merged_entries.append(
                TranslationEntry(
                    namespace=prev.namespace,
                    key=prev.key,
                    source=inc.source,
                    target=prev.target,
                    status=next_status,
                    source_hash=inc.source_hash or ue4_str_crc32(inc.source),
                    speaker=inc.speaker or prev.speaker,
                    context=prev.context or inc.context,
                    max_length=prev.max_length if prev.max_length is not None else inc.max_length,
                    max_lines=prev.max_lines if prev.max_lines is not None else inc.max_lines,
                )
            )
            report.updated_fuzzy += 1
        else:
            merged_entries.append(prev)
            report.unchanged += 1

    for prev in existing.entries:
        uid = (prev.namespace, prev.key)
        if uid not in seen_keys:
            merged_entries.append(prev)
            report.retained_extra += 1

    merged = TranslationCatalog(
        category=existing.category,
        description=existing.description,
        entries=merged_entries,
        file_path=existing.file_path,
    )
    return merged, report


CSV_COLUMNS = [
    "namespace",
    "key",
    "speaker",
    "source",
    "target",
    "status",
    "context",
    "max_length",
    "max_lines",
    "source_hash",
]


def export_catalog_csv(catalog: TranslationCatalog, path: str | Path) -> Path:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for entry in catalog.entries:
            writer.writerow(
                {
                    "namespace": entry.namespace,
                    "key": entry.key,
                    "speaker": entry.speaker,
                    "source": entry.source,
                    "target": entry.target,
                    "status": entry.status,
                    "context": entry.context,
                    "max_length": "" if entry.max_length is None else entry.max_length,
                    "max_lines": "" if entry.max_lines is None else entry.max_lines,
                    "source_hash": entry.source_hash,
                }
            )
    return out_path


def import_catalog_csv(
    csv_path: str | Path,
    *,
    category: str = "imported",
    description: str = "Imported from CSV",
) -> TranslationCatalog:
    in_path = Path(csv_path)
    entries: list[TranslationEntry] = []
    with in_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            entries.append(
                TranslationEntry(
                    namespace=row.get("namespace", ""),
                    key=row["key"],
                    source=row.get("source", ""),
                    target=row.get("target", ""),
                    status=row.get("status", "untranslated") or "untranslated",
                    source_hash=int(row["source_hash"]) if row.get("source_hash") else 0,
                    speaker=row.get("speaker", ""),
                    context=row.get("context", ""),
                    max_length=int(row["max_length"]) if row.get("max_length") else None,
                    max_lines=int(row["max_lines"]) if row.get("max_lines") else None,
                )
            )
    return TranslationCatalog(category=category, description=description, entries=entries)


def compute_stats(catalogs: list[TranslationCatalog]) -> dict[str, Any]:
    totals = {status: 0 for status in VALID_STATUSES}
    files: list[dict[str, Any]] = []

    for catalog in catalogs:
        per_status = {status: 0 for status in VALID_STATUSES}
        for entry in catalog.entries:
            bucket = entry.status if entry.status in per_status else "untranslated"
            per_status[bucket] += 1
            totals[bucket] += 1
        total_entries = len(catalog.entries)
        completed = sum(per_status[s] for s in COMPLETED_STATUSES)
        pct = round((completed / total_entries) * 100.0, 2) if total_entries else 0.0
        files.append(
            {
                "category": catalog.category,
                "file": str(catalog.file_path) if catalog.file_path else catalog.category,
                "total": total_entries,
                "completed": completed,
                "percent": pct,
                "by_status": per_status,
            }
        )

    grand_total = sum(totals.values())
    grand_completed = sum(totals[s] for s in COMPLETED_STATUSES)
    grand_pct = round((grand_completed / grand_total) * 100.0, 2) if grand_total else 0.0

    return {
        "total": grand_total,
        "completed": grand_completed,
        "percent": grand_pct,
        "by_status": totals,
        "files": files,
    }
