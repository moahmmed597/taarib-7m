"""Pair Celeste dialog files (KEY=value with indented continuation lines) into JSONL.

Arabic community files are stored in visual order with presentation forms; --visual
reverses each line back to logical order and normalizes with NFKC.
Speaker tags like [MADELINE left normal] are kept and also exported as "speakers".

Usage:
  python work/tools/celeste_pairs.py --en English.txt --ar Arabic.txt [--visual] --out pairs.jsonl
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

LTR_RUN = re.compile(r"[A-Za-z0-9_#@~+\-\\/%.:]+|\{[^{}]*\}")
MIRROR = str.maketrans("(){}[]<>", ")(}{][><")


def parse(path):
    out, key = {}, None
    for line in Path(path).read_text("utf-8-sig").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_]+)=(.*)$", s)
        if m and not line.startswith("\t\t"):
            key = m.group(1)
            out[key] = [m.group(2)] if m.group(2) else []
        elif key:
            out[key].append(s)
    return {k: "\n".join(v) for k, v in out.items()}


def visual_to_logical(line):
    # reverse the whole line, swap mirrored brackets, then restore LTR runs
    r = line[::-1].translate(MIRROR)

    def fix_tag(m):
        inner = m.group(0)[1:-1]
        if re.search(r"[؀-ۿﭐ-﻿]", inner):
            return m.group(0)  # mixed text between tags: leave as is
        inner = inner[::-1]
        return m.group(0)[0] + inner + m.group(0)[-1]

    parts = re.split(r"(\{[^{}]*\}|\[[^\[\]]*\])", r)
    for i, p in enumerate(parts):
        if i % 2:
            parts[i] = fix_tag(re.match(r".*", p, re.S))
        else:  # Latin words / numbers in running text were reversed too
            parts[i] = re.sub(r"[A-Za-z0-9_#@~+\-%.:]{2,}", lambda m: m.group(0)[::-1], p)
    return unicodedata.normalize("NFKC", "".join(parts))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--en", required=True)
    ap.add_argument("--ar", required=True)
    ap.add_argument("--visual", action="store_true")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    en, ar = parse(a.en), parse(a.ar)
    n = 0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for k, e in en.items():
            t = ar.get(k)
            if t is not None and a.visual:
                t = "\n".join(visual_to_logical(x) for x in t.split("\n"))
            spk = sorted(set(re.findall(r"\[([A-Z_]+) (?:left|right)", e)))
            f.write(json.dumps({"id": k, "en": e, "ar": t, "speakers": spk}, ensure_ascii=False) + "\n")
            n += 1
    print(json.dumps({"written": n, "en_keys": len(en), "ar_keys": len(ar), "out": a.out}))


if __name__ == "__main__":
    sys.exit(main())
