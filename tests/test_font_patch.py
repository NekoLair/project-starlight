"""Unit tests for pure-stdlib TTF vertical-metric normalizer and build_patch font staging."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest

from imas_ss_tl.builder import build_patch
from imas_ss_tl.font_patch import (
    DEFAULT_ASCENDER,
    DEFAULT_DESCENDER,
    DEFAULT_LINE_GAP,
    calc_sfnt_checksum,
    normalize_ttf_vertical_metrics,
    read_ttf_names,
    read_ttf_vertical_metrics,
    rename_ttf_family,
    verify_sfnt_checksums,
)


def _make_synthetic_ttf(
    *,
    ascender: int = 1160,
    descender: int = -288,
    line_gap: int = 0,
    typo_asc: int = 880,
    typo_desc: int = -120,
    typo_gap: int = 0,
    win_asc: int = 1160,
    win_desc: int = 288,
    include_os2: bool = True,
) -> bytes:
    """Construct a valid minimal SFNT TrueType binary with head, hhea, and optional OS/2."""
    head = bytearray(54)
    struct.pack_into(">II", head, 0, 0x00010000, 0x00010000)  # version, fontRevision
    struct.pack_into(">I", head, 12, 0x5F0F3CF5)  # magicNumber
    struct.pack_into(">H", head, 18, 1000)  # unitsPerEm

    hhea = bytearray(36)
    struct.pack_into(">HH", hhea, 0, 1, 0)
    struct.pack_into(">hhh", hhea, 4, ascender, descender, line_gap)

    raw_tables: list[tuple[bytes, bytearray]] = [
        (b"head", head),
        (b"hhea", hhea),
    ]
    if include_os2:
        os2 = bytearray(96)
        struct.pack_into(">H", os2, 0, 4)  # version 4
        struct.pack_into(">hhhHH", os2, 68, typo_asc, typo_desc, typo_gap, win_asc, win_desc)
        raw_tables.append((b"OS/2", os2))

    # Minimal OpenType 'name' table with Windows UTF-16BE records for RFN rename tests
    name_entries = [
        (3, 1, 1033, 0, "Copyright 2021 The Zen Maru Gothic Authors"),
        (3, 1, 1033, 1, "Zen Maru Gothic Custom"),
        (3, 1, 1033, 2, "Regular"),
        (3, 1, 1033, 3, "1.001;ZEN!;ZenMaruGothic-Black"),
        (3, 1, 1033, 4, "Zen Maru Gothic Custom"),
        (3, 1, 1033, 6, "ZenMaruGothic-Custom"),
        (3, 1, 1033, 13, "SIL Open Font License 1.1"),
        (3, 1, 1033, 16, "Zen Maru Gothic"),
        (3, 1, 1033, 17, "Black"),
    ]
    soff = 6 + len(name_entries) * 12
    name_hdr = bytearray(soff)
    struct.pack_into(">HHH", name_hdr, 0, 0, len(name_entries), soff)
    name_blob = bytearray()
    for idx, (pid, eid, lid, nid, text) in enumerate(name_entries):
        enc = text.encode("utf-16-be")
        struct.pack_into(">6H", name_hdr, 6 + idx * 12, pid, eid, lid, nid, len(enc), len(name_blob))
        name_blob.extend(enc)
    raw_tables.append((b"name", name_hdr + name_blob))

    raw_tables.sort(key=lambda item: item[0])
    num_tables = len(raw_tables)

    header = bytearray(12 + num_tables * 16)
    struct.pack_into(">4sHHHH", header, 0, b"\x00\x01\x00\x00", num_tables, 0, 0, 0)

    body = bytearray()
    head_offset = 0
    for idx, (tag, tbl_bytes) in enumerate(raw_tables):
        offset = len(header) + len(body)
        if tag == b"head":
            head_offset = offset
        cs = calc_sfnt_checksum(tbl_bytes)
        struct.pack_into(">4sIII", header, 12 + idx * 16, tag, cs, offset, len(tbl_bytes))
        body.extend(tbl_bytes)
        pad = (-len(tbl_bytes)) & 3
        if pad:
            body.extend(b"\x00" * pad)

    font = bytearray(header + body)
    csa = (0xB1B0AFBA - calc_sfnt_checksum(font)) & 0xFFFFFFFF
    struct.pack_into(">I", font, head_offset + 8, csa)
    return bytes(font)


def _create_minimal_project(root: Path, fonts_cfg: dict | None = None) -> Path:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "translations" / "en").mkdir(parents=True, exist_ok=True)

    project_cfg: dict = {
        "project_name": "Starlit Season Font Test",
        "patch_version": "0.2.0-test",
        "game": {
            "title": "THE iDOLM@STER: STARLIT SEASON",
            "engine": "Unreal Engine 4.24",
            "content_root": "StarlitSeason/Content",
            "source_culture": "ja",
            "target_culture": "ja",
            "locres_relative_path": "StarlitSeason/Content/Localization/Game/ja/Game.locres",
            "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
        },
        "paths": {
            "translations_dir": "translations/en",
            "glossary_file": "translations/glossary.json",
            "build_dir": "build",
            "staging_dir": "build/staging",
        },
        "locres": {"format_version": 2},
        "validation": {
            "default_max_line_length": 0,
            "default_max_lines": 0,
            "allow_untranslated_in_build": True,
        },
        "packer": {"tool": None, "executable": None},
    }
    if fonts_cfg is not None:
        project_cfg["fonts"] = fonts_cfg

    cfg_path = root / "config" / "project.json"
    cfg_path.write_text(json.dumps(project_cfg, indent=2), encoding="utf-8")
    (root / "translations" / "glossary.json").write_text(
        json.dumps({"terms": []}, indent=2), encoding="utf-8"
    )
    (root / "translations" / "en" / "ui.json").write_text(
        json.dumps(
            {
                "category": "ui",
                "entries": [
                    {
                        "namespace": "ST_In_UI",
                        "key": "OK",
                        "source": "はい",
                        "target": "OK",
                        "status": "translated",
                    }
                ],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return cfg_path


class FontPatchTests(unittest.TestCase):
    def test_normalize_ttf_updates_hhea_os2_and_checksums(self) -> None:
        raw = _make_synthetic_ttf(ascender=1160, descender=-288, line_gap=20, win_asc=1160, win_desc=288)
        self.assertTrue(verify_sfnt_checksums(raw))

        before = read_ttf_vertical_metrics(raw)
        self.assertEqual(before.ascender, 1160)
        self.assertEqual(before.descender, -288)
        self.assertEqual(before.win_ascent, 1160)
        self.assertEqual(before.win_descent, 288)

        patched = normalize_ttf_vertical_metrics(raw)
        self.assertTrue(verify_sfnt_checksums(patched))
        self.assertNotEqual(raw, patched)

        after = read_ttf_vertical_metrics(patched)
        self.assertEqual(after.ascender, DEFAULT_ASCENDER)
        self.assertEqual(after.descender, DEFAULT_DESCENDER)
        self.assertEqual(after.line_gap, DEFAULT_LINE_GAP)
        self.assertEqual(after.typo_ascender, DEFAULT_ASCENDER)
        self.assertEqual(after.typo_descender, DEFAULT_DESCENDER)
        self.assertEqual(after.typo_line_gap, DEFAULT_LINE_GAP)
        self.assertEqual(after.win_ascent, 880)
        self.assertEqual(after.win_descent, 120)

    def test_normalize_ttf_without_os2_table(self) -> None:
        raw = _make_synthetic_ttf(include_os2=False)
        self.assertTrue(verify_sfnt_checksums(raw))

        patched = normalize_ttf_vertical_metrics(raw, ascender=880, descender=-120, line_gap=0)
        self.assertTrue(verify_sfnt_checksums(patched))
        after = read_ttf_vertical_metrics(patched)
        self.assertEqual((after.ascender, after.descender, after.line_gap), (880, -120, 0))
        self.assertIsNone(after.win_ascent)

    def test_rejects_invalid_sfnt_magic(self) -> None:
        with self.assertRaises(ValueError):
            normalize_ttf_vertical_metrics(b"NOT_A_FONT_BINARY_DATA")

    def test_rename_ttf_family_removes_rfn_and_keeps_valid_checksums(self) -> None:
        raw = _make_synthetic_ttf()
        self.assertTrue(verify_sfnt_checksums(raw))

        renamed = rename_ttf_family(
            raw,
            family_name="Nekolair Maru",
            postscript_name="nekolair-maru",
            subfamily_name="Regular",
            copyright_append="Modified as Nekolair Maru",
        )
        self.assertTrue(verify_sfnt_checksums(renamed))
        names = read_ttf_names(renamed)
        self.assertEqual(names[1], "Nekolair Maru")
        self.assertEqual(names[4], "Nekolair Maru")
        self.assertEqual(names[6], "nekolair-maru")
        self.assertEqual(names[16], "Nekolair Maru")
        self.assertEqual(names[2], "Regular")
        self.assertEqual(names[17], "Regular")
        self.assertNotIn("Zen Maru Gothic", names[1])
        self.assertNotIn("Zen Maru Gothic", names[3])
        self.assertNotIn("Zen Maru Gothic", names[4])
        self.assertNotIn("Zen Maru Gothic", names[6])
        self.assertNotIn("Zen Maru Gothic", names[16])
        # Original copyright & OFL license preserved
        self.assertIn("The Zen Maru Gothic Authors", names[0])
        self.assertIn("Modified as Nekolair Maru", names[0])
        self.assertEqual(names[13], "SIL Open Font License 1.1")

    def test_build_patch_stages_normalized_fonts_without_mutating_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_ttf = root / "SampleRounded-Bold.ttf"
            raw_bytes = _make_synthetic_ttf()
            src_ttf.write_bytes(raw_bytes)
            src_sha_before = hashlib.sha256(raw_bytes).hexdigest()

            targets = [
                "FOT-HummingStd-B.ufont",
                "FOT-RodinCattleyaPro-B.ufont",
                "FOT-TSUKUGOPRO-U.ufont",
                "FOT-SkipStd-B.ufont",
            ]
            cfg_path = _create_minimal_project(
                root,
                fonts_cfg={
                    "source_ttf": str(src_ttf),
                    "normalize_vertical_metrics": True,
                    "ascender": 880,
                    "descender": -120,
                    "line_gap": 0,
                    "targets": targets,
                },
            )

            result = build_patch(project_root=root, config_path=cfg_path)
            self.assertEqual(len(result.font_files), 4)

            # Original source TTF must remain untouched.
            self.assertEqual(hashlib.sha256(src_ttf.read_bytes()).hexdigest(), src_sha_before)

            for item in result.font_files:
                self.assertTrue(item.path.exists())
                self.assertTrue(item.normalized)
                staged_bytes = item.path.read_bytes()
                self.assertTrue(verify_sfnt_checksums(staged_bytes))
                metrics = read_ttf_vertical_metrics(staged_bytes)
                self.assertEqual((metrics.ascender, metrics.descender, metrics.line_gap), (880, -120, 0))
                self.assertEqual((metrics.win_ascent, metrics.win_descent), (880, 120))

            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["font_files"]), 4)
            self.assertEqual(
                [f["relative_path"] for f in manifest["font_files"]],
                [f"StarlitSeason/Content/Widget/Font/{t}" for t in targets],
            )

    def test_build_patch_skips_fonts_gracefully_when_omitted_or_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = _create_minimal_project(root, fonts_cfg=None)
            result = build_patch(project_root=root, config_path=cfg_path)
            self.assertEqual(result.font_files, [])
            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["font_files"], [])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = _create_minimal_project(
                root,
                fonts_cfg={
                    "source_ttf": "nonexistent/font.ttf",
                    "targets": ["FOT-HummingStd-B.ufont"],
                },
            )
            result = build_patch(project_root=root, config_path=cfg_path)
            self.assertEqual(result.font_files, [])
            self.assertTrue(any("Font override source missing" in w for w in result.warnings))


if __name__ == "__main__":
    unittest.main()
