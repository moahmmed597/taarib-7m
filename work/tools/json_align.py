"""Align two JSON documents (English and Arabic of the same data) by key path into JSONL pairs.

Generic learning-corpus tool for public localized data (Riot Data Dragon,
valorant-api, Minecraft lang files, game string tables...). Every string leaf
is addressed by its path; list items can be keyed by an id field so that
reordered arrays still align.

Usage:
  python work/tools/json_align.py --en en.json --ar ar.json [--id-keys uuid,id,key] --source <label> --out pairs.jsonl [--append]
"""
import argparse
import json
import sys
from pathlib import Path


def flatten(node, path, out, id_keys):
    if isinstance(node, dict):
        for k, v in node.items():
            flatten(v, f"{path}/{k}", out, id_keys)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            tag = str(i)
            if isinstance(v, dict):
                for k in id_keys:
                    if k in v and isinstance(v[k], (str, int)):
                        tag = f"{k}={v[k]}"
                        break
            flatten(v, f"{path}[{tag}]", out, id_keys)
    elif isinstance(node, str):
        out[path] = node


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--en", required=True)
    ap.add_argument("--ar", required=True)
    ap.add_argument("--id-keys", default="uuid,id,key,name_id")
    ap.add_argument("--source", required=True, help="label stored in each record")
    ap.add_argument("--out", required=True)
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--min-len", type=int, default=2)
    a = ap.parse_args()
    ids = a.id_keys.split(",")
    en, ar = {}, {}
    flatten(json.load(open(a.en, encoding="utf-8-sig")), "", en, ids)
    flatten(json.load(open(a.ar, encoding="utf-8-sig")), "", ar, ids)
    n = 0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "a" if a.append else "w", encoding="utf-8") as f:
        for p, e in en.items():
            t = ar.get(p)
            if t is None or len(e.strip()) < a.min_len or e == t:
                continue
            f.write(json.dumps({"source": a.source, "file": p.split("/")[1] if "/" in p else "", "id": p,
                                "en": e, "ar": t}, ensure_ascii=False) + "\n")
            n += 1
    print(json.dumps({"source": a.source, "pairs": n, "en_leaves": len(en), "ar_leaves": len(ar)}))


if __name__ == "__main__":
    sys.exit(main())
