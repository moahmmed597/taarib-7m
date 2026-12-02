"""Build a Frostpunk 2 pak whose Arabic comes from a different OFL face (installer font choice).

Takes the original Latin .ufont files (fp2_extract_fonts.py), merges the Arabic of --arabic into each Barlow /
BarlowCondensed / BarlowSemiCondensed face at the matching weight (merge_arabic_font.merge), scales the Arabic
glyphs so the face looks as big as the primary one (scale_arabic_glyphs.scale_font), puts the result into a
copy of the shipped pak contents (CrimsonPro faces and every other file unchanged) and repacks it
(V11, seed 0x0E83039D). Verifies that only the Barlow* faces differ from the shipped pak.

usage: python work/tools/fp2_face_variant.py --arabic <vf or ttf> --scale 1.35 --out build/font_variants/fp2/kufi/zz_Taarib_Arabic_P.pak
          [--base-pak build/font_variants/fp2/shipped/zz_Taarib_Arabic_P.pak] [--orig build/fonts_dl/orig_fp2]
Weights: Thin 100, ExtraLight 200, Light 300, Regular 400, Medium 500, SemiBold 600, Bold 700, ExtraBold 800,
Black 900 (clamped to the face's own range when it is a variable font).
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "work/tools"))
import merge_arabic_font as M  # noqa: E402
import scale_arabic_glyphs as S  # noqa: E402

REPAK = ROOT / ".tools/repak-0.2.3/repak.exe"
SEED = str(0x0E83039D)
W = {"Thin": 100, "ExtraLight": 200, "Light": 300, "Regular": 400, "Italic": 400, "Medium": 500, "SemiBold": 600,
     "Bold": 700, "ExtraBold": 800, "Black": 900}
FAMS = ("Barlow", "BarlowCondensed", "BarlowSemiCondensed")


def weight_of(name: str) -> int:
    stem = name.rsplit(".", 1)[0].split("-", 1)[1].replace("Italic", "") or "Regular"
    return W[stem]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arabic", required=True)
    ap.add_argument("--scale", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-pak", default="build/font_variants/fp2/shipped/zz_Taarib_Arabic_P.pak")
    ap.add_argument("--orig", default="build/fonts_dl/orig_fp2")
    a = ap.parse_args()
    out = ROOT / a.out
    if out.exists():
        raise SystemExit(f"{out} exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    orig = ROOT / a.orig / "Frostpunk2/Content/UI/Assets/Fonts"
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        stage = Path(tmp) / "stage"
        subprocess.run([str(REPAK), "unpack", "-q", "-o", str(stage), str(ROOT / a.base_pak)], check=True)
        n = 0
        for fam in FAMS:
            for src in sorted((orig / fam).glob("*.ufont")):
                merged = Path(tmp) / "m.ufont"
                M.merge(str(src), str(ROOT / a.arabic), str(merged), float(weight_of(src.name)))
                dst = stage / "Frostpunk2/Content/UI/Assets/Fonts" / fam / src.name
                S.scale_font(merged, dst, a.scale)
                n += 1
        subprocess.run([str(REPAK), "pack", "--version", "V11", "-p", SEED, "-q", str(stage), str(out)], check=True)
    def hashes(p):
        o = subprocess.run([str(REPAK), "hash-list", str(p)], capture_output=True, text=True, check=True).stdout
        return {ln.split()[1]: ln.split()[0] for ln in o.splitlines() if len(ln.split()) == 2}
    h1, h2 = hashes(ROOT / a.base_pak), hashes(out)
    changed = sorted(k for k in h1 if h1[k] != h2.get(k))
    bad = [k for k in changed if not re.search(r"/Fonts/Barlow(Condensed|SemiCondensed)?/", k)]
    if set(h1) != set(h2) or bad:
        raise SystemExit(f"unexpected difference: {bad[:3]}")
    print("OK", out, "faces:", n, "changed:", len(changed))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
