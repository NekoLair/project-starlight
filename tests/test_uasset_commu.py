"""Unit tests for UE4 Commu DataTable (`CML_*.uasset`) UAssetGUI JSON adapter."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from imas_ss_tl.catalog import TranslationCatalog, TranslationEntry, load_catalog, save_catalog
from imas_ss_tl.cli import main
from imas_ss_tl.uasset_commu import (
    apply_commu_catalog,
    apply_commu_catalog_to_data,
    extract_commu_catalog,
    extract_commu_catalog_from_data,
)


def _sample_commu_uasset_json() -> dict:
    return {
        "Exports": [
            {
                "$type": "UAssetAPI.ExportTypes.DataTableExport, UAssetAPI",
                "ObjectName": "CML_producer_000",
                "Table": {
                    "Data": [
                        {
                            "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                            "StructType": "MD_CommuScriptLocalize",
                            "Name": "morning_00_0001_00_001",
                            "Value": [
                                {"Name": "Character", "Value": "Ｐ"},
                                {"Name": "Japanese", "Value": "いい天気だ。\n今日はいいことがありそうだな"},
                                {"Name": "TraditionalChinese", "Value": "天氣真好啊。"},
                                {"Name": "SimplifiedChinese", "Value": "天气真好啊。"},
                                {"Name": "Korean", "Value": "날씨 좋네."},
                            ],
                        },
                        {
                            "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                            "StructType": "MD_CommuScriptLocalize",
                            "Name": "morning_00_0001_00_002",
                            "Value": [
                                {"Name": "Character", "Value": None},
                                {"Name": "Japanese", "Value": "Present from Luminous"},
                                {"Name": "TraditionalChinese", "Value": "Present from LUMINOUS"},
                                {"Name": "SimplifiedChinese", "Value": "Present from LUMINOUS"},
                                {"Name": "Korean", "Value": "Present from Luminous"},
                            ],
                        },
                        {
                            "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                            "StructType": "MD_CommuScriptLocalize",
                            "Name": "morning_00_0001_00_003",
                            "Value": [
                                {"Name": "Character", "Value": "春香"},
                                {"Name": "Japanese", "Value": "プロデューサーさん、おはようございます！"},
                                {"Name": "TraditionalChinese", "Value": "製作人先生，早安！"},
                                {"Name": "SimplifiedChinese", "Value": "制作人先生，早安！"},
                                {"Name": "Korean", "Value": "프로듀서님, 안녕하세요!"},
                            ],
                        },
                    ]
                },
            }
        ]
    }


class TestUAssetCommuAdapter(unittest.TestCase):
    def test_extract_commu_catalog_preserves_speaker_and_source(self) -> None:
        raw = _sample_commu_uasset_json()
        catalog = extract_commu_catalog_from_data(raw)

        self.assertEqual(catalog.category, "cml_producer_000")
        self.assertEqual(len(catalog.entries), 3)

        e0, e1, e2 = catalog.entries
        self.assertEqual(e0.namespace, "CML_producer_000")
        self.assertEqual(e0.key, "morning_00_0001_00_001")
        self.assertEqual(e0.speaker, "Ｐ")
        self.assertEqual(e0.source, "いい天気だ。\n今日はいいことがありそうだな")
        self.assertEqual(e0.status, "untranslated")
        self.assertGreater(e0.source_hash, 0)

        self.assertEqual(e1.speaker, "")
        self.assertEqual(e2.speaker, "春香")

    def test_apply_commu_catalog_replaces_only_completed_japanese_values(self) -> None:
        raw = _sample_commu_uasset_json()
        catalog = TranslationCatalog(
            category="cml_producer_000",
            entries=[
                TranslationEntry(
                    namespace="CML_producer_000",
                    key="morning_00_0001_00_001",
                    source="いい天気だ。\n今日はいいことがありそうだな",
                    target="Nice weather today.\nFeels like something good will happen.",
                    status="translated",
                    speaker="Ｐ",
                ),
                TranslationEntry(
                    namespace="CML_producer_000",
                    key="morning_00_0001_00_002",
                    source="Present from Luminous",
                    target="Draft title",
                    status="draft",
                ),
                # Row 3 intentionally omitted to verify missing_catalog_rows count
            ],
        )

        updated, report = apply_commu_catalog_to_data(raw, catalog)
        self.assertEqual(report.table_name, "CML_producer_000")
        self.assertEqual(report.total_rows, 3)
        self.assertEqual(report.applied_rows, 1)
        self.assertEqual(report.untranslated_fallback_rows, 1)
        self.assertEqual(report.missing_catalog_rows, 1)

        # Original dict must remain untouched
        orig_row0_ja = raw["Exports"][0]["Table"]["Data"][0]["Value"][1]["Value"]
        self.assertEqual(orig_row0_ja, "いい天気だ。\n今日はいいことがありそうだな")

        rows = updated["Exports"][0]["Table"]["Data"]
        self.assertEqual(
            rows[0]["Value"][1]["Value"],
            "Nice weather today.\nFeels like something good will happen.",
        )
        # Other language columns and Character speaker must remain untouched
        self.assertEqual(rows[0]["Value"][0]["Value"], "Ｐ")
        self.assertEqual(rows[0]["Value"][2]["Value"], "天氣真好啊。")
        # Draft entry skipped by default
        self.assertEqual(rows[1]["Value"][1]["Value"], "Present from Luminous")
        # Missing entry left as original Japanese
        self.assertEqual(rows[2]["Value"][1]["Value"], "プロデューサーさん、おはようございます！")

        # With include_draft=True, row 2 is also applied
        updated_draft, report_draft = apply_commu_catalog_to_data(raw, catalog, include_draft=True)
        self.assertEqual(report_draft.applied_rows, 2)
        self.assertEqual(updated_draft["Exports"][0]["Table"]["Data"][1]["Value"][1]["Value"], "Draft title")

    def test_cli_commu_extract_merge_and_apply_json_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            uasset_json = tmp_dir / "CML_producer_000.json"
            uasset_json.write_text(
                json.dumps(_sample_commu_uasset_json(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            cat_path = tmp_dir / "cml_producer_000.catalog.json"
            out_json = tmp_dir / "CML_producer_000.en.json"

            self.assertEqual(main(["commu-extract", str(uasset_json), "-o", str(cat_path)]), 0)
            cat = load_catalog(cat_path)
            self.assertEqual(len(cat.entries), 3)

            # Translate one entry and test non-destructive --merge
            cat.entries[2].target = "Good morning, Producer!"
            cat.entries[2].status = "translated"
            save_catalog(cat, cat_path)

            self.assertEqual(
                main(["commu-extract", str(uasset_json), "-o", str(cat_path), "--merge"]), 0
            )
            merged = load_catalog(cat_path)
            self.assertEqual(merged.entries[2].target, "Good morning, Producer!")
            self.assertEqual(merged.entries[2].status, "translated")

            # Apply catalog back onto UAssetGUI JSON via CLI
            self.assertEqual(
                main(["commu-apply", str(uasset_json), str(cat_path), "-o", str(out_json)]), 0
            )
            applied_data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(
                applied_data["Exports"][0]["Table"]["Data"][2]["Value"][1]["Value"],
                "Good morning, Producer!",
            )

    def test_invalid_uasset_json_raises(self) -> None:
        with self.assertRaises(ValueError):
            extract_commu_catalog_from_data({"Exports": []})

    def test_sns_datatable_extract_merge_and_apply_cli_flow(self) -> None:
        sns_json_data = {
            "Exports": [
                {
                    "$type": "UAssetAPI.ExportTypes.DataTableExport, UAssetAPI",
                    "ObjectName": "idol_contact_chr_0101",
                    "Table": {
                        "Data": [
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "SNSLocalizeTableBase",
                                "Name": "SNS_TITLE_0101_001",
                                "Value": [
                                    {"Name": "Character", "Value": "春香"},
                                    {"Name": "Japanese", "Value": '一緒に、頑張りましょう<img id="emoji_00"/>'},
                                    {"Name": "Korean", "Value": '같이 힘내요<img id="emoji_00"/>'},
                                    {"Name": "SimplifiedChinese", "Value": '一起加油吧<img id="emoji_00"/>'},
                                    {"Name": "TraditionalChinese", "Value": '一起加油吧<img id="emoji_00"/>'},
                                ],
                            },
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "SNSLocalizeTableBase",
                                "Name": "SNS_0101_001_0001",
                                "Value": [
                                    {"Name": "Character", "Value": "春香"},
                                    {"Name": "Japanese", "Value": "プロデューサーさん、お疲れさまです。"},
                                    {"Name": "Korean", "Value": "프로듀서님, 수고하셨어요."},
                                    {"Name": "SimplifiedChinese", "Value": "制作人辛苦了。"},
                                    {"Name": "TraditionalChinese", "Value": "製作人辛苦了。"},
                                ],
                            },
                        ]
                    },
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            uasset_json = tmp_dir / "idol_contact_chr_0101.json"
            uasset_json.write_text(
                json.dumps(sns_json_data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            cat_path = tmp_dir / "idol_contact_chr_0101.catalog.json"
            out_json = tmp_dir / "idol_contact_chr_0101.en.json"

            self.assertEqual(
                main(
                    [
                        "sns-extract",
                        str(uasset_json),
                        "-o",
                        str(cat_path),
                        "--category",
                        "sns_idol_contact_chr_0101",
                    ]
                ),
                0,
            )
            cat = load_catalog(cat_path)
            self.assertEqual(cat.category, "sns_idol_contact_chr_0101")
            self.assertIn("UE4 SNS DataTable", cat.description)
            self.assertEqual(len(cat.entries), 2)
            self.assertEqual(cat.entries[0].namespace, "idol_contact_chr_0101")
            self.assertEqual(cat.entries[0].speaker, "春香")
            self.assertEqual(cat.entries[0].source, '一緒に、頑張りましょう<img id="emoji_00"/>')

            cat.entries[0].target = 'Let\'s do our best together!<img id="emoji_00"/>'
            cat.entries[0].status = "translated"
            save_catalog(cat, cat_path)

            # Non-destructive merge preserves existing translation
            self.assertEqual(
                main(["sns-extract", str(uasset_json), "-o", str(cat_path), "--merge"]),
                0,
            )
            merged = load_catalog(cat_path)
            self.assertEqual(
                merged.entries[0].target, 'Let\'s do our best together!<img id="emoji_00"/>'
            )
            self.assertEqual(merged.entries[0].status, "translated")

            # Apply catalog back onto SNS UAssetGUI JSON
            self.assertEqual(
                main(["sns-apply", str(uasset_json), str(cat_path), "-o", str(out_json)]),
                0,
            )
            applied = json.loads(out_json.read_text(encoding="utf-8"))
            rows = applied["Exports"][0]["Table"]["Data"]
            self.assertEqual(
                rows[0]["Value"][1]["Value"],
                'Let\'s do our best together!<img id="emoji_00"/>',
            )
            # Untranslated row falls back to original Japanese; Korean column stays untouched
            self.assertEqual(rows[1]["Value"][1]["Value"], "プロデューサーさん、お疲れさまです。")
            self.assertEqual(rows[0]["Value"][2]["Value"], '같이 힘내요<img id="emoji_00"/>')

    def test_lyrics_datatable_extract_merge_and_apply_cli_flow(self) -> None:
        lyrics_json_data = {
            "Exports": [
                {
                    "$type": "UAssetAPI.ExportTypes.DataTableExport, UAssetAPI",
                    "ObjectName": "MD_Lyric_Sng030",
                    "Table": {
                        "Data": [
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "MD_Lyric",
                                "Name": "1",
                                "Value": [
                                    {"Name": "Lyric", "Value": "始まる{物語|ストーリー}"},
                                    {"Name": "DisplayTime", "Value": 2.7},
                                    {"Name": "HiddenTime", "Value": 5.7},
                                ],
                            },
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "MD_Lyric",
                                "Name": "2",
                                "Value": [
                                    {"Name": "Lyric", "Value": "好きな夢描いたら"},
                                    {"Name": "DisplayTime", "Value": 6.1},
                                    {"Name": "HiddenTime", "Value": 8.9},
                                ],
                            },
                        ]
                    },
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            uasset_json = tmp_dir / "MD_Lyric_Sng030.json"
            uasset_json.write_text(
                json.dumps(lyrics_json_data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            cat_path = tmp_dir / "MD_Lyric_Sng030.catalog.json"
            out_json = tmp_dir / "MD_Lyric_Sng030.en.json"

            self.assertEqual(
                main(
                    [
                        "lyrics-extract",
                        str(uasset_json),
                        "-o",
                        str(cat_path),
                        "--category",
                        "lyrics_md_lyric_sng030",
                    ]
                ),
                0,
            )
            cat = load_catalog(cat_path)
            self.assertEqual(cat.category, "lyrics_md_lyric_sng030")
            self.assertIn("UE4 Lyrics DataTable", cat.description)
            self.assertEqual(len(cat.entries), 2)
            self.assertEqual(cat.entries[0].namespace, "MD_Lyric_Sng030")
            self.assertEqual(cat.entries[0].key, "1")
            self.assertEqual(cat.entries[0].source, "始まる{物語|ストーリー}")
            self.assertEqual(cat.entries[0].speaker, "")
            self.assertEqual(cat.entries[0].context, "2.70s-5.70s")

            cat.entries[0].target = "A brand-new story begins"
            cat.entries[0].status = "translated"
            save_catalog(cat, cat_path)

            # Non-destructive merge preserves existing translation
            self.assertEqual(
                main(["lyrics-extract", str(uasset_json), "-o", str(cat_path), "--merge"]),
                0,
            )
            merged = load_catalog(cat_path)
            self.assertEqual(merged.entries[0].target, "A brand-new story begins")
            self.assertEqual(merged.entries[0].status, "translated")

            # Apply catalog back onto Lyrics UAssetGUI JSON
            self.assertEqual(
                main(["lyrics-apply", str(uasset_json), str(cat_path), "-o", str(out_json)]),
                0,
            )
            applied = json.loads(out_json.read_text(encoding="utf-8"))
            rows = applied["Exports"][0]["Table"]["Data"]
            self.assertEqual(rows[0]["Value"][0]["Value"], "A brand-new story begins")
            # DisplayTime and HiddenTime must remain untouched
            self.assertEqual(rows[0]["Value"][1]["Value"], 2.7)
            self.assertEqual(rows[0]["Value"][2]["Value"], 5.7)
            # Untranslated row falls back to original Japanese
            self.assertEqual(rows[1]["Value"][0]["Value"], "好きな夢描いたら")

    def test_misc_md_field_keyed_extract_merge_and_apply_cli_flow(self) -> None:
        misc_json_data = {
            "Exports": [
                {
                    "$type": "UAssetAPI.ExportTypes.DataTableExport, UAssetAPI",
                    "ObjectName": "MD_CalendarLocalize",
                    "Table": {
                        "Data": [
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "CalendarLocalizeData",
                                "Name": "Localize_001",
                                "Value": [
                                    {"Name": "DisplayScheduleString", "Value": "平日ステージ"},
                                    {"Name": "LocalizeID", "Value": "CALENDAR_SCHEDULE_ICON_TEXT_001"},
                                ],
                            },
                            {
                                "$type": "UAssetAPI.PropertyTypes.Structs.StructPropertyData, UAssetAPI",
                                "StructType": "CalendarLocalizeData",
                                "Name": "Localize_013",
                                "Value": [
                                    {"Name": "DisplayScheduleString", "Value": "歌唱メンバー活動日"},
                                    {"Name": "LocalizeID", "Value": "歌唱メンバー活動日"},
                                ],
                            },
                        ]
                    },
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            uasset_json = tmp_dir / "MD_CalendarLocalize.json"
            uasset_json.write_text(
                json.dumps(misc_json_data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            cat_path = tmp_dir / "MD_CalendarLocalize.catalog.json"
            out_json = tmp_dir / "MD_CalendarLocalize.en.json"

            self.assertEqual(
                main(
                    [
                        "misc-md-extract",
                        str(uasset_json),
                        "-o",
                        str(cat_path),
                        "--columns",
                        "DisplayScheduleString,LocalizeID",
                        "--category",
                        "misc_md_calendar_localize",
                    ]
                ),
                0,
            )
            cat = load_catalog(cat_path)
            self.assertEqual(cat.category, "misc_md_calendar_localize")
            self.assertEqual(len(cat.entries), 4)
            self.assertEqual(cat.entries[0].key, "Localize_001.DisplayScheduleString")

            # Translate DisplayScheduleString on Localize_001 and LocalizeID on Localize_013 only
            cat.entries[0].target = "Weekday Stage"
            cat.entries[0].status = "translated"
            cat.entries[3].target = "Singing Members Activity Day"
            cat.entries[3].status = "translated"
            save_catalog(cat, cat_path)

            # Non-destructive merge preserves existing translations
            self.assertEqual(
                main(
                    [
                        "misc-md-extract",
                        str(uasset_json),
                        "-o",
                        str(cat_path),
                        "--columns",
                        "DisplayScheduleString,LocalizeID",
                        "--merge",
                    ]
                ),
                0,
            )
            merged = load_catalog(cat_path)
            self.assertEqual(merged.entries[0].target, "Weekday Stage")
            self.assertEqual(merged.entries[3].target, "Singing Members Activity Day")

            # Apply catalog back onto UAssetGUI JSON
            self.assertEqual(
                main(["misc-md-apply", str(uasset_json), str(cat_path), "-o", str(out_json)]),
                0,
            )
            applied = json.loads(out_json.read_text(encoding="utf-8"))
            rows = applied["Exports"][0]["Table"]["Data"]
            self.assertEqual(rows[0]["Value"][0]["Value"], "Weekday Stage")
            # Untranslated CALENDAR_SCHEDULE_ICON_TEXT_001 remains untouched!
            self.assertEqual(rows[0]["Value"][1]["Value"], "CALENDAR_SCHEDULE_ICON_TEXT_001")
            self.assertEqual(rows[1]["Value"][0]["Value"], "歌唱メンバー活動日")
            self.assertEqual(rows[1]["Value"][1]["Value"], "Singing Members Activity Day")


if __name__ == "__main__":
    unittest.main()
