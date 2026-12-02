"""Slay the Spire Arabic layout helpers: pre-wrap lines and add missing colour codes.

Why pre-wrap: every Arabic line is stored visually reversed (see sts_text.py). The game wraps long lines
itself, left to right, so the first wrapped line holds the logical END of the sentence and the lines read in
reverse order. We therefore break lines ourselves (NL token, or a real "\\n" for menu panel texts), each line
shaped and reversed on its own, at a width that is safe for every font size choice (measured with the
largest variant, 125%). A line the game never needs to wrap stays in the right order.

Widths come from the game's own constants (read with jar_consts.py): card description 0.79 * 300 = 237 at
font size 24; tooltip body 280 at size 22; main menu panel text 280 at size 26 (calibrated on photos).

Colour codes: when the English leaf colours a keyword (#y.. or *..) but the Arabic leaf does not, the code is
added in front of the Arabic word for that keyword (term table built from keywords.json and powers.json).
"""
import re
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
from sts_text import ARABIC, logical, visual  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MEASURE_FONT = os.path.join(ROOT, "build/font_variants/sts/font4/font/Kreon-Regular.ttf")
_FONT = {}


def _font():
    if not _FONT:
        from fontTools.ttLib import TTFont
        t = TTFont(MEASURE_FONT)
        _FONT.update(cmap=t.getBestCmap(), hmtx=t["hmtx"], upm=t["head"].unitsPerEm)
    return _FONT


def text_width(logical_line: str, size: float) -> float:
    """Pixel width of one logical line once shaped, at the given font size (Kreon, Arabic glyphs x1.25)."""
    f = _font()
    s = re.sub(r"#[ybrgp]", "", logical_line)
    s = re.sub(r"!.!", "00", s)
    s = re.sub(r"\[[A-Za-z]\]", "█", s)
    s = s.replace("~", "").replace("@", "").replace("*", "")
    v = visual(s)
    w = 0
    for ch in v:
        g = f["cmap"].get(ord(ch))
        if g is None:
            w += f["upm"] * 0.6 if ch != "█" else f["upm"]
        else:
            w += f["hmtx"][g][0]
    return w / f["upm"] * size


def wrap_line(line: str, budget: float, size: float) -> list:
    words, out, cur = line.split(" "), [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and text_width(trial, size) > budget:
            out.append(" ".join(cur)); cur = [w]
        else:
            cur.append(w)
    if cur:
        out.append(" ".join(cur))
    return out


def prewrap(visual_value: str, budget: float, size: float, nl: str):
    """Return the new stored value, or None when nothing changes or the leaf cannot be handled safely."""
    if not ARABIC.search(visual_value):
        return None
    lg = logical(visual_value)
    if visual(lg) != visual_value:  # lossy round trip: leave the text alone
        return None
    if nl == "NL":
        segs = lg.split(" NL ")
    else:
        segs = lg.split("\n")
    lines = []
    for sg in segs:
        lines.extend(wrap_line(sg, budget, size) if sg.strip() else [sg])
    if len(lines) == len(segs):
        return None
    return visual(" NL ".join(lines)) if nl == "NL" else "\n".join(visual(x) for x in lines)


# ---- colour codes
_CODE_WORD = re.compile(r"(?<![\w#])(#[yrgp]|\*)([A-Za-z][\w'\-]*)")
PREFIX = r"(?:[وفبلك]?(?:ال)?)"


def build_terms(eng_kw: dict, ar_kw: dict, eng_pw: dict, ar_pw: dict) -> dict:
    """English word (lowercase) -> list of Arabic logical terms."""
    t = {}
    for k, v in eng_kw.items():
        if isinstance(v, dict) and isinstance(ar_kw.get(k), dict):
            en = [x.lower() for x in v.get("NAMES", [])]
            ar = [logical(x) for x in ar_kw[k].get("NAMES", [])]
            ar = [a.lstrip("ال") if a.startswith("ال") else a for a in ar]
            for e in en:
                t.setdefault(e, []).extend(ar)
    for k, v in eng_pw.items():
        if isinstance(v, dict) and isinstance(ar_pw.get(k), dict) and isinstance(v.get("NAME"), str):
            t.setdefault(v["NAME"].lower(), []).append(logical(ar_pw[k]["NAME"]))
    return t


def add_codes(eng_leaf: str, ar_visual: str, terms: dict):
    """Add missing #y/* codes; returns new visual value or None."""
    if not ARABIC.search(ar_visual):
        return None
    lg = logical(ar_visual)
    if visual(lg) != ar_visual:
        return None
    want = [(m.group(1), m.group(2).lower()) for m in _CODE_WORD.finditer(eng_leaf)]
    have = len(re.findall(r"(?<![\w#])(?:#[yrgp]|\*)(?=\S)", lg))
    if not want or have >= len(want):
        return None
    toks = lg.split(" ")
    changed = 0
    for code, w in want:
        if have + changed >= len(want):
            break
        cands = terms.get(w) or terms.get(w.rstrip("s")) or []
        done = False
        for term in cands:
            if not term or " " in term:
                continue
            for i, tk in enumerate(toks):
                if re.search(r"[#*]", tk[:3]):
                    continue
                bare = re.sub(r"^[~@\"«(\[]+|[.,;:!?؟،\"»)\]~@]+$", "", tk)
                if re.fullmatch(PREFIX + re.escape(term), bare):
                    lead = re.match(r"^[~@\"«(\[]+", tk)
                    lead = lead.group(0) if lead else ""
                    toks[i] = lead + code + tk[len(lead):]
                    changed += 1
                    done = True
                    break
            if done:
                break
    if not changed:
        return None
    new = visual(" ".join(toks))
    return new if new != ar_visual else None
