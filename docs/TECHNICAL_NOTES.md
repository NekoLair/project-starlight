# Technical Notes — UE4 Modding & Localization for Starlit Season

## 1. Engine & Directory Structure

*THE iDOLM@STER: STARLIT SEASON* (PC / Steam) is built on **Unreal Engine 4** under the project folder `StarlitSeason`.

Typical Steam installation path:

```text
<SteamLibrary>/steamapps/common/StarlitSeason/
└── StarlitSeason/
    └── Content/
        └── Paks/
            ├── pakchunk0-WindowsNoEditor.pak
            ├── pakchunk0-WindowsNoEditor.sig
            └── ~mods/
                ├── pakchunk99-WindowsNoEditor_EnglishPatch_P.pak
                └── pakchunk99-WindowsNoEditor_EnglishPatch_P.sig
```

### Key Modding Rules
- **Mount Priority**: Placing `.pak` archives inside `~mods/` with a `_P.pak` suffix ensures Unreal Engine mounts them with higher priority than base `pakchunk*.pak` files.
- **`.sig` File Requirement**: UE4 signature verification expects a `.sig` file matching the mod `.pak` filename. Copying `pakchunk0-WindowsNoEditor.sig` and renaming it to match your mod `.pak` satisfies standard UE4 checks (unless using a signature bypass mod).
- **Mod Organizer 2**: The build script generates a `build/meta.ini` compatible with the community `StarlitSeasonMO2` plugin.

---

## 2. Where Text Lives in Unreal Engine 4 Games

UE4 Japanese games typically store text in one or more of the following layers:

1. **Localization Resources (`.locres`)**:
   - Standard UE4 `FTextLocalizationResource` binary tables (usually under `StarlitSeason/Content/Localization/Game/<culture>/Game.locres`).
   - Supported natively by `src/imas_ss_tl/locres.py` (reads v1/v2/v3, compiles v1 Compact & v2 Optimized with `FCrc::StrCrc32` hashes and deduplicated string tables).
2. **DataTable / StringTable Assets (`.uasset` + `.uexp`)**:
   - Many Bandai Namco / ILCA UE4 titles store Commu scripts, song lyrics, item descriptions, and UI tables inside `UDataTable` or `UStringTable` assets.
   - Recommended community tools for inspecting/extracting `.uasset`/`.uexp`:
     - **FModel** (browse `.pak` archives, locate localization and DataTable paths)
     - **UAssetGUI** (export/import `.uasset` DataTables as JSON)
     - **repak** or **UnrealPak** (unpack and repack `.pak` archives)
   - Future milestone: Add a `datatable.py` adapter in `src/imas_ss_tl/` once the exact DataTable struct schemas from your extracted game dump are mapped.

---

## 3. Font & Text Wrapping Considerations

- Japanese UE4 games frequently ship with proportional CJK fonts whose Latin glyphs may be full-width or slightly wide for English paragraphs.
- If Latin spacing looks overly wide or clipped in-game, plan a font asset override (`.ufont` / `UFont` composite face replacement inside the mod `.pak`) with clean half-width proportional Latin metrics.
- Until exact per-widget pixel widths are measured in-game, `config/project.json` enforces conservative defaults (`default_max_line_length: 58`, `default_max_lines: 3`), overridable per string via `max_length` and `max_lines`.

---

## 4. Automated Packing with `repak` or `UnrealPak`

To have `python -m imas_ss_tl build` produce the `.pak` automatically, set `packer` in `config/project.json`:

```json
"packer": {
  "tool": "repak",
  "executable": "C:/Tools/repak/repak.exe",
  "extra_args": []
}
```

Or pass flags directly on the command line:

```bash
python -m imas_ss_tl build --packer-tool repak --packer-executable C:/Tools/repak/repak.exe
```
