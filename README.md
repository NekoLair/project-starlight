# Project STARLIGHT — THE iDOLM@STER: STARLIT SEASON English Patch

> **By [NekoLair](https://github.com/NekoLair)** · **Current Release: `v1.0.1-beta`** · **100% Translated (`87,770 / 87,770` strings across 291 catalogs — Open for Community Proofreading!)**

**Project STARLIGHT** is a complete, community-open English fan-translation patch and pure-Python Unreal Engine 4.24 localization toolchain for **THE iDOLM@STER: STARLIT SEASON** (PC / Steam).

> **Legal Notice:** This repository contains **only** original fan-translation catalogs, glossaries, documentation, and open-source tooling. **No copyrighted game assets** (`.pak`, `.sig`, `.uasset`, `.uexp`, `.locres`, audio, or textures) are committed or stored here. You must own a legitimate Steam copy of *THE iDOLM@STER: STARLIT SEASON* to use or build this patch.

---

## Screenshots

| Office Hub & Menu UI | Commu Choices |
| :---: | :---: |
| ![Office Hub & Menu UI](docs/screenshots/preview-office.jpg) | ![Commu Choices](docs/screenshots/preview-commu.jpg) |
| **SNS / Mobile Chat (with Emojis)** | **STAGE FOR YOU!** |
| ![SNS / Mobile Chat](docs/screenshots/preview-sns.jpg) | ![STAGE FOR YOU!](docs/screenshots/preview-s4u.jpg) |

---

## Translation Coverage (`100.00%`)

| Category | Directory | Catalogs | Strings | Status |
|---|---|---:|---:|---|
| UI, System, Menus, Tutorials & Metadata (`.locres`) | `translations/en/` | 64 | `11,788 / 11,788` | Translated (Beta — Proofreading Open) |
| Commu Dialogue Scripts (Main, Append, Contacts, All Idol Routes) | `translations/commu/` | 163 | `59,361 / 59,361` | Translated (Beta — Proofreading Open) |
| SNS / Mobile Chat Threads (All Idols & Staff) | `translations/sns/` | 30 | `15,153 / 15,153` | Translated (Beta — Proofreading Open) |
| Live Song Lyrics | `translations/lyrics/` | 30 | `824 / 824` | Translated (Beta — Proofreading Open) |
| Calendar, Home Tweets, Staff Roll & Character Profile | `translations/misc_md/` | 4 | `644 / 644` | Translated (Beta — Proofreading Open) |
| **TOTAL** | **All 5 Pipelines** | **291** | **`87,770 / 87,770`** | **100% Translated (Community Review Open)** |

### Highlights
- **Full Game Coverage**: Every menu, tutorial, Commu route, SNS thread (with all emoji tags preserved), live song lyric track, calendar/home tweet, and credit roll is translated and edited for natural English flow.
- **Pixel-Verified UI Fit**: Checked across real Steam screenshots so dialogue boxes, choice pills, SNS bubbles, skill boards, and tutorials fit cleanly without clipping.
- **Custom Font Support (`Nekolair Maru`)**: Pure-stdlib TrueType vertical-metric normalizer (`src/imas_ss_tl/font_patch.py`) and OFL-1.1 compliant font renaming (`docs/FONT_LICENSE_OFL.txt`) for crisp, balanced English typography in UE4.24.
- **Zero-Dependency Python Toolchain**: Pure Python 3.10+ standard library CLI (`imas-tl` / `python -m imas_ss_tl`) with SHA-256 incremental DataTable caching, strict QA validation, CSV export/import, and instant cross-catalog search (`imas-tl find`).

---

## Installation (Players — Ready-to-Drop Release Zip)

1. Download the latest release zip (`ProjectSTARLIGHT_v1.0.1-beta.zip`) from the **Releases** page.
2. Open your Steam installation folder:
   ```text
   <Steam>\steamapps\common\StarlitSeason\StarlitSeason\Content\Paks\
   ```
3. Create a `~mods` folder inside `Paks\` if it does not already exist.
4. Copy **both** `pakchunk99-WindowsNoEditor_ProjectSTARLIGHT_P.pak` and `pakchunk99-WindowsNoEditor_ProjectSTARLIGHT_P.sig` into `~mods\`.
5. Launch the game through Steam and enjoy!

---

## Building From Source (Developers & Modders)

Requires **Python 3.10+** (no third-party Python packages required).

```powershell
# Optional: install CLI command `imas-tl`
pip install -e .

# Run unit tests & strict QA across all 5 catalog directories
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
python -m imas_ss_tl validate --strict --check-glossary
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\commu
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\sns
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\lyrics
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\misc_md

# Search any English or Japanese line across all 291 catalogs
python -m imas_ss_tl find "Crystal Winter"
```

To compile the full `.pak` from your legitimate Steam copy of the game:
1. Follow [`docs/EXTRACTION_GUIDE.md`](docs/EXTRACTION_GUIDE.md) and [`docs/TECHNICAL_NOTES.md`](docs/TECHNICAL_NOTES.md) to extract vanilla `.locres` and `.uasset` tables into gitignored `extracted/`.
2. Create a gitignored `config/local.json` pointing to your local `repak.exe`, `UAssetGUI.exe`, vanilla `.sig` file, and optional custom `.ttf` font.
3. Run:
   ```powershell
   $env:PYTHONPATH = "src"
   python -m imas_ss_tl build
   ```
4. Copy the generated `build\pakchunk99-WindowsNoEditor_ProjectSTARLIGHT_P.pak` and `.sig` into your game's `~mods\` folder.

---

## Contributing

Found a typo, awkward line, character-voice slip, or UI overflow? **You don't need to know Git or JSON to help!**
- **Report in 1 minute**: Open a [Translation Issue](../../issues/new?template=translation-issue.yml) or [UI Overflow Report](../../issues/new?template=ui-overflow.yml) with a screenshot and what you saw.
- **Submit fixes directly**: See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`docs/TRANSLATION_GUIDE.md`](docs/TRANSLATION_GUIDE.md) for our `imas-tl find` lookup tool, CSV workflow, UI line-length budgets, and pull request checklist.

---

## Credits & Acknowledgments

- **NekoLair (`okapucino`)** — Project creator, direction, QA playtesting, and release stewardship.
- **Project STARLIGHT Contributors** — Translation review, bug reports, and community feedback.
- **Font Attribution**: **Nekolair Maru** is derived from [Zen Maru Gothic](https://github.com/googlefonts/zen-marugothic) (*Copyright 2021 The Zen Maru Gothic Authors*), customized, renamed, and metric-normalized under the SIL Open Font License 1.1 (`docs/FONT_LICENSE_OFL.txt`).
- **Workflow Note**: Initial localization drafts were accelerated with AI-assisted tooling, followed by full-corpus deep editing, character-voice standardization, automated QA, and real in-game Steam playtesting. Community proofreading and human PRs are warmly welcomed!

---

## License

- **Toolchain & Code (`src/`, `tests/`)**: [MIT License](LICENSE) — `Copyright (c) 2026 NekoLair and Project STARLIGHT Contributors`
- **Translations & Docs (`translations/`, `docs/`)**: [CC BY-NC-SA 4.0](LICENSE-TRANSLATIONS)
- **Custom Font (`Nekolair Maru`)**: [SIL Open Font License 1.1](docs/FONT_LICENSE_OFL.txt)
