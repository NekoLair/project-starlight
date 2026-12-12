"""End-to-end tests for patch building and the `imas_ss_tl` CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from imas_ss_tl.builder import build_patch
from imas_ss_tl.cli import main as cli_main
from imas_ss_tl.locres import read_locres


class TestBuilderAndCLI(unittest.TestCase):
    @staticmethod
    def _write_isolated_repo_config(repo_root: Path, tmp_dir: Path) -> Path:
        """Copy config/project.json into an isolated dir (no local.json) for fast unit tests."""
        raw = json.loads((repo_root / "config" / "project.json").read_text(encoding="utf-8"))
        paths = raw.setdefault("paths", {})
        paths["translations_dir"] = str(repo_root / paths["translations_dir"])
        paths["glossary_file"] = str(repo_root / paths["glossary_file"])
        # Ensure DataTable / font / packer workstation overrides are never picked up.
        raw.pop("tools", None)
        raw.pop("commu", None)
        raw.pop("sns", None)
        raw.pop("lyrics", None)
        raw.pop("misc_md", None)
        raw.pop("fonts", None)
        raw["packer"] = {"tool": None, "executable": None, "sig_source": None, "extra_args": []}
        isolated_cfg = tmp_dir / "isolated_project.json"
        isolated_cfg.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        return isolated_cfg

    def test_build_patch_generates_valid_locres_and_manifest(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            isolated_cfg = self._write_isolated_repo_config(repo_root, tmp_path)
            result = build_patch(
                project_root=repo_root,
                config_path=isolated_cfg,
                output_dir=tmp_path / "build_out",
                packer_tool=None,
                packer_executable=None,
            )
            self.assertTrue(result.locres_path.exists())
            self.assertTrue(result.manifest_path.exists())
            self.assertTrue(result.meta_ini_path.exists())
            self.assertGreaterEqual(len(result.locres_files), 2)
            self.assertGreater(result.entries_compiled, 1000)

            compiled_targets = {item.target: item for item in result.locres_files}
            self.assertIn("In_UI", compiled_targets)
            self.assertIn("Out_UI", compiled_targets)

            in_ui_parsed = read_locres(compiled_targets["In_UI"].path)
            self.assertEqual(len(in_ui_parsed.entries), compiled_targets["In_UI"].entries_compiled)
            out_ui_parsed = read_locres(compiled_targets["Out_UI"].path)
            self.assertEqual(len(out_ui_parsed.entries), compiled_targets["Out_UI"].entries_compiled)

            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["locres"]["sha256"], result.locres_sha256)
            self.assertEqual(manifest["locres"]["entries_compiled"], result.entries_compiled)
            self.assertEqual(len(manifest["locres_files"]), len(result.locres_files))

    def test_untranslated_entry_falls_back_to_source(self) -> None:
        """An untranslated entry compiles its Japanese source instead of a blank target."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            translations_dir = root / "translations" / "en"
            translations_dir.mkdir(parents=True)

            jp_source = "それでは、さっそくスケジュールを確認していきましょう♪"
            catalog = {
                "schema_version": 1,
                "category": "synthetic",
                "description": "Self-contained catalog for fallback verification",
                "entries": [
                    {
                        "namespace": "UI_Title",
                        "key": "MENU_NEW_GAME",
                        "source": "新しいゲーム",
                        "target": "New Game",
                        "status": "translated",
                    },
                    {
                        "namespace": "Commu_Prologue",
                        "key": "PROLOGUE_004",
                        "source": jp_source,
                        "target": "",
                        "status": "untranslated",
                    },
                ],
            }
            (translations_dir / "synthetic.json").write_text(
                json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
            )

            config = {
                "project_name": "Synthetic Patch",
                "patch_version": "0.0.0-test",
                "game": {
                    "locres_relative_path": (
                        "StarlitSeason/Content/Localization/Game/ja/Game.locres"
                    ),
                    "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
                },
                "paths": {
                    "translations_dir": "translations/en",
                    "glossary_file": "translations/glossary.json",
                    "build_dir": "build",
                },
                "locres": {"format_version": 2},
                "validation": {"allow_untranslated_in_build": True},
                "packer": {"tool": None, "executable": None, "extra_args": []},
            }
            config_path = root / "config" / "project.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")

            result = build_patch(
                project_root=root,
                config_path=config_path,
                output_dir=root / "build_out",
                skip_validate=True,
            )

            self.assertEqual(result.entries_compiled, 2)
            mapping = read_locres(result.locres_path).to_mapping()
            self.assertEqual(mapping[("UI_Title", "MENU_NEW_GAME")].text, "New Game")
            self.assertEqual(mapping[("Commu_Prologue", "PROLOGUE_004")].text, jp_source)

    def test_cli_validate_stats_build_inspect_extract_flow(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            isolated_cfg = self._write_isolated_repo_config(repo_root, tmp_path)
            out_dir = tmp_path / "build_out"
            extracted_json = tmp_path / "extracted.json"

            self.assertEqual(cli_main(["--config", str(isolated_cfg), "validate"]), 0)
            self.assertEqual(cli_main(["--config", str(isolated_cfg), "stats"]), 0)
            self.assertEqual(
                cli_main(["--config", str(isolated_cfg), "build", "--output-dir", str(out_dir)]),
                0,
            )

            locres_file = out_dir / "staging" / "StarlitSeason/Content/Localization/In_UI/ja/In_UI.locres"
            self.assertTrue(locres_file.exists())
            self.assertEqual(cli_main(["inspect", str(locres_file)]), 0)
            self.assertEqual(
                cli_main(["extract", str(locres_file), "-o", str(extracted_json)]), 0
            )
            extracted = json.loads(extracted_json.read_text(encoding="utf-8"))
            self.assertEqual(len(extracted["entries"]), 156)

    def test_build_patch_compiles_populated_sns_and_skips_untranslated(self) -> None:
        """SNS builder auto-skips 0-translated catalogs and compiles populated ones into staging."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "translations" / "en").mkdir(parents=True)
            (root / "translations" / "sns").mkdir(parents=True)
            sns_src = root / "extracted" / "sns_all" / "StarlitSeason" / "Content" / "MD" / "SNS" / "Localize"
            sns_src.mkdir(parents=True)
            fake_uassetgui = root / "UAssetGUI.exe"
            fake_uassetgui.write_bytes(b"stub")

            # Base .uasset placeholders
            (sns_src / "idol_contact_chr_1001.uasset").write_bytes(b"base-1001")
            (sns_src / "idol_contact_chr_0101.uasset").write_bytes(b"base-0101")

            # Populated SNS catalog (1 translated row)
            (root / "translations" / "sns" / "idol_contact_chr_1001.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "sns_idol_contact_chr_1001",
                        "description": "SNS test",
                        "entries": [
                            {
                                "namespace": "idol_contact_chr_1001",
                                "key": "SNS_TITLE_1001_000",
                                "source": "明日からの予定について",
                                "target": "About Tomorrow's Schedule",
                                "status": "translated",
                                "speaker": "小鳥",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            # Untranslated SNS catalog (0 translated rows -> must be skipped)
            (root / "translations" / "sns" / "idol_contact_chr_0101.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "sns_idol_contact_chr_0101",
                        "description": "SNS untranslated",
                        "entries": [
                            {
                                "namespace": "idol_contact_chr_0101",
                                "key": "SNS_TITLE_0101_001",
                                "source": "一緒に、頑張りましょう",
                                "target": "",
                                "status": "untranslated",
                                "speaker": "春香",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            config = {
                "project_name": "SNS Build Test",
                "patch_version": "0.0.0-test",
                "game": {
                    "locres_relative_path": "StarlitSeason/Content/Localization/Game/ja/Game.locres",
                    "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
                },
                "paths": {
                    "translations_dir": str(root / "translations" / "en"),
                    "sns_translations_dir": str(root / "translations" / "sns"),
                    "glossary_file": str(root / "translations" / "glossary.json"),
                    "build_dir": str(root / "build"),
                },
                "tools": {"uassetgui": str(fake_uassetgui)},
                "sns": {"source_dir": str(sns_src)},
                "locres": {"format_version": 2},
                "validation": {"allow_untranslated_in_build": True},
                "packer": {"tool": None, "executable": None, "extra_args": []},
            }
            config_path = root / "config" / "project.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")

            def _fake_to_json(src: Path, dst: Path, exe: Path, *, ue_version: str = "VER_UE4_24") -> Path:
                sample = {
                    "Exports": [
                        {
                            "ObjectName": Path(src).stem,
                            "Table": {
                                "Data": [
                                    {
                                        "StructType": "SNSLocalizeTableBase",
                                        "Name": "SNS_TITLE_1001_000",
                                        "Value": [
                                            {"Name": "Character", "Value": "小鳥"},
                                            {"Name": "Japanese", "Value": "明日からの予定について"},
                                        ],
                                    }
                                ]
                            },
                        }
                    ]
                }
                Path(dst).write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
                return Path(dst)

            def _fake_from_json(src: Path, dst: Path, exe: Path) -> Path:
                dst_path = Path(dst)
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(Path(src).read_text(encoding="utf-8"))
                dst_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return dst_path

            with (
                mock.patch("imas_ss_tl.builder.uasset_to_json", side_effect=_fake_to_json),
                mock.patch("imas_ss_tl.builder.json_to_uasset", side_effect=_fake_from_json),
            ):
                result = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=root / "build_out",
                    skip_validate=True,
                )

            self.assertEqual(len(result.sns_files), 1)
            compiled = result.sns_files[0]
            self.assertEqual(compiled.table_name, "idol_contact_chr_1001")
            self.assertEqual(
                compiled.relative_path,
                "StarlitSeason/Content/MD/SNS/Localize/idol_contact_chr_1001.uasset",
            )
            self.assertEqual(compiled.rows_translated, 1)
            self.assertTrue(compiled.path.exists())
            # Untranslated 0101 was skipped
            skipped_path = (
                root
                / "build_out"
                / "staging"
                / "StarlitSeason/Content/MD/SNS/Localize/idol_contact_chr_0101.uasset"
            )
            self.assertFalse(skipped_path.exists())

            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["sns_files"]), 1)
            self.assertEqual(manifest["sns_files"][0]["table_name"], "idol_contact_chr_1001")

    def test_build_patch_compiles_populated_lyrics_and_skips_untranslated(self) -> None:
        """Lyrics builder auto-skips 0-translated catalogs and compiles populated ones into staging."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "translations" / "en").mkdir(parents=True)
            (root / "translations" / "lyrics").mkdir(parents=True)
            lyrics_src = root / "extracted" / "lyrics_all" / "StarlitSeason" / "Content" / "MD" / "Live" / "Lyric"
            lyrics_src.mkdir(parents=True)
            fake_uassetgui = root / "UAssetGUI.exe"
            fake_uassetgui.write_bytes(b"stub")

            (lyrics_src / "MD_Lyric_Sng001.uasset").write_bytes(b"base-sng001")
            (lyrics_src / "MD_Lyric_Sng002.uasset").write_bytes(b"base-sng002")

            # Populated lyrics catalog
            (root / "translations" / "lyrics" / "MD_Lyric_Sng001.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "lyrics_md_lyric_sng001",
                        "description": "Lyrics test",
                        "entries": [
                            {
                                "namespace": "MD_Lyric_Sng001",
                                "key": "1",
                                "source": "超えてゆく合図さ…",
                                "target": "That's the cue to break right through...",
                                "status": "translated",
                                "context": "1.30s-3.20s",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            # Untranslated lyrics catalog -> must be skipped
            (root / "translations" / "lyrics" / "MD_Lyric_Sng002.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "lyrics_md_lyric_sng002",
                        "description": "Lyrics untranslated",
                        "entries": [
                            {
                                "namespace": "MD_Lyric_Sng002",
                                "key": "1",
                                "source": "ハレルヤAre you ready?",
                                "target": "",
                                "status": "untranslated",
                                "context": "0.50s-2.00s",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            config = {
                "project_name": "Lyrics Build Test",
                "patch_version": "0.0.0-test",
                "game": {
                    "locres_relative_path": "StarlitSeason/Content/Localization/Game/ja/Game.locres",
                    "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
                },
                "paths": {
                    "translations_dir": "translations/en",
                    "lyrics_translations_dir": "translations/lyrics",
                    "glossary_file": "translations/glossary.json",
                    "build_dir": "build",
                },
                "tools": {"uassetgui": str(fake_uassetgui)},
                "lyrics": {"source_dir": str(lyrics_src)},
                "locres": {"format_version": 2},
                "validation": {"allow_untranslated_in_build": True},
                "packer": {"tool": None, "executable": None, "extra_args": []},
            }
            config_path = root / "config" / "project.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")

            def _fake_to_json(src: Path, dst: Path, exe: Path, *, ue_version: str = "VER_UE4_24") -> Path:
                sample = {
                    "Exports": [
                        {
                            "ObjectName": Path(src).stem,
                            "Table": {
                                "Data": [
                                    {
                                        "StructType": "MD_Lyric",
                                        "Name": "1",
                                        "Value": [
                                            {"Name": "Lyric", "Value": "超えてゆく合図さ…"},
                                            {"Name": "DisplayTime", "Value": 1.3},
                                            {"Name": "HiddenTime", "Value": 3.2},
                                        ],
                                    }
                                ]
                            },
                        }
                    ]
                }
                Path(dst).write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
                return Path(dst)

            def _fake_from_json(src: Path, dst: Path, exe: Path) -> Path:
                dst_path = Path(dst)
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(Path(src).read_text(encoding="utf-8"))
                dst_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return dst_path

            with (
                mock.patch("imas_ss_tl.builder.uasset_to_json", side_effect=_fake_to_json),
                mock.patch("imas_ss_tl.builder.json_to_uasset", side_effect=_fake_from_json),
            ):
                result = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=root / "build_out",
                    skip_validate=True,
                )

            self.assertEqual(len(result.lyrics_files), 1)
            compiled = result.lyrics_files[0]
            self.assertEqual(compiled.table_name, "MD_Lyric_Sng001")
            self.assertEqual(
                compiled.relative_path,
                "StarlitSeason/Content/MD/Live/Lyric/MD_Lyric_Sng001.uasset",
            )
            self.assertEqual(compiled.rows_translated, 1)
            self.assertTrue(compiled.path.exists())
            compiled_data = json.loads(compiled.path.read_text(encoding="utf-8"))
            self.assertEqual(
                compiled_data["Exports"][0]["Table"]["Data"][0]["Value"][0]["Value"],
                "That's the cue to break right through...",
            )
            # Untranslated Sng002 was skipped
            skipped_path = (
                root
                / "build_out"
                / "staging"
                / "StarlitSeason/Content/MD/Live/Lyric/MD_Lyric_Sng002.uasset"
            )
            self.assertFalse(skipped_path.exists())

            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["lyrics_files"]), 1)
            self.assertEqual(manifest["lyrics_files"][0]["table_name"], "MD_Lyric_Sng001")

    def test_build_patch_compiles_populated_misc_md_and_skips_untranslated(self) -> None:
        """MiscMD builder auto-skips 0-translated catalogs and compiles field-keyed ones into staging."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "translations" / "en").mkdir(parents=True)
            (root / "translations" / "misc_md" / "Home").mkdir(parents=True)
            misc_src = root / "extracted" / "misc_md_all" / "StarlitSeason" / "Content" / "MD"
            (misc_src / "Home").mkdir(parents=True)
            fake_uassetgui = root / "UAssetGUI.exe"
            fake_uassetgui.write_bytes(b"stub")

            (misc_src / "MD_Character.uasset").write_bytes(b"base-char")
            (misc_src / "Home" / "MD_HomeProducerTweet.uasset").write_bytes(b"base-tweet")

            # Populated MiscMD catalog (only chr0205.Age)
            (root / "translations" / "misc_md" / "MD_Character.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "misc_md_character",
                        "description": "MiscMD test",
                        "entries": [
                            {
                                "namespace": "MD_Character",
                                "key": "chr0205.Age",
                                "source": "永遠の17歳",
                                "target": "Eternal 17",
                                "status": "translated",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            # Untranslated MiscMD catalog -> must be skipped
            (root / "translations" / "misc_md" / "Home" / "MD_HomeProducerTweet.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "category": "misc_md_home_producer_tweet",
                        "description": "Untranslated MiscMD",
                        "entries": [
                            {
                                "namespace": "MD_HomeProducerTweet",
                                "key": "Producertweet_001_01.Tweet",
                                "source": "次の予定はどうするかな……？",
                                "target": "",
                                "status": "untranslated",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            config = {
                "project_name": "MiscMD Build Test",
                "patch_version": "0.0.0-test",
                "game": {
                    "locres_relative_path": "StarlitSeason/Content/Localization/Game/ja/Game.locres",
                    "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
                },
                "paths": {
                    "translations_dir": "translations/en",
                    "misc_md_translations_dir": "translations/misc_md",
                    "glossary_file": "translations/glossary.json",
                    "build_dir": "build",
                },
                "tools": {"uassetgui": str(fake_uassetgui)},
                "misc_md": {"source_dir": str(misc_src)},
                "locres": {"format_version": 2},
                "validation": {"allow_untranslated_in_build": True},
                "packer": {"tool": None, "executable": None, "extra_args": []},
            }
            config_path = root / "config" / "project.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")

            def _fake_to_json(src: Path, dst: Path, exe: Path, *, ue_version: str = "VER_UE4_24") -> Path:
                sample = {
                    "Exports": [
                        {
                            "ObjectName": Path(src).stem,
                            "Table": {
                                "Data": [
                                    {
                                        "StructType": "MD_Character",
                                        "Name": "chr0205",
                                        "Value": [
                                            {"Name": "Age", "Value": "永遠の17歳"},
                                            {"Name": "ID", "Value": 205},
                                        ],
                                    }
                                ]
                            },
                        }
                    ]
                }
                Path(dst).write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
                return Path(dst)

            def _fake_from_json(src: Path, dst: Path, exe: Path) -> Path:
                dst_path = Path(dst)
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(Path(src).read_text(encoding="utf-8"))
                dst_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return dst_path

            with (
                mock.patch("imas_ss_tl.builder.uasset_to_json", side_effect=_fake_to_json),
                mock.patch("imas_ss_tl.builder.json_to_uasset", side_effect=_fake_from_json),
            ):
                result = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=root / "build_out",
                    skip_validate=True,
                )

            self.assertEqual(len(result.misc_md_files), 1)
            compiled = result.misc_md_files[0]
            self.assertEqual(compiled.table_name, "MD_Character")
            self.assertEqual(
                compiled.relative_path,
                "StarlitSeason/Content/MD/MD_Character.uasset",
            )
            self.assertEqual(compiled.rows_translated, 1)
            self.assertTrue(compiled.path.exists())
            compiled_data = json.loads(compiled.path.read_text(encoding="utf-8"))
            self.assertEqual(
                compiled_data["Exports"][0]["Table"]["Data"][0]["Value"][0]["Value"],
                "Eternal 17",
            )
            self.assertEqual(compiled_data["Exports"][0]["Table"]["Data"][0]["Value"][1]["Value"], 205)
            skipped_path = (
                root
                / "build_out"
                / "staging"
                / "StarlitSeason/Content/MD/Home/MD_HomeProducerTweet.uasset"
            )
            self.assertFalse(skipped_path.exists())

            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["misc_md_files"]), 1)
            self.assertEqual(manifest["misc_md_files"][0]["table_name"], "MD_Character")

    def test_datatable_build_cache_hit_invalidation_and_no_cache(self) -> None:
        """DataTable build cache skips UAssetGUI on hit, invalidates on edit, and honors use_cache=False."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "translations" / "en").mkdir(parents=True)
            (root / "translations" / "sns").mkdir(parents=True)
            sns_src = root / "extracted" / "sns_all" / "StarlitSeason" / "Content" / "MD" / "SNS" / "Localize"
            sns_src.mkdir(parents=True)
            fake_uassetgui = root / "UAssetGUI.exe"
            fake_uassetgui.write_bytes(b"stub")

            (sns_src / "idol_contact_chr_1001.uasset").write_bytes(b"base-1001-uasset")
            (sns_src / "idol_contact_chr_1001.uexp").write_bytes(b"base-1001-uexp")

            cat_path = root / "translations" / "sns" / "idol_contact_chr_1001.json"

            def _write_catalog(target_text: str) -> None:
                cat_path.write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "category": "sns_idol_contact_chr_1001",
                            "description": "SNS cache test",
                            "entries": [
                                {
                                    "namespace": "idol_contact_chr_1001",
                                    "key": "SNS_TITLE_1001_000",
                                    "source": "明日からの予定について",
                                    "target": target_text,
                                    "status": "translated",
                                    "speaker": "小鳥",
                                }
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

            _write_catalog("About Tomorrow's Schedule")

            config = {
                "project_name": "Cache Test",
                "patch_version": "0.0.0-test",
                "game": {
                    "locres_relative_path": "StarlitSeason/Content/Localization/Game/ja/Game.locres",
                    "pak_filename": "pakchunk99-WindowsNoEditor_EnglishPatch_P.pak",
                },
                "paths": {
                    "translations_dir": str(root / "translations" / "en"),
                    "sns_translations_dir": str(root / "translations" / "sns"),
                    "glossary_file": str(root / "translations" / "glossary.json"),
                    "build_dir": str(root / "build"),
                },
                "tools": {"uassetgui": str(fake_uassetgui)},
                "sns": {"source_dir": str(sns_src)},
                "locres": {"format_version": 2},
                "validation": {"allow_untranslated_in_build": True},
                "packer": {"tool": None, "executable": None, "extra_args": []},
            }
            config_path = root / "config" / "project.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")

            def _fake_to_json(src: Path, dst: Path, exe: Path, *, ue_version: str = "VER_UE4_24") -> Path:
                sample = {
                    "Exports": [
                        {
                            "ObjectName": Path(src).stem,
                            "Table": {
                                "Data": [
                                    {
                                        "StructType": "SNSLocalizeTableBase",
                                        "Name": "SNS_TITLE_1001_000",
                                        "Value": [
                                            {"Name": "Character", "Value": "小鳥"},
                                            {"Name": "Japanese", "Value": "明日からの予定について"},
                                        ],
                                    }
                                ]
                            },
                        }
                    ]
                }
                Path(dst).write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
                return Path(dst)

            def _fake_from_json(src: Path, dst: Path, exe: Path) -> Path:
                dst_path = Path(dst)
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(Path(src).read_text(encoding="utf-8"))
                encoded = json.dumps(data, ensure_ascii=False)
                dst_path.write_text(encoded, encoding="utf-8")
                dst_path.with_suffix(".uexp").write_text(f"uexp:{encoded}", encoding="utf-8")
                return dst_path

            out_dir = root / "build_out"

            with (
                mock.patch("imas_ss_tl.builder.uasset_to_json", side_effect=_fake_to_json) as m_to,
                mock.patch("imas_ss_tl.builder.json_to_uasset", side_effect=_fake_from_json) as m_from,
            ):
                # 1. Cold build: compiles via UAssetGUI and populates cache.
                r1 = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=out_dir,
                    skip_validate=True,
                )
                self.assertEqual(m_to.call_count, 1)
                self.assertEqual(m_from.call_count, 1)
                self.assertTrue(r1.sns_files[0].path.exists())
                self.assertTrue(r1.sns_files[0].path.with_suffix(".uexp").exists())
                cache_dir = out_dir / ".cache" / "datatable_cache"
                self.assertTrue(cache_dir.exists())

                # 2. Warm build: exact same inputs -> cache hit, 0 new UAssetGUI calls.
                r2 = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=out_dir,
                    skip_validate=True,
                )
                self.assertEqual(m_to.call_count, 1)
                self.assertEqual(m_from.call_count, 1)
                self.assertEqual(r2.sns_files[0].sha256, r1.sns_files[0].sha256)
                self.assertEqual(r2.sns_files[0].rows_translated, 1)
                self.assertTrue(r2.sns_files[0].path.with_suffix(".uexp").exists())

                # 3. Catalog edit -> cache invalidation -> recompiles via UAssetGUI.
                _write_catalog("Updated Schedule Plan")
                r3 = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=out_dir,
                    skip_validate=True,
                )
                self.assertEqual(m_to.call_count, 2)
                self.assertEqual(m_from.call_count, 2)
                self.assertNotEqual(r3.sns_files[0].sha256, r2.sns_files[0].sha256)
                compiled_data = json.loads(r3.sns_files[0].path.read_text(encoding="utf-8"))
                self.assertEqual(
                    compiled_data["Exports"][0]["Table"]["Data"][0]["Value"][1]["Value"],
                    "Updated Schedule Plan",
                )

                # 4. use_cache=False -> bypasses cache and recompiles even without changes.
                r4 = build_patch(
                    project_root=root,
                    config_path=config_path,
                    output_dir=out_dir,
                    skip_validate=True,
                    use_cache=False,
                )
                self.assertEqual(m_to.call_count, 3)
                self.assertEqual(m_from.call_count, 3)
                self.assertEqual(r4.sns_files[0].sha256, r3.sns_files[0].sha256)

                # 5. CLI --no-cache flag also bypasses cache.
                rc = cli_main(
                    [
                        "--config",
                        str(config_path),
                        "build",
                        "--output-dir",
                        str(out_dir),
                        "--skip-validate",
                        "--no-cache",
                    ]
                )
                self.assertEqual(rc, 0)
                self.assertEqual(m_to.call_count, 4)
                self.assertEqual(m_from.call_count, 4)

    def test_cli_find_searches_all_catalog_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "translations" / "en").mkdir(parents=True)
            (root / "translations" / "commu").mkdir(parents=True)
            (root / "config").mkdir(parents=True)

            (root / "translations" / "en" / "ui.json").write_text(
                json.dumps(
                    {
                        "category": "ui",
                        "entries": [
                            {
                                "namespace": "ST_Out_UI",
                                "key": "UI_001",
                                "source": "天井 努",
                                "target": "Tsutomu Amai",
                                "status": "proofread",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (root / "translations" / "commu" / "CML_test.json").write_text(
                json.dumps(
                    {
                        "category": "cml_test",
                        "entries": [
                            {
                                "namespace": "CML_test",
                                "key": "test_001",
                                "source": "プロデューサーさん",
                                "target": "Hey, Producer-san!",
                                "status": "proofread",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cfg_path = root / "config" / "project.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "paths": {
                            "translations_dir": "translations/en",
                            "commu_translations_dir": "translations/commu",
                        }
                    }
                ),
                encoding="utf-8",
            )

            self.assertEqual(cli_main(["--config", str(cfg_path), "find", "amai"]), 0)
            self.assertEqual(cli_main(["--config", str(cfg_path), "find", "プロデューサー", "--field", "source"]), 0)
            self.assertEqual(cli_main(["--config", str(cfg_path), "find", "NONEXISTENT_XYZ"]), 1)


if __name__ == "__main__":
    unittest.main()
