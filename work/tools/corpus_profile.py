"""Profile an English->Arabic game-text corpus (JSONL with "en" and "ar") and learn reusable signals.

Measures translator style (UI vs dialogue length ratio, punctuation, digits,
diacritics, calques), terminology consistency for frequent short strings,
placeholder/tag preservation, and swear-word renderings. Read-only.

Usage:
  python work/tools/corpus_profile.py --pairs <pairs.jsonl> --name <label> [--file-filter regex] --out <profile.json>
"""
import argparse
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

AR = re.compile(r"[ء-ي]")
HARAKAT = re.compile(r"[ً-ْ]")
FARSI = str.maketrans({"ی": "ي", "ھ": "ه", "ک": "ك", "ہ": "ه"})
TOKEN = re.compile(r"\{[^{}]*\}|%\d*\$?[sdif]|<[^<>]+>|\[[^\[\]]+\]|\$\w+\$|@\w+")
CALQUES = {"قام ب": r"\bقام(?:ت|وا)? ب", "تم + مصدر": r"\bتمّ? [ا-ي]", "سوف": r"\bسوف\b",
           "بواسطة": r"\bبواسطة\b", "يقوم ب": r"\b[يت]قوم(?:ون)? ب"}
SWEARS = ["fuck", "fucking", "shit", "bitch", "bastard", "damn", "whoreson", "son of a", "piss", "arse", "ass",
          "hell", "bloody", "cunt", "dick", "prick"]


def norm(t):
    t = unicodedata.normalize("NFKC", t or "").translate(FARSI)
    return t.replace("ـ", "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--file-filter", default=None, help="regex on the 'file' field to keep")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = []
    for line in open(a.pairs, encoding="utf-8"):
        r = json.loads(line)
        if a.file_filter and not re.search(a.file_filter, r.get("file", "")):
            continue
        en, ar = (r.get("en") or "").strip(), norm(r.get("ar")).strip()
        if not en or not ar or en == "%null%":
            continue
        rows.append((r, en, ar))
    P = {"name": a.name, "pairs": len(rows)}
    untr = [x for x in rows if not AR.search(x[2])]
    P["untranslated_pct"] = round(100 * len(untr) / max(1, len(rows)), 2)
    letters = sum(len(AR.findall(x[2])) for x in rows)
    P["harakat_pct_of_letters"] = round(100 * sum(len(HARAKAT.findall(x[2])) for x in rows) / max(1, letters), 2)
    allar = "".join(x[2] for x in rows)
    P["digits"] = {"western": len(re.findall(r"[0-9]", allar)), "arabic_indic": len(re.findall(r"[٠-٩]", allar)),
                   "persian": len(re.findall(r"[۰-۹]", allar))}
    P["punct"] = {k: allar.count(v) for k, v in {"ar_comma": "،", "latin_comma": ",", "ar_qmark": "؟", "latin_qmark": "?",
                                              "ellipsis_char": "…", "three_dots": "...", "guillemets": "«",
                                              "dquote": '"', "parens": "(", "excl": "!"}.items()}
    P["calques_per_10k_lines"] = {k: round(1e4 * sum(bool(re.search(p, x[2])) for x in rows) / max(1, len(rows)), 1)
                                  for k, p in CALQUES.items()}
    # length ratio by size class
    cls = collections.defaultdict(list)
    for r, en, ar in rows:
        w = len(en.split())
        c = "ui_1-3w" if w <= 3 else ("mid_4-12w" if w <= 12 else "long_13w+")
        cls[c].append(len(ar) / max(1, len(en)))
    P["len_ratio_ar_over_en"] = {k: {"n": len(v), "median": round(sorted(v)[len(v) // 2], 2),
                                     "p90": round(sorted(v)[int(len(v) * .9)], 2)} for k, v in cls.items()}
    # tag preservation
    tagged = [(en, ar) for r, en, ar in rows if TOKEN.search(en)]
    kept = sum(collections.Counter(TOKEN.findall(en)) == collections.Counter(TOKEN.findall(ar)) for en, ar in tagged)
    P["tags"] = {"lines_with_tags": len(tagged), "identical_tag_multiset_pct": round(100 * kept / max(1, len(tagged)), 1)}
    # consistency of frequent short strings
    groups = collections.defaultdict(collections.Counter)
    for r, en, ar in rows:
        if len(en.split()) <= 3 and len(en) <= 30:
            groups[en.lower().strip(" .!:")][ar.strip(" .!:")] += 1
    freq = sorted(groups.items(), key=lambda kv: -sum(kv[1].values()))
    P["short_terms_top"] = [{"en": k, "n": sum(c.values()), "variants": c.most_common(4)} for k, c in freq[:120]]
    multi = [x for x in freq if sum(x[1].values()) >= 3]
    P["short_terms_consistency_pct"] = round(100 * sum(c.most_common(1)[0][1] for _, c in multi) /
                                             max(1, sum(sum(c.values()) for _, c in multi)), 1)
    # swears: whole short lines first (cleanest signal), then examples
    sw = {}
    for s in SWEARS:
        hits = [(en, ar) for r, en, ar in rows if re.search(r"\b" + s + r"\b", en, re.I)]
        if hits:
            shortl = collections.Counter(ar for en, ar in hits if len(en.split()) <= 4)
            sw[s] = {"n": len(hits), "short_line_renderings": shortl.most_common(6),
                     "examples": [[en[:140], ar[:140]] for en, ar in hits[:6]]}
    P["swears"] = sw
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8")
    brief = {k: P[k] for k in ("name", "pairs", "untranslated_pct", "harakat_pct_of_letters", "digits",
                               "short_terms_consistency_pct", "tags", "calques_per_10k_lines", "len_ratio_ar_over_en")}
    print(json.dumps(brief, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
