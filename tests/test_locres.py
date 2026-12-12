"""Tests for the UE4 .locres binary parser and compiler."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from imas_ss_tl.locres import (
    LOCRES_MAGIC,
    VERSION_COMPACT,
    VERSION_OPTIMIZED,
    LocresEntry,
    LocresError,
    build_locres_bytes,
    parse_locres_bytes,
    read_locres,
    ue4_str_crc32,
    write_locres,
)


class TestLocres(unittest.TestCase):
    def test_ue4_str_crc32_deterministic(self) -> None:
        self.assertEqual(ue4_str_crc32(""), 0)
        h1 = ue4_str_crc32("Project LUMINOUS")
        h2 = ue4_str_crc32("Project LUMINOUS")
        h3 = ue4_str_crc32("プロジェクトルミナス")
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)
        self.assertGreater(h1, 0)
        self.assertGreater(h3, 0)

    def test_roundtrip_v2_optimized_with_unicode_and_dedup(self) -> None:
        entries = [
            LocresEntry("UI_Title", "NEW_GAME", "New Game", ue4_str_crc32("はじめから")),
            LocresEntry("UI_Title", "CONTINUE", "Continue", ue4_str_crc32("つづきから")),
            # Intentional duplicate string to verify string table deduplication + refcount
            LocresEntry("UI_Menu", "CONFIRM_OK", "OK", ue4_str_crc32("はい")),
            LocresEntry("UI_Dialog", "DIALOG_OK", "OK", ue4_str_crc32("OK")),
            # Multiline + Japanese UTF-16LE + musical note
            LocresEntry(
                "Commu_Prologue",
                "LINE_01",
                "プロデューサーさん♪\nWelcome to Starlit Season!",
                ue4_str_crc32("プロデューサーさん♪"),
            ),
            # Empty string edge case
            LocresEntry("", "EMPTY_KEY", "", 0),
        ]

        raw = build_locres_bytes(entries, version=VERSION_OPTIMIZED)
        self.assertTrue(raw.startswith(LOCRES_MAGIC))

        parsed = parse_locres_bytes(raw)
        self.assertEqual(parsed.version, VERSION_OPTIMIZED)
        self.assertEqual(len(parsed.entries), len(entries))
        self.assertEqual(parsed.namespaces(), ["UI_Title", "UI_Menu", "UI_Dialog", "Commu_Prologue", ""])

        for expected, actual in zip(entries, parsed.entries):
            self.assertEqual(actual.namespace, expected.namespace)
            self.assertEqual(actual.key, expected.key)
            self.assertEqual(actual.text, expected.text)
            self.assertEqual(actual.source_hash, expected.source_hash)

    def test_roundtrip_v1_compact_disk_io(self) -> None:
        entries = [
            LocresEntry("UI_Produce", "STAT_VO", "Vocal", ue4_str_crc32("ボーカル")),
            LocresEntry("UI_Produce", "STAT_DA", "Dance", ue4_str_crc32("ダンス")),
            LocresEntry("UI_Produce", "STAT_VI", "Visual", ue4_str_crc32("ビジュアル")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "Game.locres"
            write_locres(out, entries, version=VERSION_COMPACT)
            parsed = read_locres(out)
            self.assertEqual(parsed.version, VERSION_COMPACT)
            self.assertEqual([(e.key, e.text) for e in parsed.entries], [
                ("STAT_VO", "Vocal"),
                ("STAT_DA", "Dance"),
                ("STAT_VI", "Visual"),
            ])

    def test_invalid_magic_and_truncated_data_raise(self) -> None:
        with self.assertRaises(LocresError):
            parse_locres_bytes(b"NOT_A_LOCRES_FILE_AT_ALL")
        with self.assertRaises(LocresError):
            parse_locres_bytes(LOCRES_MAGIC + b"\x02\x00")


if __name__ == "__main__":
    unittest.main()
