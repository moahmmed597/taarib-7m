"""Add the Arabic glyphs of an OFL Arabic font to a game's Latin font face.

The game's Latin glyphs, digits, and punctuation stay untouched; only the Arabic
blocks (letters, presentation forms incl. lam-alef, marks, Arabic punctuation)
plus the shaping tables (GSUB/GPOS) come from the Arabic font. Vertical metrics
are widened to the union of both fonts so Arabic marks are not clipped.

Usage:
    python work/tools/merge_arabic_font.py --latin Barlow-Regular.ufont \
        --arabic IBMPlexSansArabic-Regular.ttf --out merged.ufont [--weight 400]

--arabic may be a variable font; --weight then picks the instance.
"""
from __future__ import annotations

import argparse
import io
import sys
import tempfile
from pathlib import Path

from fontTools import subset
from fontTools.merge import Merger, Options as MergeOptions
from fontTools.ttLib import TTFont

ARABIC_RANGES = [
    (0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF), (0xFE70, 0xFEFF), (0x200C, 0x200F), (0x25CC, 0x25CC),
]


def _arabic_subset(path: str, weight: float | None, upm: int) -> TTFont:
    font = TTFont(path)
    if "fvar" in font:
        from fontTools.varLib import instancer
        font = instancer.instantiateVariableFont(font, {"wght": weight or 400})
    cmap = font.getBestCmap()
    unicodes = [c for c in cmap if any(a <= c <= b for a, b in ARABIC_RANGES)]
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = False
    opts.glyph_names = True
    opts.hinting = False
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=unicodes)
    sub.subset(font)
    if font["head"].unitsPerEm != upm:
        from fontTools.ttLib.scaleUpem import scale_upem
        scale_upem(font, upm)
    return font


def _save_tmp(font: TTFont, d: str, name: str) -> str:
    p = str(Path(d) / name)
    font.save(p)
    return p


def merge(latin: str, arabic: str, out: str, weight: float | None) -> dict:
    base = TTFont(latin)
    upm = base["head"].unitsPerEm
    ar = _arabic_subset(arabic, weight, upm)
    # drop hinting of the Latin face so both parts render the same way
    for t in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX"):
        if t in base:
            del base[t]
    with tempfile.TemporaryDirectory() as d:
        a = _save_tmp(base, d, "latin.ttf")
        b = _save_tmp(ar, d, "arabic.ttf")
        mopts = MergeOptions(drop_tables=["vmtx", "vhea", "MATH", "STAT", "DSIG", "meta"])
        merged = Merger(options=mopts).merge([a, b])
    ar_os2, ar_hhea = ar["OS/2"], ar["hhea"]
    os2, hhea = merged["OS/2"], merged["hhea"]
    hhea.ascent = max(hhea.ascent, ar_hhea.ascent)
    hhea.descent = min(hhea.descent, ar_hhea.descent)
    os2.usWinAscent = max(os2.usWinAscent, ar_os2.usWinAscent)
    os2.usWinDescent = max(os2.usWinDescent, ar_os2.usWinDescent)
    os2.sTypoAscender = max(os2.sTypoAscender, ar_os2.sTypoAscender)
    os2.sTypoDescender = min(os2.sTypoDescender, ar_os2.sTypoDescender)
    buf = io.BytesIO()
    merged.save(buf)
    Path(out).write_bytes(buf.getvalue())
    check = TTFont(out)
    cmap = check.getBestCmap()
    return {
        "out": out,
        "glyphs": len(check.getGlyphOrder()),
        "arabic_chars": sum(1 for c in cmap if 0x0600 <= c <= 0x06FF),
        "presentation_b": sum(1 for c in cmap if 0xFE70 <= c <= 0xFEFC),
        "latin_kept": all(c in cmap for c in range(0x41, 0x5B)),
        "gsub_scripts": sorted({s.ScriptTag for s in check["GSUB"].table.ScriptList.ScriptRecord}) if "GSUB" in check else [],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--latin", required=True)
    ap.add_argument("--arabic", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--weight", type=float)
    a = ap.parse_args()
    print(merge(a.latin, a.arabic, a.out, a.weight))
    return 0


if __name__ == "__main__":
    sys.exit(main())
