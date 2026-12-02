# Nintendo (Switch, Wii, 3DS, DS) Profile

Evidence state: `documented-external`; standard Nintendo reverse-engineering pipelines for Nintendo Switch, Wii, Nintendo 3DS, and DS games dumped by the user.

## Identification
- **Switch:** `.nsp`, `.xci`, or unpacked folders containing `romfs/` and `exefs/`, or Title ID folders (`0100xxxxxxxxxxxx`).
- **3DS:** `.3ds`, `.cia`, or decrypted `RomFS`.
- **DS:** `.nds` ROMs with standard nitro filesystem (`arm9.bin`, `data/`).
- **Wii / GameCube:** `.iso`, `.wbfs`, or `sys/` and `files/` folders.

## Localization Locations
- **Switch RomFS:** Standard container for game assets. Use LayeredFS (`atmosphere/contents/<title_id>/romfs/`) for zero-risk, non-destructive modding on emulators (Ryujinx, Yuzu) or custom firmware.
- **Nintendo Text Formats:**
  - `MSBT` (Message Studio Binary Text): Nintendo's universal rich text format. Handled via `msbt-py` or `Kuriimu2`.
  - `SAR / SARC`: Archive containers containing strings, fonts, and logic.
  - `BFLIM / BNTX`: Nintendo texture containers for UI and logos.
  - `BCFNT / BFNT`: Nintendo binary font formats.

## Arabic and Fonts
- Many Switch games built on modern frameworks (Unity, Unreal, native Nintendo engine) support UTF-8 or UTF-16LE.
- If native HarfBuzz/BiDi is missing, pre-shape text via `arabic_reshaper` and `python-bidi` while preserving Nintendo text tags (`[style:...]`, `[wait:...]`, `\n`).
- Binary fonts (`.bfnt`, `.bcfnt`) can have glyph slots injected via `msdf-atlas-gen` or `FontTools` with `Presentation Forms-B`.

## Workflow
1. Identify Title ID and locate `romfs`.
2. Extract targeted `MSBT` / text files.
3. Translate preserving all control tags and token masking (`0xE000`).
4. Place modified files inside `LayeredFS` directory structure (`romfs/...`).
5. Test in emulator (Ryujinx / Dolphin / Citra) or console.
6. Package as a clean ZIP ready to drop into the user's mod or emulator directory.
