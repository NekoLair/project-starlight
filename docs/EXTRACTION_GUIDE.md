# Extraction Guide — THE iDOLM@STER: STARLIT SEASON (PC / Steam)

This beginner-friendly guide walks through extracting localization and text files from your legal Steam copy of **THE iDOLM@STER: STARLIT SEASON** so you can translate them with this project's toolchain.

> **Important:** Always extract into the gitignored `extracted/` folder inside this repository. **Never** commit `.pak`, `.sig`, `.uasset`, `.uexp`, or `.locres` files to Git!

---

## What You Need

1. **A legal Steam installation of *THE iDOLM@STER: STARLIT SEASON***:
   - Default folder: `C:\Program Files (x86)\Steam\steamapps\common\StarlitSeason\StarlitSeason\Content\Paks\`
   - You will see `pakchunk0-WindowsNoEditor.pak` (and matching `.sig` files).
2. **FModel** (recommended GUI browser for Unreal Engine 4 `.pak` archives):
   - Download the latest release from <https://fmodel.app/> (or GitHub `4sval/FModel`).
3. **Optional tools (for DataTables & repacking)**:
   - **repak** (<https://github.com/trumank/repak>) or **UnrealPak** — to pack your `build/staging/` folder into a `.pak` mod.
   - **UAssetGUI** (<https://github.com/atenfyr/UAssetGUI>) — if some dialogue/UI text is stored in `.uasset`/`.uexp` DataTables rather than `.locres`.

---

## Step 1: Configure FModel for Starlit Season

1. Open **FModel**.
2. Go to **Directory -> Selector** (or add a new game entry on first launch):
   - **Game Directory**: Point to your Steam `StarlitSeason\StarlitSeason\Content\Paks` folder.
   - **UE Version**: Select **`GAME_UE4_24`** (**Unreal Engine 4.24**).
3. Click **OK** to load the archive list.

### Step 1B: AES Key (Encrypted `.pak` Archives)
*THE iDOLM@STER: STARLIT SEASON*'s `.pak` files use standard Unreal Engine AES-256 encryption:
- In FModel, open **Directory -> AES** and enter the game's 256-bit hex AES key (`0x...`) for `pakchunk0-WindowsNoEditor.pak` (available in the community Unreal modding forums such as Gildor's UE4 forum under *The Idolmaster Starlit Season*).
- Once the key is set, double-click `pakchunk0-WindowsNoEditor.pak` (or click **Load -> All**). If the folder tree expands (`StarlitSeason/Content/...`), decryption succeeded!

---

## Step 2: Locate & Export Text Files

Inside FModel's folder tree, look in two places:

### A. Unreal `.locres` Localization Tables
1. Browse to `StarlitSeason/Content/Localization/` (for example `Localization/Game/ja/Game.locres` or similarly named `.locres` files).
2. Right-click the `.locres` file -> **Save Raw Data (.locres)** (or **Export**).
3. Copy the exported `.locres` file into this repo's gitignored folder:
   ```text
   extracted/Game.locres
   ```

### B. DataTable / StringTable Assets (`.uasset` + `.uexp`)
Many Bandai Namco / ILCA UE4 games also keep Commu scripts, song titles, skills, and UI strings inside DataTable `.uasset` files (often under folders like `StarlitSeason/Content/DataTable/`, `StarlitSeason/Content/Text/`, or `StarlitSeason/Content/Scenario/`):
1. In FModel, search with `Ctrl+Shift+F` (Packages -> Search) for keywords like `Text`, `Msg`, `Talk`, `Commu`, `Loc`, or `DT_`.
2. Double-click a `.uasset` in FModel to preview its parsed JSON right inside FModel!
3. To export for editing/analysis:
   - Right-click -> **Save Properties (.json)** to inspect the exact structure, OR
   - Right-click -> **Export Raw Data (.uasset)** (exports both `.uasset` and `.uexp`) into `extracted/` so we can inspect/edit it with UAssetGUI or write a dedicated Python adapter in `src/imas_ss_tl/`.

---

## Step 3: Import `.locres` Into This Project

Once you have `extracted/Game.locres`, run our CLI from the repo root:

```powershell
$env:PYTHONPATH = "src"

# 1. Inspect namespaces & entry counts
python -m imas_ss_tl inspect extracted/Game.locres

# 2. Extract to a raw JSON catalog (stays inside gitignored extracted/)
python -m imas_ss_tl extract extracted/Game.locres -o extracted/game_raw.json

# 3. Merge into a tracked translation catalog (or save as a new file under translations/en/)
python -m imas_ss_tl merge extracted/game_raw.json translations/en/ui_core.json

# 4. Check progress
python -m imas_ss_tl stats
```

Or simply invoke `/sync-locres extracted/Game.locres translations/en/ui_core.json` in OpenCode or Antigravity!

---

## Step 4: Build & Install Your Test Patch

1. Compile the staged `.locres`:
   ```powershell
   $env:PYTHONPATH = "src"
   python -m imas_ss_tl build
   ```
2. Pack `build/staging/` into a `.pak` using **repak**:
   ```powershell
   repak pack build/staging build/pakchunk99-WindowsNoEditor_EnglishPatch_P.pak
   ```
3. Copy `pakchunk0-WindowsNoEditor.sig` from your Steam `Paks` folder and rename the copy to:
   ```text
   pakchunk99-WindowsNoEditor_EnglishPatch_P.sig
   ```
4. Create a `~mods` folder inside `<Steam>/steamapps/common/StarlitSeason/StarlitSeason/Content/Paks/` and drop **both** `.pak` and `.sig` inside `~mods/`.
5. Launch the game and verify your translated strings in-game!
