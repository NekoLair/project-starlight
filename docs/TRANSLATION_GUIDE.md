# Translation Style Guide — THE iDOLM@STER: STARLIT SEASON

This guide keeps translations consistent across all 29 Project LUMINOUS idols, Diamant, 765Pro/961Pro staff, and UI menus.

---

## 1. Core Principles

- **Natural, readable English first** while preserving each idol's distinct personality and charm.
- **Consistency over improvisation**: Check `translations/glossary.json` and `translations/characters.json` before coining terms.
- **Respect UI boundaries**: English text is often wider in character count than Japanese. Keep button labels crisp and break dialogue lines intentionally so they fit inside in-game text boxes.

---

## 1.5. Unique Character Voices & Readability Guardrails

Distinctive speech styles are a core part of *THE iDOLM@STER*, **but English readability always comes first**. Never tack literal romanized Japanese sentence-ending particles onto English sentences (e.g., **do NOT write** `, nyi!`, `, nyii!`, `, dayu!`, `-nya~!`, `, de gozaru`, `, desu wa`, or raw romaji SFX like `Bishii☆`, `Upya!`, `Ukkya♪`, `Nyahhoi!`). Convey the character's energy through **natural English word choice, rhythm, and punctuation**, while keeping only their truly iconic catchphrases sparingly:

- **Kirari Moroboshi (`諸星 きらり`)**: Warm, big-hearted, ultra-bubbly, and playful—NOT unreadable baby-talk!
  - **Keep sparingly (iconic)**: `Kirarin☆` (3rd-person self-reference when present in JP), `P-chan`, `hapihapi` (or `happy-happy`), and occasional `Nyowa?!` for big surprised reactions.
  - **Avoid**: Romanized sentence-enders (`nyi`, `nyii`, `dayu`, `-nya`), raw romaji interjections (`Upya`, `Ukkya`, `Ukyaa`, `Bishii`, `Nyahhoi`, `Nyufufu`, `Wehehe`), and excessive vowel stretching on every word. Translate `にぃ` / `だゆ` / `おにゃーしゃー` into bright, cheerful, natural English (`"Yay!"`, `"Ooh!"`, `"Hehe♪"`, `"Kirarin is totally ready to go♪"`, `"Nice to meet you☆"`).
- **Ranko Kanzaki (`神崎 蘭子`)**: Dramatic gothic *chuunibyou* metaphors paired with clear, earnest parenthetical `(Ranko Log)` plain translations whenever present in JP. Keep her poetic flair vivid yet cleanly readable.
- **Takane Shijou (`四条 貴音`)**: Regal, poised, and slightly formal/archaic English (`"Indeed"`, `"Most splendid"`, `"Pray tell"`), without turning into unreadable faux-Shakespeare.
- **Rinze Morino (`杜野 凛世`)**: Soft-spoken, deeply polite, composed Yamato Nadeshiko cadence (gentle formal English, never stiff or robotic).
- **Anzu Futaba (`双葉 杏`)**: Deadpan, witty, perpetually work-averse slack-off humor.
- **Hibiki Ganaha (`我那覇 響`)**: Upbeat, confident, friendly, energetic tomboyish warmth (translate Okinawan/casual `自分` warmth naturally without forced dialect spelling).
- **Ami & Mami Futami (`双海 亜美・真美`)**: Cheeky, mischievous, teasing twin energy (`Nii-chan`, playful nicknames, upbeat slang).
- **Nana Abe (`安部 菜々`)**: Sparkling, hyper-cheerful self-proclaimed eternal-17 Usamin idol voice (with occasional comedic slip-ups into tired adult realism when present in JP).

---

## 2. Names, Agencies, and Honorifics

- **Name Order**: Western order (`Given Surname`), e.g. `Haruka Amami`, `Kohaku Okuzora`, `Junjiro Takagi`.
- **Honorifics Policy**:
  - Keep iconic character-defining forms of address where appropriate in *THE iDOLM@STER* (e.g. Haruka's `Producer-san`, Miki's `Honey`, Ami/Mami's `Nii-chan`, Kirari's `P-chan`).
  - Between idols, preserve `-chan`, `-san`, or `-senpai` when it meaningfully reflects cross-agency respect or character dynamics; drop redundant `-san` where smooth English phrasing reads better.
- **Branches & Units**:
  - `765PRO ALLSTARS` / `765 Production` (`765Pro`)
  - `Cinderella Girls`
  - `Million Live!`
  - `Shiny Colors`
  - `Project LUMINOUS` (always capitalize `LUMINOUS`)
  - `Diamant` (`961 Production` / `961Pro`)

---

## 3. Formatting Tokens & Control Codes

Never delete, rename, or alter the syntax of engine placeholders or rich-text tags:

| Pattern | Example | Rule |
|---|---|---|
| Indexed placeholders | `{0}`, `{1}` | Keep exact indices; you may reorder them to match English grammar. |
| Named placeholders | `{IdolName}`, `{Score}` | Keep exact spelling and casing. |
| Printf placeholders | `%s`, `%d` | Keep count and type identical. |
| Unreal RichText tags | `<Accent>...</>`, `<Highlight>...</>` | Always preserve matching opening and closing `</>` tags. |
| Line breaks | `\n` | Match the dialogue box line budget (`max_lines`, typically 2–3 lines). |

Run `python -m imas_ss_tl validate --check-glossary` to verify all tokens automatically.

---

## 4. Entry Status Lifecycle

| Status | Meaning | Included in Build? |
|---|---|---|
| `untranslated` | Raw Japanese string; not started yet | Falls back to Japanese `source` |
| `draft` | Rough or work-in-progress translation | Yes (`target` used) |
| `fuzzy` | Source JP text changed during a merge; needs review | Yes (`target` used) |
| `translated` | Complete translation ready for editor review | Yes (`target` used) |
| `proofread` | Edited, verified against glossary and UI limits | Yes (`target` used) |
