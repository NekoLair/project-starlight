"""Tests for translation catalog I/O, CSV round-tripping, merging, and stats."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from imas_ss_tl.catalog import (
    TranslationCatalog,
    TranslationEntry,
    compute_stats,
    export_catalog_csv,
    import_catalog_csv,
    load_catalog,
    merge_catalogs,
    save_catalog,
)


class TestCatalog(unittest.TestCase):
    def test_json_and_csv_roundtrip(self) -> None:
        catalog = TranslationCatalog(
            category="ui_sample",
            description="Sample catalog",
            entries=[
                TranslationEntry(
                    namespace="UI_Title",
                    key="NEW_GAME",
                    source="はじめから",
                    target="New Game",
                    status="proofread",
                    speaker="",
                    context="Title menu",
                    max_length=24,
                    max_lines=1,
                ),
                TranslationEntry(
                    namespace="Commu",
                    key="HARUKA_01",
                    source="プロデューサーさん、\n頑張りましょう！",
                    target="Producer-san,\nlet's do our best!",
                    status="translated",
                    speaker="Haruka Amami",
                    context="Prologue",
                    max_length=56,
                    max_lines=3,
                ),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "ui_sample.json"
            csv_path = Path(tmp) / "ui_sample.csv"

            save_catalog(catalog, json_path)
            loaded = load_catalog(json_path)
            self.assertEqual(loaded.category, "ui_sample")
            self.assertEqual(len(loaded.entries), 2)
            self.assertEqual(loaded.entries[1].speaker, "Haruka Amami")

            export_catalog_csv(loaded, csv_path)
            reimported = import_catalog_csv(csv_path, category="ui_sample")
            self.assertEqual(len(reimported.entries), 2)
            self.assertEqual(reimported.entries[1].target, "Producer-san,\nlet's do our best!")
            self.assertEqual(reimported.entries[0].max_length, 24)

    def test_merge_preserves_translations_and_marks_changed_sources_fuzzy(self) -> None:
        existing = TranslationCatalog(
            category="ui",
            entries=[
                TranslationEntry("UI", "K1", "古い文", "Old sentence", status="proofread"),
                TranslationEntry("UI", "K2", "同じ文", "Same sentence", status="translated"),
                TranslationEntry("UI", "K_EXTRA", "追加", "Extra", status="draft"),
            ],
        )
        incoming = TranslationCatalog(
            category="ui",
            entries=[
                TranslationEntry("UI", "K1", "新しい文", "", status="untranslated"),
                TranslationEntry("UI", "K2", "同じ文", "", status="untranslated"),
                TranslationEntry("UI", "K3", "新規キー", "", status="untranslated"),
            ],
        )

        merged, report = merge_catalogs(existing, incoming)
        self.assertEqual(report.added, 1)
        self.assertEqual(report.updated_fuzzy, 1)
        self.assertEqual(report.unchanged, 1)
        self.assertEqual(report.retained_extra, 1)

        by_key = {e.key: e for e in merged.entries}
        self.assertEqual(by_key["K1"].status, "fuzzy")
        self.assertEqual(by_key["K1"].source, "新しい文")
        self.assertEqual(by_key["K1"].target, "Old sentence")
        self.assertEqual(by_key["K2"].status, "translated")
        self.assertEqual(by_key["K3"].status, "untranslated")
        self.assertIn("K_EXTRA", by_key)

    def test_compute_stats(self) -> None:
        cat = TranslationCatalog(
            category="test",
            entries=[
                TranslationEntry("NS", "1", "a", "A", status="proofread"),
                TranslationEntry("NS", "2", "b", "B", status="translated"),
                TranslationEntry("NS", "3", "c", "C", status="draft"),
                TranslationEntry("NS", "4", "d", "", status="untranslated"),
            ],
        )
        stats = compute_stats([cat])
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["completed"], 2)
        self.assertEqual(stats["percent"], 50.0)


if __name__ == "__main__":
    unittest.main()
