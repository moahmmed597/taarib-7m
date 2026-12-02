"""Deterministic automated check of Frostpunk 2 translation units (read-only).

This is a mechanical screen, NOT linguistic proofreading. It never edits units.

Checks:
  untranslated   target empty, equal to source, or no Arabic while the source has words
  latin_words    target keeps 2+ Latin words that are not tags/placeholders/keep_latin
  glossary       source uses a glossary term but target lacks its approved Arabic form
  tokens         {PLACEHOLDER} multiset, <markup> tags or gender(a,b) branches differ
  inconsistent   identical English source rendered as more than one Arabic target
  softening      target uses تباً/سحقاً, or source has explicit profanity the target lacks
  too_long       target notably longer than source (visible chars), risk for UI fit
  too_short      target under 45% of a 60+ char source: possible condensation (item 11)
  misaligned     run of 3+ units whose target fits a neighbour's source length better
  neighbour_dup  adjacent units, different sources, identical target (shift residue)
  kept_acronym   target has no Arabic but source is a short acronym/brand (informational)

Usage:
  python work/tools/fp2_autocheck.py [--units units/Frostpunk2.jsonl]
         [--glossary glossary.yaml] [--out work/qa/fp2_autocheck.json] [--examples 5]
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

import yaml

TOKEN_RE = re.compile(r"\{[^{}|]+\}")
TAG_RE = re.compile(r"<[^<>]*>")
GENDER_RE = re.compile(r"\|gender\(([^()]*)\)")
ARABIC_RE = re.compile(r"[؀-ۿ]")
LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
TASHKEEL_RE = re.compile(r"[ً-ْٰـ]")
SOFT_RE = re.compile(r"(?<![ء-ي])[وف]?(?:تب[اً]+|سحق[اً]+)(?![ء-ي])")
PROFANITY_RE = re.compile(
    r"\b(fuck\w*|shit\w*|bastard\w*|bitch\w*|damn\w*|goddamn\w*|asshole\w*|piss\w*|crap)\b",
    re.I)
# Arabic forms that signal an explicit (non-softened) rendering is present.
STRONG_AR_RE = re.compile(r"لعن|لعين|ملاعين|الحرام|عاهر|خراء|ينقلع|يلعن|ساقط|سافل|كلب|قرف|حثال|انقلع|جحيم|اللعنة|ملعون|حقير|وغد|أوغاد|قذر|ابن ال|عاهر|تافه|خرا|زفت|غبي|حمقى|أحمق")


def norm_ar(s: str) -> str:
    s = TASHKEEL_RE.sub("", s)
    s = re.sub("[أإآٱ]", "ا", s)
    return s.replace("ى", "ي").replace("ة", "ه")


def visible(s: str) -> str:
    s = GENDER_RE.sub(lambda m: m.group(1).split(",")[0], s)
    s = TAG_RE.sub("", s)
    return TOKEN_RE.sub("X", s)


def strip_codes(s: str) -> str:
    s = GENDER_RE.sub(" ", s)
    s = TAG_RE.sub(" ", s)
    s = re.sub(r"\|plural\(|(one|two|few|many|other|zero)=", " ", s)
    return TOKEN_RE.sub(" ", s)


def gender_branches(s: str) -> list[int]:
    return [len(m.group(1).split(",")) for m in GENDER_RE.finditer(s)]


def stems(arabic: str) -> list[str]:
    """Normalized match stems for an approved term: drop the article per word."""
    words = norm_ar(arabic).split()
    return [w[2:] if w.startswith("ال") and len(w) > 3 else w for w in words]


def load_glossary(path: Path) -> tuple[dict[str, str], list[str]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    terms = {}
    for section in ("game_specific", "names", "terms"):
        sec = data.get(section) or {}
        if isinstance(sec, dict):
            terms.update({str(k): str(v) for k, v in sec.items() if v})
    keep = [str(x) for x in (data.get("keep_latin") or [])]
    return terms, keep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--units", default="units/Frostpunk2.jsonl")
    ap.add_argument("--glossary", default="glossary.yaml")
    ap.add_argument("--out", default="work/qa/fp2_autocheck.json")
    ap.add_argument("--examples", type=int, default=5)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    rows = [json.loads(l) for l in Path(a.units).read_text(encoding="utf-8").splitlines() if l.strip()]
    terms, keep = load_glossary(Path(a.glossary))
    keep_re = re.compile("|".join(re.escape(k) for k in keep if k and not k.startswith("[")) or r"(?!x)x")
    found: dict[str, list[dict]] = collections.defaultdict(list)
    term_variants: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    def add(code, r, note=""):
        found[code].append({"id": r["id"], "batch": r.get("batch"), "note": note,
                            "source": r["source"][:160], "target": (r.get("target") or "")[:160]})

    by_source: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rows:
        src, tgt = r.get("source") or "", r.get("target") or ""
        src_words = LATIN_WORD_RE.findall(strip_codes(src))
        if not src_words:
            continue  # nothing translatable (numbers, pure tokens)
        by_source[src.strip()].append(r)
        if not tgt.strip():
            add("untranslated", r, "empty target"); continue
        if tgt.strip() == src.strip() or not ARABIC_RE.search(strip_codes(tgt)):
            if all(w.isupper() or w[:1].isupper() and len(w) <= 5 for w in src_words) and len(src_words) <= 3:
                add("kept_acronym", r, "brand/acronym kept (likely fine)")
            else:
                add("untranslated", r, "no Arabic in target")
            continue
        lat = LATIN_WORD_RE.findall(keep_re.sub(" ", strip_codes(tgt)))
        if len(lat) >= 2:
            add("latin_words", r, " ".join(lat[:6]))
        # tokens and markup
        if collections.Counter(TOKEN_RE.findall(src)) != collections.Counter(TOKEN_RE.findall(tgt)):
            add("tokens", r, "placeholder set differs")
        elif collections.Counter(t.lower() for t in TAG_RE.findall(src)) != collections.Counter(t.lower() for t in TAG_RE.findall(tgt)):
            add("tokens", r, "markup tags differ")
        elif sorted(gender_branches(src)) != sorted(gender_branches(tgt)):
            add("tokens", r, f"gender branches {gender_branches(src)} vs {gender_branches(tgt)}")
        # glossary
        plain_src, ntgt = strip_codes(src), norm_ar(tgt)
        for en, ar in terms.items():
            if re.search(r"\b" + re.escape(en) + r"s?\b", plain_src):
                if all(s in ntgt for s in stems(ar)):
                    term_variants[en]["(approved) " + ar] += 1
                else:
                    term_variants[en]["(other)"] += 1
                    add("glossary", r, f"{en} -> expected {ar}")
        # softening
        if SOFT_RE.search(tgt):
            add("softening", r, "target uses تباً/سحقاً")
        elif PROFANITY_RE.search(src) and not STRONG_AR_RE.search(tgt):
            add("softening", r, "source profanity: " + PROFANITY_RE.search(src).group(0))
        # length
        vs, vt = len(visible(src)), len(visible(tgt))
        if (vs <= 30 and vt > max(2 * vs, vs + 15)) or (vs > 30 and vt > 1.6 * vs):
            add("too_long", r, f"{vs} -> {vt} chars")
        elif vs >= 60 and vt < 0.45 * vs:
            add("too_short", r, f"{vs} -> {vt} chars (possible condensation, item 11)")

    groups = []
    for src, rs in by_source.items():
        targets = collections.Counter((r.get("target") or "").strip() for r in rs if (r.get("target") or "").strip())
        if len(targets) > 1:
            groups.append({"source": src[:160], "count": len(rs), "variants": dict(targets.most_common(4)),
                           "ids": [r["id"] for r in rs][:8]})
    groups.sort(key=lambda g: -g["count"])
    found["inconsistent"] = groups

    # misaligned: target fits the NEIGHBOUR's source length far better than its own,
    # in a run of 3+ consecutive units (targets shifted by one row).
    import math
    lens = [(len(visible(r.get("source") or "")), len(visible(r.get("target") or ""))) for r in rows]

    def fit(t, s):
        return abs(math.log((t + 5) / (s * 1.15 + 5)))
    flags = []
    for i, (vs, vt) in enumerate(lens):
        own = fit(vt, vs)
        nb = min([fit(vt, lens[j][0]) for j in (i - 1, i + 1) if 0 <= j < len(lens)] or [9])
        flags.append(own > 0.5 and nb < own - 0.4)
    i = 0
    while i < len(flags):
        if flags[i]:
            j = i
            while j + 1 < len(flags) and (flags[j + 1] or (j + 2 < len(flags) and flags[j + 2])):
                j += 1
            if j - i + 1 >= 3:
                found["misaligned"].append({"from": rows[i]["id"], "to": rows[j]["id"],
                                            "batch": rows[i].get("batch"), "units": j - i + 1})
            i = j + 1
        else:
            i += 1

    # neighbour_dup: adjacent units with different sources but the same target (shift residue)
    for i in range(1, len(rows)):
        p, r = rows[i - 1], rows[i]
        if (r.get("target") or "").strip() and r.get("target") == p.get("target")                 and (r.get("source") or "").strip().lower() != (p.get("source") or "").strip().lower()                 and LATIN_WORD_RE.search(strip_codes(r.get("source") or "")):
            add("neighbour_dup", r, "same target as " + p["id"] + " | prev source: " + (p.get("source") or "")[:60])

    summary = {k: len(v) for k, v in sorted(found.items())}
    report = {"units": len(rows), "summary": summary,
              "glossary_usage": {k: dict(v) for k, v in term_variants.items()},
              "findings": found}
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"UNITS={len(rows)} " + " ".join(f"{k}={v}" for k, v in summary.items()))
    print("GLOSSARY_USAGE=" + json.dumps(report["glossary_usage"], ensure_ascii=False))
    for code, items in sorted(found.items()):
        print(f"\n== {code} ({len(items)})")
        for it in items[:a.examples]:
            print("  ", json.dumps(it, ensure_ascii=False)[:400])
    print(f"\nREPORT={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
