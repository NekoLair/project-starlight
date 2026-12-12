"""Tests for translation QA validation rules."""

from __future__ import annotations

import unittest

from imas_ss_tl.catalog import TranslationCatalog, TranslationEntry
from imas_ss_tl.validator import validate_catalogs


class TestValidator(unittest.TestCase):
    def test_clean_catalog_passes(self) -> None:
        catalog = TranslationCatalog(
            category="clean",
            entries=[
                TranslationEntry(
                    namespace="UI",
                    key="BOND_UP",
                    source="<Accent>{0}</>との絆レベルが{1}に上がった！",
                    target="Bond Level with <Accent>{0}</> rose to {1}!",
                    status="translated",
                    max_length=58,
                    max_lines=2,
                )
            ],
        )
        glossary = [{"jp": "絆レベル", "en": "Bond Level"}]
        issues = validate_catalogs([catalog], glossary_terms=glossary)
        self.assertEqual(issues, [])

    def test_detects_placeholder_tag_and_duplicate_errors(self) -> None:
        cat1 = TranslationCatalog(
            category="cat1",
            entries=[
                TranslationEntry(
                    namespace="UI",
                    key="BAD_PLACEHOLDER",
                    source="{0}と{1}が参加します",
                    target="{0} joined!",
                    status="translated",
                ),
                TranslationEntry(
                    namespace="UI",
                    key="BAD_TAG",
                    source="<Accent>スターリットシーズン</>開始",
                    target="Starlit Season begins",
                    status="translated",
                ),
                TranslationEntry(
                    namespace="UI",
                    key="EMPTY_DONE",
                    source="決定",
                    target="",
                    status="proofread",
                ),
            ],
        )
        cat2 = TranslationCatalog(
            category="cat2",
            entries=[
                TranslationEntry(
                    namespace="UI",
                    key="BAD_PLACEHOLDER",
                    source="重複",
                    target="Duplicate",
                    status="translated",
                )
            ],
        )
        issues = validate_catalogs([cat1, cat2])
        codes = {i.code for i in issues}
        self.assertIn("PLACEHOLDER_MISMATCH", codes)
        self.assertIn("TAG_MISMATCH", codes)
        self.assertIn("EMPTY_TARGET", codes)
        self.assertIn("DUPLICATE_KEY", codes)

    def test_detects_length_japanese_and_glossary_warnings(self) -> None:
        catalog = TranslationCatalog(
            category="warn",
            entries=[
                TranslationEntry(
                    namespace="Commu",
                    key="W1",
                    source="プロジェクトルミナスへようこそ",
                    target="Welcome to Luminous Project です — this single line is way too long for the box",
                    status="translated",
                    max_length=40,
                    max_lines=1,
                )
            ],
        )
        glossary = [{"jp": "プロジェクトルミナス", "en": "Project LUMINOUS"}]
        issues = validate_catalogs([catalog], glossary_terms=glossary)
        codes = {i.code for i in issues}
        self.assertIn("RESIDUAL_JAPANESE", codes)
        self.assertIn("LINE_TOO_LONG", codes)
        self.assertIn("GLOSSARY_MISMATCH", codes)

    def test_whitespace_source_and_katakana_compound_do_not_false_positive(self) -> None:
        catalog = TranslationCatalog(
            category="edge_cases",
            entries=[
                TranslationEntry(
                    namespace="ST_Out_MD",
                    key="BLANK_STUB",
                    source="\u3000",
                    target="\u3000",
                    status="proofread",
                ),
                TranslationEntry(
                    namespace="ST_Out_MD",
                    key="MEMORY_DRIVE",
                    source="思い出ドライブDUO",
                    target="Memory Drive DUO",
                    status="translated",
                ),
            ],
        )
        glossary = [{"jp": "ライブ", "en": "Live"}]
        issues = validate_catalogs([catalog], glossary_terms=glossary)
        self.assertEqual(issues, [])


if __name__ == "__main__":
    unittest.main()
