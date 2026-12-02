# PlayStation 3 (PS3) Profile

Evidence state: `documented-external`; standard PS3 game localization and reverse-engineering pipeline for decrypted ISO or folder-format games dumped by the user.

## Identification
- PS3 Game folder structure containing:
  - `PS3_GAME/PARAM.SFO`
  - `PS3_GAME/USRDIR/EBOOT.BIN`
  - `PS3_GAME/USRDIR/...`
- Title ID format: `BLESxxxxx`, `BLUSxxxxx`, `NPEBxxxxx`, `NPUBxxxxx`.

## Localization Locations
- **Game Assets:** Located inside `USRDIR/`.
- **Text:** Often in standard game engine formats (Unreal Engine 3 `.upk`, CryEngine `.pak`, proprietary `.bin` or `.dat`).
- **Fonts:** Often `.pgf` (PlayStation Graphic Font) or standard `.ttf`/`.otf` or bitmap textures (`.dds`).
- **Metadata:** `PARAM.SFO` can be edited to display Arabic or modified titles in the XMB menu.

## Arabic and Fonts
- Inject Arabic glyphs into `.ttf`/`.otf` or replace bitmap font sheets using `DirectXTex` / `texconv` for DDS textures.
- Shape text with `arabic_reshaper` and BiDi if the game engine does not support native RTL.
- Respect byte length limits when editing fixed C-strings in binaries.

## Workflow
1. Extract PS3 game folder or mount decrypted ISO.
2. Verify game boots in RPCS3 or on CFW PS3.
3. Extract and localize text/fonts.
4. Replace assets inside `USRDIR/`.
5. Test with RPCS3 emulator.
6. Package as a delta patch or mod folder ready for RPCS3 (`dev_hdd0/game/<TITLE_ID>/`) or console.
