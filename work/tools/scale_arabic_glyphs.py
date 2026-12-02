"""Enlarge (or shrink) only the Arabic glyphs of a TrueType font (.ttf/.ufont).

For the "second font" of a game: same face, Arabic drawn bigger. Latin glyphs,
digits and their kerning stay byte-identical in effect. Scaled:
  * glyf outlines of every glyph reachable from Arabic code points through GSUB
    (contextual forms, ligatures such as lam-alef, marks), excluding glyphs that a
    non-Arabic code point also uses;
  * their advance widths and left side bearings (hmtx);
  * GPOS lookups used by the Arabic script (mark/cursive anchors, kerning values);
  * font-wide ascent/descent/line gap are left unchanged (layouts keep their line positions).

    python work/tools/scale_arabic_glyphs.py --scale 1.12 in.ufont out.ufont
    python work/tools/scale_arabic_glyphs.py --scale 1.12 --dir in_dir out_dir   # every .ttf/.ufont/.otf
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def is_ar(cp: int) -> bool:
    return any(a <= cp <= b for a, b in RANGES)


def arabic_glyphs(font: TTFont) -> set[str]:
    from fontTools import subset
    cmap = font.getBestCmap()
    others = {g for c, g in cmap.items() if not is_ar(c) and c > 0x20}
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.notdef_glyph = False
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=[c for c in cmap if is_ar(c)])
    sub._closure_glyphs(font)   # GSUB closure: contextual forms, ligatures, marks (does not modify the font)
    return set(sub.glyphs_retained) - others - {".notdef"}


def arabic_lookups(table) -> set[int]:
    idx: set[int] = set()
    if not table.ScriptList or not table.FeatureList:
        return idx
    for sr in table.ScriptList.ScriptRecord:
        if sr.ScriptTag != "arab":
            continue
        systems = [sr.Script.DefaultLangSys] + [l.LangSys for l in sr.Script.LangSysRecord]
        for ls in systems:
            if ls is None:
                continue
            for fi in ls.FeatureIndex:
                idx.update(table.FeatureList.FeatureRecord[fi].Feature.LookupListIndex)
    return idx


def scale_value(v, s: float) -> None:
    if v is None:
        return
    for a in ("XPlacement", "YPlacement", "XAdvance", "YAdvance"):
        if hasattr(v, a) and getattr(v, a) is not None:
            setattr(v, a, round(getattr(v, a) * s))


def scale_anchor(a, s: float) -> None:
    if a is not None:
        a.XCoordinate = round(a.XCoordinate * s)
        a.YCoordinate = round(a.YCoordinate * s)


def scale_subtable(st, s: float) -> None:
    t = st.LookupType if hasattr(st, "LookupType") else None
    if hasattr(st, "ExtSubTable"):
        return scale_subtable(st.ExtSubTable, s)
    if t == 1:
        if st.Format == 1:
            scale_value(st.Value, s)
        else:
            for v in st.Value:
                scale_value(v, s)
    elif t == 2:
        if st.Format == 1:
            for ps in st.PairSet:
                for r in ps.PairValueRecord:
                    scale_value(r.Value1, s); scale_value(r.Value2, s)
        else:
            for c1 in st.Class1Record:
                for c2 in c1.Class2Record:
                    scale_value(c2.Value1, s); scale_value(c2.Value2, s)
    elif t == 3:
        for r in st.EntryExitRecord:
            scale_anchor(r.EntryAnchor, s); scale_anchor(r.ExitAnchor, s)
    elif t in (4, 5, 6):
        marks = st.Mark1Array if t == 6 else st.MarkArray
        for r in marks.MarkRecord:
            scale_anchor(r.MarkAnchor, s)
        if t == 4:
            for r in st.BaseArray.BaseRecord:
                for a in r.BaseAnchor:
                    scale_anchor(a, s)
        elif t == 6:
            for r in st.Mark2Array.Mark2Record:
                for a in r.Mark2Anchor:
                    scale_anchor(a, s)
        else:
            for lig in st.LigatureArray.LigatureAttach:
                for comp in lig.ComponentRecord:
                    for a in comp.LigatureAnchor:
                        scale_anchor(a, s)


def scale_font(src: Path, dst: Path, s: float) -> dict:
    font = TTFont(src)
    if "glyf" not in font:
        raise SystemExit(f"{src.name}: only TrueType outlines are supported")
    names = arabic_glyphs(font)
    glyf, hmtx = font["glyf"], font["hmtx"]
    ymax, ymin = font["hhea"].ascent, font["hhea"].descent
    for g in names:
        gl = glyf[g]
        if gl.isComposite():
            for c in gl.components:
                c.x, c.y = round(c.x * s), round(c.y * s)
        elif gl.numberOfContours > 0:
            coords = gl.coordinates
            gl.coordinates = GlyphCoordinates([(round(x * s), round(y * s)) for x, y in coords])
        adv, lsb = hmtx[g]
        hmtx[g] = (round(adv * s), round(lsb * s))
    for g in names:
        glyf[g].recalcBounds(glyf)
        if glyf[g].numberOfContours:
            ymax, ymin = max(ymax, glyf[g].yMax), min(ymin, glyf[g].yMin)
    lookups = 0
    if "GPOS" in font:
        table = font["GPOS"].table
        for i in arabic_lookups(table):
            for st in table.LookupList.Lookup[i].SubTable:
                scale_subtable(st, s)
            lookups += 1
    # Line metrics stay as they are: changing them would move every line of the game's layouts
    # (the merged font already lets some Arabic marks exceed them, and the game draws them fine).
    font.save(dst)
    return {"font": src.name, "arabic_glyphs": len(names), "gpos_lookups": lookups}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scale", type=float, required=True)
    ap.add_argument("--dir", action="store_true", help="treat src/dst as folders (keeps relative paths)")
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    a = ap.parse_args(argv)
    pairs = [(a.src, a.dst)]
    if a.dir:
        pairs = [(p, a.dst / p.relative_to(a.src)) for p in sorted(a.src.rglob("*"))
                 if p.suffix.lower() in (".ttf", ".ufont", ".otf")]
    for s, d in pairs:
        d.parent.mkdir(parents=True, exist_ok=True)
        print(scale_font(s, d, a.scale))
    return 0


if __name__ == "__main__":
    sys.exit(main())
