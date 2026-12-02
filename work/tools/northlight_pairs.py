"""Pair English and Arabic Remedy Northlight string tables (Control, Alan Wake) into a learning corpus.

Reads string_table.bin files already extracted with `northlighttools rmdp extract`
(read-only; never touches the game folder) and writes one JSON line per shared key:
{"id", "en", "ar", "visual"}. If the Arabic is stored in visual order (pre-shaped
presentation forms, reversed per line) it is converted back to logical order.

    python work/tools/northlight_pairs.py --en EN/string_table.bin --ar AR/string_table.bin --out pairs.jsonl
"""
import argparse, json, re, struct, sys, unicodedata

PF = re.compile(r"[ﭐ-﷿ﹰ-﻿]")


def parse(path):
    data = open(path, "rb").read()
    n, = struct.unpack("<I", data[:4])
    pos, out = 4, {}
    for _ in range(n):
        kl, = struct.unpack("<I", data[pos:pos + 4]); pos += 4
        k = data[pos:pos + kl].decode("ascii", "ignore"); pos += kl
        vl, = struct.unpack("<I", data[pos:pos + 4]); pos += 4
        out[k] = data[pos:pos + vl * 2].decode("utf-16le", "ignore"); pos += vl * 2
    return out


def to_logical(text):
    """Visual (shaped + reversed per line) to logical Arabic; keeps line order."""
    lines = []
    for ln in text.replace("\\n", "\n").split("\n"):
        ln = unicodedata.normalize("NFKC", ln)[::-1]
        # re-reverse runs of Latin letters/digits that were reversed with the line
        ln = re.sub(r"[A-Za-z0-9%{}@_.:\-+/]+", lambda m: m.group(0)[::-1], ln)
        ln = ln.translate(str.maketrans("()[]<>", ")(][><"))
        lines.append(ln)
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--en", required=True, nargs="+")
    ap.add_argument("--ar", required=True, nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    en, ar = {}, {}
    for p in a.en:
        en.update(parse(p))
    for p in a.ar:
        ar.update(parse(p))
    n = vis = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for k, e in en.items():
            t = ar.get(k)
            if not e.strip() or not t or not re.search(r"[؀-ۿﭐ-﻿]", t):
                continue
            visual = bool(PF.search(t))
            if visual:
                t, vis = to_logical(t), vis + 1
            # Control keys carry the speaker: OPCONV_FL_03_LANGSTON_2054, CINE_1_06_600_JESSE_955
            m = re.search(r"_([A-Z][A-Z]+(?:_[A-Z]+)?)_\d+$", k)
            spk = m.group(1) if m and not re.match(r"^(STEP|DESC|NAME|TITLE)$", m.group(1)) else ""
            f.write(json.dumps({"id": k, "en": e, "ar": t, "speaker": spk, "visual": visual},
                               ensure_ascii=False) + "\n")
            n += 1
    print(json.dumps({"en_keys": len(en), "ar_keys": len(ar), "pairs": n, "visual_converted": vis, "out": a.out}))


if __name__ == "__main__":
    sys.exit(main())
