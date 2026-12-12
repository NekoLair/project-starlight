# Contributing to Project STARLIGHT

Thank you for helping make **Project STARLIGHT** (by NekoLair) the best possible English experience for **THE iDOLM@STER: STARLIT SEASON**!

Whether you're a player who spotted a single typo in-game or an editor who wants to polish an entire idol route, you are welcome here.

---

## Option A: Report a Typo, Mistranslation, or UI Overflow (No Coding Required!)

You do **not** need Git, Python, or JSON knowledge to contribute:
1. Take a quick screenshot of the line or UI box in-game.
2. Open an issue using our structured forms:
   - **[Translation / Typo / Voice Issue](.github/ISSUE_TEMPLATE/translation-issue.yml)** — wrong name, awkward phrasing, out-of-character line, or typo.
   - **[UI Text Overflow / Clipping](.github/ISSUE_TEMPLATE/ui-overflow.yml)** — text cut off, overlapping a badge, or showing raw `<tag>` markup.
   - **[Technical / Patch Bug](.github/ISSUE_TEMPLATE/bug-report.yml)** — crash, missing text, or build/toolchain issue.

---

## Option B: Edit Translations & Open a Pull Request

### 1. Find the Exact File in Seconds
Don't manually hunt through 291 JSON files—use the built-in `find` command:

```powershell
$env:PYTHONPATH = "src"
python -m imas_ss_tl find "text you saw in-game"
# Or search by Japanese source text:
python -m imas_ss_tl find "天井" --field source
```

It prints the exact catalog file path, entry `key`, Japanese `source`, and English `target`.

### 2. Edit in JSON or Spreadsheets (CSV)
- Edit the `target` field directly in the JSON catalog—and change `"status": "translated"` to **`"status": "proofread"`** once you've verified a line against the Japanese source! (All initial v1.0.0-beta entries start at `"translated"` so `"proofread"` accurately tracks human-reviewed progress in `imas-tl stats`.)
- **Or** export any catalog to CSV, edit in Excel / LibreOffice / Google Sheets, and re-import:
  ```powershell
  python -m imas_ss_tl export-csv translations\commu\Main\CML_main_0001_A.json -o main01.csv
  python -m imas_ss_tl import-csv main01.csv translations\commu\Main\CML_main_0001_A.json
  ```

### 3. Follow Style, Voice & Pixel-Verified UI Budgets
Consult [`docs/TRANSLATION_GUIDE.md`](docs/TRANSLATION_GUIDE.md), [`translations/glossary.json`](translations/glossary.json), and [`translations/characters.json`](translations/characters.json).

**Hard Engine & UI Guardrails (Never Violate):**
- **Never drop or alter placeholders** (`{0}`, `{Name}`, `%s`) or UE4 tags (`<col_sys>`, `<pop_G>`, `<img id="emoji_0X"/>`, `</>`).
- **Never put a newline inside a `<tag>...</>` span** — UE4 `RichTextBlock` fails to parse multiline tags and prints raw markup on screen.
- **Commu dialogue**: `<= 2` lines, `<= 48` visible chars/line (LF `\n`).
- **Commu choice pills (`選択肢`)**: single line, `<= 26` chars (no `\n`).
- **SNS chat bubbles**: `<= 3` lines, `<= 42` visible chars/line (`<img id="emoji_0X"/>` counts as 2 chars).
- **SNS titles (`SNS_TITLE_*`)**: single line, `<= 26` chars.
- **Tutorial bodies (`TUTORIAL_DETAIL_*`)**: `<= 3` lines, `<= 54` visible chars/line (CRLF `\r\n`).
- **Typography**: Double quotes `""` (not single quotes `'...'`), fullwidth tilde `～` (U+FF5E), Unicode ellipsis `…` (U+2026), zero raw markdown `*...*`.
- **Never commit copyrighted game assets**: `.gitignore` blocks `.pak`, `.sig`, `.uasset`, `.uexp`, `.locres`, `extracted/`, `build/`, and `config/local.json`.

### 4. Verify Before Opening a PR
Run the exact same checks our GitHub Actions CI runs:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
python -m imas_ss_tl validate --strict --check-glossary
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\commu
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\sns
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\lyrics
python -m imas_ss_tl validate --strict --check-glossary --translations-dir translations\misc_md
```

All unit tests must pass and all 5 validation runs must exit with `0` errors and `0` warnings.

---

## Licensing of Contributions

By submitting a pull request to Project STARLIGHT:
- Code contributions under `src/` and `tests/` are licensed under the **MIT License** (`LICENSE`).
- Translation, glossary, and documentation contributions under `translations/` and `docs/` are licensed under **CC BY-NC-SA 4.0** (`LICENSE-TRANSLATIONS`).
