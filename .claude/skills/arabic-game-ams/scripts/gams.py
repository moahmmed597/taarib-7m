"""AMS for games: prepare token-cheap batches, check Arabic translations, apply fixes.

The model writes the translation; this script only serves it (standard library only).

Commands:
  doctor
  prepare <input> --work <dir> [--src-field en|source] [--id-field id] [--ctx-field file]
          [--glossary data.json|glossary.yaml] [--batch-size 60] [--register epic|plain|casual]
  check   --work <dir>            merge batch_NNN.ar.txt, write review.txt and report.json
  apply   --work <dir> --out <file.jsonl> [--fixes fixes.txt]

Input: JSONL (Taarib units: id/source/target/context; corpus pairs: id/en/ar/file) or a
JSON object {key: text}. Output of apply: JSONL {id, target}.
"""
import argparse
import shutil
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TOKEN = re.compile(r"\{\{[^{}]*\}\}|\{[^{}]*\}|%\d*\$?[sdif]|%[a-zA-Z_:]+%|<[^<>]+>|\[[A-Z_][^\[\]]*\]|"
                   r"@[A-Za-z_]+@|\$[A-Za-z_]+\$|\\[nrt]|&nbsp;|\[\d+(?:\.\d+)?-\d+(?:\.\d+)?\]")
AR = re.compile(r"[ء-ي]")
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
HARAKAT = re.compile(r"[ً-ْ]")
CALQUES = {"قام بـ": r"\bقام(?:ت|وا)? ب", "يقوم بـ": r"\b[يت]قوم(?:ون)? ب", "سوف": r"\bسوف\b",
           "بواسطة": r"\bبواسطة\b", "تم + مصدر": r"\bتمّ? (?:ال)?[اإ][ا-ي]+"}
YOU = re.compile(r"\byou(?:r|rs|rself|'re|'ll|'ve|'d)?\b", re.I)
UI_RATIO, DIALOGUE_RATIO = 1.4, 1.2
SPEAKER_TAG = re.compile(r"^\[([A-Z][A-Z_]+) (?:left|right)\b")
TOK_REF = re.compile(r"⟪(\d+)(?::[^⟫]*)?⟫")
NON_TEXT = re.compile(r"^(?:true|false|null|-?\d+(?:\.\d+)?|[\w\-]+(?:[/\\][\w\-.]+)+|[\w\-.]+\.(?:png|jpg|dds|wav|ogg|ttf|otf|fnt)"
                      r"|[\w \-]+,\s*\d+|[a-z]+(?:,[A-Za-z]+)?)$")


def _clean_key(k):
    return re.sub(r"\s*\(.*?\)", "", k).strip()


def load_glossary(path):
    """Skill's shared terms as the base; a project glossary overrides them.

    glossary.yaml: only its `common_game_terms:` section is read ("A / B: عربي" splits).
    JSON: {"terms": {...}, "ambiguous": {...}}.
    """
    base = json.loads((HERE / "data" / "common_ui_terms.json").read_text("utf-8"))
    terms = {_clean_key(k): v for k, v in base.get("terms", {}).items()}
    terms.update({_clean_key(k): v for k, v in base.get("profanity", {}).items() if not k.startswith("_")})
    amb = dict(base.get("ambiguous", {}))
    if not path:
        return terms, amb
    p = Path(path)
    if p.suffix in (".yaml", ".yml"):
        inside = False
        for line in p.read_text("utf-8").splitlines():
            if re.match(r"^common_game_terms:\s*$", line):
                inside = True
                continue
            if inside and re.match(r"^\S", line):
                break
            m = re.match(r"^\s+([A-Za-z][^:#]{0,60}):\s*(\S.*?)\s*$", line) if inside else None
            if m and AR.search(m.group(2)):
                for k in m.group(1).split("/"):
                    terms[_clean_key(k)] = m.group(2).strip("'\"")
        return terms, amb
    d = json.loads(p.read_text("utf-8"))
    terms.update({_clean_key(k): v for k, v in d.get("terms", {}).items()})
    amb.update(d.get("ambiguous", {}))
    return terms, amb


def load_all_terms(work, glossary):
    """Priority (low -> high): skill common terms < style_ref < learned fixes < project glossary."""
    base, amb = load_glossary(None)
    terms = dict(base)
    for name in ("style_ref.json", "learned_terms.json"):
        p = Path(work) / name
        if p.exists():
            terms.update(json.loads(p.read_text("utf-8")).get("terms", {}))
    if glossary:
        proj, amb2 = load_glossary(glossary)
        terms.update({k: v for k, v in proj.items() if base.get(k) != v or k not in terms})
        amb.update(amb2)
    return terms, amb


def term_hits(text, index, maxn=5):
    """n-gram lookup instead of one regex per term (style_ref can hold thousands)."""
    words = re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
    hits = {}
    for n in range(1, maxn + 1):
        for i in range(len(words) - n + 1):
            k = " ".join(words[i:i + n]).lower()
            if k in index:
                hits[index[k][0]] = index[k][1]
    return hits


def read_input(path, id_f, src_f, ctx_f):
    p = Path(path)
    rows = []
    if p.suffix == ".json":
        d = json.loads(p.read_text("utf-8-sig"))
        rows = [{"id": k, "src": v, "ctx": ""} for k, v in d.items() if isinstance(v, str)]
    else:
        for line in p.open(encoding="utf-8-sig"):
            r = json.loads(line)
            src = r.get(src_f) or r.get("source") or r.get("en")
            if not isinstance(src, str) or not src.strip():
                continue
            ctx = r.get(ctx_f) or r.get("file") or ""
            if isinstance(ctx, dict):
                ctx = " ".join(str(v) for v in ctx.values())
            rows.append({"id": str(r.get(id_f)), "src": src, "ctx": str(ctx),
                         "speakers": r.get("speakers") or [], "helpers": {k: r[k] for k in ("pl", "ru") if r.get(k)}})
    return rows


def kind_of(src, ctx):
    words = len(src.split())
    if re.search(r"dialog|talk|subtitle|conversation|scene|CH\d", ctx, re.I) or re.search(r"^\[[A-Z_]+ ", src):
        return "dialogue"
    return "ui" if words <= 4 else ("desc" if words > 12 else "line")


def mask(text):
    toks = []

    def sub(m):
        toks.append(m.group(0))
        spk = SPEAKER_TAG.match(m.group(0))
        # speaker tags stay readable so the translator knows who talks: ⟪3:THEO⟫
        return f"⟪{len(toks)}:{spk.group(1)}⟫" if spk else f"⟪{len(toks)}⟫"
    return TOKEN.sub(sub, text), toks


def unmask(text, toks):
    return TOK_REF.sub(lambda m: toks[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(toks) else m.group(0), text)


def cmd_doctor(a):
    ok = {"python": sys.version.split()[0], "common_terms": (HERE / "data" / "common_ui_terms.json").exists(),
          "learned_style": (HERE / "references" / "learned_style.md").exists()}
    print(json.dumps({"ok": all(ok.values()), **ok, "missing": [k for k, v in ok.items() if v is False]}))


def cmd_prepare(a):
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    rows = read_input(a.input, a.id_field, a.src_field, a.ctx_field)
    terms, amb = load_all_terms(work, a.glossary)
    index = {k.lower(): (k, v) for k, v in terms.items()}
    style_p = work / "style_ref.json"
    style_lines = json.loads(style_p.read_text("utf-8")).get("style", []) if style_p.exists() else []
    # dedupe identical sources: translate once, copy to all ids
    groups = collections.OrderedDict()
    skipped = 0
    for r in rows:
        if NON_TEXT.match(r["src"].strip()):  # paths, booleans, numbers, "Font,64": never translated
            skipped += 1
            continue
        groups.setdefault(r["src"], []).append(r)
    items, speakers = [], collections.Counter()
    for src, rs in groups.items():
        r0 = rs[0]
        lead = src[:len(src) - len(src.lstrip())]
        trail = src[len(src.rstrip()):]
        masked, toks = mask(src.strip())
        k = kind_of(src, r0["ctx"])
        ratio = UI_RATIO if k == "ui" else DIALOGUE_RATIO
        items.append({"n": len(items) + 1, "ids": [r["id"] for r in rs], "src": src.strip(), "lead": lead,
                      "trail": trail, "masked": masked, "tokens": toks,
                      "kind": k, "max": max(8, int(len(TOK_REF.sub("", masked)) * ratio) + 2),
                      "ctx": r0["ctx"], "speakers": r0["speakers"], "helpers": r0["helpers"]})
        speakers.update(r0["speakers"])
    dossier_p = work / "characters_dossier.json"
    dossier = json.loads(dossier_p.read_text("utf-8")) if dossier_p.exists() else {}
    for s, c in speakers.most_common():
        dossier.setdefault(s, {"ar": "", "gender": "", "lines": c})
    # the player character: who an unmarked "you" addresses (Jesse in Control = F). Empty = unknown, stay neutral.
    dossier.setdefault("_player", {"ar": "", "gender": "", "note": "player character; M/F, or leave empty if the player chooses"})
    dossier_p.write_text(json.dumps(dossier, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "items.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    meta = {"input": str(a.input), "register": a.register, "glossary": a.glossary, "units": len(rows), "items": len(items)}
    (work / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    nb = 0
    prev_tail = []
    for b in range(0, len(items), a.batch_size):
        chunk = items[b:b + a.batch_size]
        nb += 1
        hits, amb_hits = {}, set()
        for it in chunk:
            hits.update(term_hits(TOK_REF.sub(" ", it["masked"]), index))
            if len(it["src"].split()) <= 3:
                for w in amb:
                    if re.search(r"\b" + w + r"\b", it["src"], re.I):
                        amb_hits.add(w)
        lines = []
        pl = dossier.get("_player", {})
        if pl.get("gender"):
            lines.append(f"~~~ PLAYER {pl.get('ar') or '?'}({pl['gender']}): an unmarked 'you'/command in others' lines addresses the player")
        if nb == 1:
            lines.append(f"~~~ REGISTER: {a.register} (see references/learned_style.md §2)")
            for s in style_lines:
                lines.append(f"~~~ TRANSLATOR STYLE {s}")
        if hits:
            lines.append("~~~ TERMS " + " ; ".join(f"{k} = {v}" for k, v in sorted(hits.items())))
        for w in sorted(amb_hits):
            lines.append(f"~~~ AMBIGUOUS {w}: " + " ; ".join(f"{s} = {v}" for s, v in amb[w].items()) + " (decide from ctx)")
        if prev_tail:
            lines.append("~~~ CONTEXT " + " | ".join(prev_tail))
        for it in chunk:
            head = f"[{it['n']}|max:{it['max']}|{it['kind']}"
            if it["ctx"]:
                head += f"|ctx:{it['ctx'][:40]}"
            if it["speakers"]:
                lines.append("=== SPEAKERS " + " ; ".join(
                    f"{s}={dossier.get(s, {}).get('ar') or '?'}({dossier.get(s, {}).get('gender') or '?'})"
                    for s in it["speakers"]))
            lines.append(head + "] " + it["masked"].replace("\n", " ⏎ "))
            for lg, t in it["helpers"].items():
                lines.append(f"~{lg.upper()}: {t[:200]}")
        (work / f"batch_{nb:03d}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        prev_tail = [chunk[-1]["src"][:80]]
    print(json.dumps({"units": len(rows), "skipped_non_text": skipped, "unique_items": len(items), "batches": nb, "speakers": len(speakers),
                      "dossier_to_fill": sum(1 for v in dossier.values() if not v.get("ar")), "work": str(work)}))


def read_answers(work):
    ans = {}
    for f in sorted(Path(work).glob("batch_*.ar.txt")):
        for line in f.read_text("utf-8").splitlines():
            m = re.match(r"^\[(\d+)\]\s?(.*)$", line)
            if m:
                ans[int(m.group(1))] = m.group(2).replace(" ⏎ ", "\n").replace("⏎", "\n")
    fx = Path(work) / "fixes.txt"
    if fx.exists():
        for line in fx.read_text("utf-8").splitlines():
            m = re.match(r"^(\d+)\s*\|\s*(.*)$", line)
            if m:
                ans[int(m.group(1))] = m.group(2).replace(" ⏎ ", "\n")
    return ans


def check_item(it, tr, terms):
    flags = []
    src = it["src"]
    if tr is None:
        return ["missing"]
    if not tr.strip():
        return ["empty"]
    toks = it["tokens"]
    want = collections.Counter(toks)
    got = collections.Counter(toks[int(k) - 1] if 0 < int(k) <= len(toks) else f"?{k}"
                              for k in TOK_REF.findall(tr))
    if want != got:
        miss, extra = want - got, got - want
        flags.append("tokens" + (f" missing {list(miss.elements())[:4]}" if miss else "")
                     + (f" extra {list(extra.elements())[:4]}" if extra else ""))
    plain = TOK_REF.sub("", tr)
    if len(plain) > it["max"]:
        flags.append(f"long {len(plain)}>{it['max']}")
    if not AR.search(plain) and AR.search(src) is None and LATIN_WORD.search(src):
        flags.append("untranslated")
    if re.search(r"[٠-٩۰-۹]", plain):
        flags.append("arabic-indic digits")
    left = [w for w in LATIN_WORD.findall(plain) if w.lower() not in src.lower()]
    if LATIN_WORD.findall(plain) and AR.search(plain):
        flags.append("latin left: " + " ".join(LATIN_WORD.findall(plain)[:3]))
    for name, pat in CALQUES.items():
        if re.search(pat, plain):
            flags.append(f"calque {name}")
    letters = len(AR.findall(plain))
    # tanween fath (شكرًا) and shadda are normal spelling, not optional vowel marks
    if letters >= 20 and len(re.findall(r"[ٌٍَُِْ]", plain)) / letters > 0.05:
        flags.append("too many harakat")
    if len(src.split()) <= 4:
        for en, ar in term_hits(TOK_REF.sub(" ", it["masked"]), terms).items():
            bare = HARAKAT.sub("", plain)
            if not any(HARAKAT.sub("", alt).strip() in bare for alt in ar.split("/") if alt.strip()):
                flags.append(f"term {en}={ar}")
    if it["kind"] in ("dialogue", "line") and YOU.search(src) and not it["speakers"] and not it["helpers"]:
        flags.append("you: addressee gender unknown")
    del left
    return flags


def cmd_check(a):
    work = Path(a.work)
    items = json.loads((work / "items.json").read_text("utf-8"))
    meta = json.loads((work / "meta.json").read_text("utf-8"))
    terms, _ = load_all_terms(work, meta.get("glossary"))
    lt = work / "learned_terms.json"
    avoid = json.loads(lt.read_text("utf-8")).get("avoid", {}) if lt.exists() else {}
    ans = read_answers(work)
    dp = work / "characters_dossier.json"
    player_known = bool(dp.exists() and json.loads(dp.read_text("utf-8")).get("_player", {}).get("gender"))
    report, review = collections.Counter(), []
    by_src = collections.defaultdict(set)
    index = {k.lower(): (k, v) for k, v in terms.items()}
    for it in items:
        tr = ans.get(it["n"])
        fl = check_item(it, tr, index)
        if player_known:
            fl = [f for f in fl if not f.startswith("you:")]
        for bad, good in avoid.items():
            if tr and bad in tr:
                fl.append(f"learned-fix {bad} -> {good}")
        for f in fl:
            report[f.split(" ")[0] if not f.startswith("term") else "term"] += 1
        if fl:
            review.append(f"{it['n']} | {it['src'][:120]!s} | {(tr or '')[:120]} | " + " ; ".join(fl))
        if tr:
            by_src[it["src"].strip().lower()].add(tr.strip())
    incons = {s: sorted(v) for s, v in by_src.items() if len(v) > 1}
    (work / "review.txt").write_text("\n".join(review) + "\n", encoding="utf-8")
    out = {"items": len(items), "answered": len(ans), "flags": dict(report), "review_lines": len(review),
           "inconsistent_sources": len(incons), "review": str(work / "review.txt")}
    (work / "report.json").write_text(json.dumps({**out, "inconsistent": incons}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


def cmd_apply(a):
    work = Path(a.work)
    items = json.loads((work / "items.json").read_text("utf-8"))
    ans = read_answers(work)
    n = miss = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for it in items:
            tr = ans.get(it["n"])
            if tr is None:
                miss += 1
                continue
            t = it.get("lead", "") + unmask(tr.strip(), it["tokens"]) + it.get("trail", "")
            for i in it["ids"]:
                f.write(json.dumps({"id": i, "target": t}, ensure_ascii=False) + "\n")
                n += 1
    print(json.dumps({"written": n, "missing_items": miss, "out": a.out}))


def _norm_ar(t):
    import unicodedata
    t = unicodedata.normalize("NFKC", t or "").translate(str.maketrans({"ی": "ي", "ھ": "ه", "ک": "ك"}))
    return t.replace("ـ", "").strip()


def _read_pairs(paths, src_f, tgt_f, filt):
    for path in paths:
        for line in open(path, encoding="utf-8-sig"):
            r = json.loads(line)
            if filt and not all(re.search(rx, str(r.get(f, ""))) for f, rx in filt):
                continue
            en, ar = r.get(src_f) or r.get("source"), r.get(tgt_f) or r.get("target")
            if isinstance(en, str) and isinstance(ar, str) and en.strip():
                ar = _norm_ar(ar)  # normalize first: games often store presentation forms
                if AR.search(ar):
                    yield r, en.strip(), ar


_CLITIC = re.compile(r"^(?:[وفبك]|لل)(?=ال)|^لل")


def _ar_words(text):
    out = []
    for w in re.findall(r"[ء-يٱ-ۓ]+", HARAKAT.sub("", text)):  # incl. ڤ گ پ چ
        w = _CLITIC.sub(lambda m: "ال" if m.group(0) == "لل" else "", w)
        out.append(w)
    return out


def _mine_phrases(lines, known, min_lines=4, cap=2500):
    """World terms that only occur inside sentences (Object of Power, Altered Item):
    pick the Arabic 1-4 word n-gram that co-occurs most consistently (Dice) with each English term."""
    title = re.compile(r"\b[A-Z][a-z'\-]+(?:\s+(?:of|the|de|du|von)?\s*[A-Z][a-z'\-]+){0,3}")
    en_lines = collections.defaultdict(list)
    for i, (en, _) in enumerate(lines):
        for m in title.finditer(en):
            t = m.group(0).strip()
            start = m.start() == 0 or re.search(r"[.!?:\]]\s*$", en[:m.start()])
            if (" " in t or not start) and t not in known and len(t) > 2:
                en_lines[t].append(i)
    cands = sorted(((t, ix) for t, ix in en_lines.items() if len(set(ix)) >= min_lines),
                   key=lambda x: -len(set(x[1])))[:cap]
    if not cands:
        return {}
    grams = []
    ar_count = collections.Counter()
    for _, ar in lines:
        ws = _ar_words(ar)
        g = {" ".join(ws[i:i + k]) for k in range(1, 5) for i in range(len(ws) - k + 1)}
        grams.append(g)
        ar_count.update(g)
    found = {}
    for t, ix in cands:
        ix = sorted(set(ix))
        co = collections.Counter()
        for i in ix:
            co.update(grams[i])
        best, score = None, 0.0
        for g, c in co.items():
            if c < max(3, 0.6 * len(ix)) or len(g) < 3:
                continue
            d = 2 * c / (len(ix) + ar_count[g])
            if d > score + 0.02 or (abs(d - score) <= 0.02 and best and len(g) > len(best)):
                best, score = g, d
        if best and score >= 0.5:
            found[t] = best
    return found


def cmd_style_ref(a):
    """Learn a human translator's names/terms and style from aligned en/ar pairs."""
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    if a.pack:
        src = HERE / "data" / "franchises" / f"{a.pack}.json"
        if not src.exists():
            have = sorted(p.stem for p in (HERE / "data" / "franchises").glob("*.json"))
            print(json.dumps({"error": f"no pack {a.pack}", "packs": have}))
            return 1
        shutil.copyfile(src, work / "style_ref.json")
        print(json.dumps({"pack": a.pack, "terms": len(json.loads(src.read_text("utf-8"))["terms"]),
                          "out": str(work / "style_ref.json")}))
        return
    if not a.pairs:
        print(json.dumps({"error": "give pairs files or --pack"}))
        return 1
    filt = [f.split("=", 1) for f in a.filter]
    short = collections.defaultdict(collections.Counter)
    n = letters = harakat = sawfa = qama = qmark_ar = qmark_lat = tanween_after = tanween_before = 0
    ratios = collections.defaultdict(list)
    examples = []
    sent_lines = []
    for r, en, ar in _read_pairs(a.pairs, a.src_field, a.tgt_field, filt):
        n += 1
        if len(en.split()) >= 5:
            sent_lines.append((TOKEN.sub(" ", en), TOKEN.sub(" ", ar)))
        plain = TOKEN.sub("", ar)
        letters += len(AR.findall(plain))
        harakat += len(HARAKAT.findall(plain))
        sawfa += bool(re.search(r"\bسوف\b", plain))
        qama += bool(re.search(CALQUES["قام بـ"], plain))
        qmark_ar += plain.count("؟")
        qmark_lat += plain.count("?")
        tanween_after += len(re.findall(r"ًا\b", plain))
        tanween_before += len(re.findall(r"اً\b", plain))
        w = len(en.split())
        ratios["ui" if w <= 4 else "text"].append(len(plain) / max(1, len(TOKEN.sub("", en))))
        if w <= 4 and len(en) <= 40 and not TOKEN.search(en):
            short[en][plain.strip(" .!:")] += 1
        if 6 <= w <= 18 and YOU.search(en) and len(examples) < a.examples and n % 7 == 0:
            examples.append([en, plain])
    terms = {}
    for en, c in short.items():
        top, k = c.most_common(1)[0]
        total = sum(c.values())
        proper = re.match(r"^[A-Z][\w'\-]*(?:,? (?:the |of |de )?[A-Z][\w'\-]*)*$", en)  # names: one sighting is enough
        if (total >= a.min_count or proper) and k / total >= 0.75 and top:
            terms[en] = top
    mined = _mine_phrases(sent_lines, terms)
    for k, v in mined.items():
        terms.setdefault(k, v)
    med = {k: round(sorted(v)[len(v) // 2], 2) for k, v in ratios.items() if v}
    style = [f"harakat {100 * harakat / max(1, letters):.1f}% of letters (keep similar)",
             f"'سوف' in {1e4 * sawfa / max(1, n):.0f} and 'قام بـ' in {1e4 * qama / max(1, n):.0f} lines per 10k (avoid if low)",
             "question mark: " + ("؟" if qmark_ar >= qmark_lat else "?"),
             "tanween on alif: " + ("حسنًا (on the letter before alif)" if tanween_after >= tanween_before else "حسناً (on alif)"),
             f"length ar/en median: {med}"]
    for en, ar in examples:
        style.append(f"example: {en[:110]} => {ar[:110]}")
    out = {"source": [str(p) for p in a.pairs], "filter": a.filter, "pairs": n, "terms": terms, "style": style}
    (work / "style_ref.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"pairs": n, "terms": len(terms), "mined_in_sentences": len(mined), "style_lines": len(style), "out": str(work / "style_ref.json")},
                     ensure_ascii=False))


def cmd_learn_fixes(a):
    """Compare our translation with the user's corrected one; suggest terms/phrases; save only approved ones."""
    import difflib
    work = Path(a.work)
    src = {}
    if (work / "items.json").exists():
        for it in json.loads((work / "items.json").read_text("utf-8")):
            for i in it["ids"]:
                src[i] = it["src"]

    def load(p):
        d = {}
        for line in open(p, encoding="utf-8-sig"):
            r = json.loads(line)
            d[str(r.get("id"))] = _norm_ar(r.get("target") or r.get("ar") or "")
            if r.get("en") or r.get("source"):
                src.setdefault(str(r.get("id")), r.get("en") or r.get("source"))
        return d
    mine, fixed = load(a.mine), load(a.corrected)
    sug_terms, sug_phr = {}, collections.Counter()
    changed = 0
    for i, new in fixed.items():
        old = mine.get(i)
        if not old or old == new:
            continue
        changed += 1
        en = (src.get(i) or "").strip()
        if en and len(en.split()) <= 4:
            sug_terms[en] = new
        ow, nw = old.split(), new.split()
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ow, nw).get_opcodes():
            if op == "replace" and i2 - i1 <= 3 and j2 - j1 <= 3:
                bad, good = " ".join(ow[i1:i2]), " ".join(nw[j1:j2])
                bare = lambda t: re.sub(r"[ً-ْ.,،!؟?…:\"'\s]", "", t)
                if re.search(r"[{}<>\[\]⟪]", bad + good) or bare(bad) == bare(good) or len(bare(bad)) < 3:
                    continue  # tags, tanween/punctuation-only edits, tiny words: not lessons
                sug_phr[(bad, good)] += 1
    sugg = [{"n": k + 1, "type": "term", "en": en, "ar": ar} for k, (en, ar) in enumerate(sorted(sug_terms.items()))]
    for (bad, good), c in sug_phr.most_common():
        sugg.append({"n": len(sugg) + 1, "type": "phrase", "avoid": bad, "use": good, "count": c})
    sp = work / "learn_fixes.suggestions.json"
    if not a.accept:
        sp.write_text(json.dumps(sugg, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"changed_lines": changed, "suggestions": len(sugg), "review": str(sp),
                          "next": "show them to the user; advise rejecting general/one-off ones; then --accept 1,4,7"},
                         ensure_ascii=False))
        return
    sugg = json.loads(sp.read_text("utf-8"))
    ok = set(range(1, len(sugg) + 1)) if a.accept == "all" else {int(x) for x in a.accept.split(",") if x.strip()}
    lt = work / "learned_terms.json"
    learned = json.loads(lt.read_text("utf-8")) if lt.exists() else {"terms": {}, "avoid": {}}
    for s in sugg:
        if s["n"] in ok:
            if s["type"] == "term":
                learned["terms"][s["en"]] = s["ar"]
            else:
                learned["avoid"][s["avoid"]] = s["use"]
    lt.write_text(json.dumps(learned, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"saved_terms": len(learned["terms"]), "saved_avoid": len(learned["avoid"]), "out": str(lt)},
                     ensure_ascii=False))


def cmd_carry_from(a):
    """Season/series mode: bring the previous work's dossier, learned terms and style into this one."""
    prev, work = Path(a.prev), Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    done = {}
    for name in ("characters_dossier.json", "learned_terms.json", "style_ref.json"):
        p, q = prev / name, work / name
        if not p.exists():
            continue
        old = json.loads(p.read_text("utf-8"))
        cur = json.loads(q.read_text("utf-8")) if q.exists() else {}
        if name == "characters_dossier.json":
            for k, v in old.items():
                if not cur.get(k, {}).get("ar"):
                    cur[k] = v
        else:
            for sect in ("terms", "avoid"):
                if sect in old:
                    cur.setdefault(sect, {}).update({k: v for k, v in old[sect].items() if k not in cur.get(sect, {})})
            for k in ("style", "source", "pairs"):
                cur.setdefault(k, old.get(k))
        q.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
        done[name] = len(cur)
    print(json.dumps({"carried": done, "work": str(work)}, ensure_ascii=False))


def cmd_recheck(a):
    """Precise mode: re-translate doubtful lines blind in a fresh context, then compare the two answers."""
    work = Path(a.work)
    items = {it["n"]: it for it in json.loads((work / "items.json").read_text("utf-8"))}
    first = read_answers(work)
    if a.compare:
        second = {}
        for line in (work / "recheck_batch.ar.txt").read_text("utf-8").splitlines():
            m = re.match(r"^\[(\d+)\]\s?(.*)$", line)
            if m:
                second[int(m.group(1))] = m.group(2).replace(" ⏎ ", "\n")
        out, same = [], 0
        for n, b in sorted(second.items()):
            fa = first.get(n, "")
            if _norm_ar(fa) == _norm_ar(b):
                same += 1
                continue
            out.append(f"[{n}] {items[n]['src'][:160]}\nA: {fa}\nB: {b}\n")
        (work / "recheck_review.txt").write_text(
            "# A = first pass, B = blind second pass. Pick the better (or merge) and write it to fixes.txt.\n\n"
            + "\n".join(out), encoding="utf-8")
        print(json.dumps({"rechecked": len(second), "same": same, "differ": len(out),
                          "review": str(work / "recheck_review.txt")}))
        return
    pick = set()
    rv = work / "review.txt"
    if rv.exists():
        pick |= {int(l.split(" |")[0]) for l in rv.read_text("utf-8").splitlines() if re.match(r"^\d+ \|", l)}
    dv = work / "doubts.txt"
    if dv.exists():
        pick |= {int(x) for x in re.findall(r"\d+", dv.read_text("utf-8"))}
    pick = sorted(n for n in pick if n in items)
    dossier_p = work / "characters_dossier.json"
    dossier = json.loads(dossier_p.read_text("utf-8")) if dossier_p.exists() else {}
    lines = ["~~~ RECHECK: translate each line fresh. The first translation is hidden on purpose."]
    for n in pick:
        it = items[n]
        ctx = [items[k]["src"][:90] for k in (n - 1, n + 1) if k in items]
        if ctx:
            lines.append("~~~ CONTEXT " + " | ".join(ctx))
        if it["speakers"]:
            lines.append("=== SPEAKERS " + " ; ".join(
                f"{s}={dossier.get(s, {}).get('ar') or '?'}({dossier.get(s, {}).get('gender') or '?'})"
                for s in it["speakers"]))
        head = f"[{n}|max:{it['max']}|{it['kind']}" + (f"|ctx:{it['ctx'][:40]}" if it["ctx"] else "")
        lines.append(head + "] " + it["masked"].replace("\n", " ⏎ "))
        for lg, t in it["helpers"].items():
            lines.append(f"~{lg.upper()}: {t[:200]}")
    (work / "recheck_batch.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"recheck_lines": len(pick), "batch": str(work / "recheck_batch.txt")}))


def _chrf(hyp, ref, n=4, beta=2.0):
    """Character n-gram F-score (0-100), spaces removed; similarity only, not quality."""
    h, r = re.sub(r"\s+", "", _norm_ar(hyp)), re.sub(r"\s+", "", _norm_ar(ref))
    precs, recs = [], []
    for k in range(1, n + 1):
        hc = collections.Counter(h[i:i + k] for i in range(len(h) - k + 1))
        rc = collections.Counter(r[i:i + k] for i in range(len(r) - k + 1))
        if not hc or not rc:
            continue
        m = sum((hc & rc).values())
        precs.append(m / sum(hc.values()))
        recs.append(m / sum(rc.values()))
    if not precs:
        return 0.0
    p, rr = sum(precs) / len(precs), sum(recs) / len(recs)
    return 0.0 if p + rr == 0 else 100 * (1 + beta ** 2) * p * rr / (beta ** 2 * p + rr)


def cmd_exam(a):
    """Blind exam: compare our applied output with an official/human reference, line by line."""
    work = Path(a.work)
    ref = {}
    for line in open(a.reference, encoding="utf-8-sig"):
        r = json.loads(line)
        if isinstance(r.get(a.tgt_field), str):
            ref[str(r.get(a.id_field))] = (r.get(a.src_field) or "", _norm_ar(r[a.tgt_field]))
    rows = []
    for line in open(a.mine, encoding="utf-8"):
        r = json.loads(line)
        if r["id"] in ref:
            src, rt = ref[r["id"]]
            rows.append((_chrf(r["target"], rt), r["id"], src, r["target"], rt))
    if not rows:
        print(json.dumps({"error": "no ids in common"}))
        return 1
    rows.sort()
    with open(work / "exam.txt", "w", encoding="utf-8") as f:
        f.write("# lowest similarity first. Judge each: ours better / reference better / both fine.\n"
                "# Similarity is not quality: a low score may be a better translation.\n\n")
        for sc, i, src, mine, rt in rows[: a.show]:
            f.write(f"[{i}] {sc:.0f}\nEN : {src}\nOUR: {mine}\nREF: {rt}\n\n")
    avg = sum(x[0] for x in rows) / len(rows)
    print(json.dumps({"lines": len(rows), "chrf_avg": round(avg, 1),
                      "below_30": sum(x[0] < 30 for x in rows), "review": str(work / "exam.txt")}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("doctor")
    p = sp.add_parser("prepare")
    p.add_argument("input")
    p.add_argument("--work", required=True)
    p.add_argument("--id-field", default="id")
    p.add_argument("--src-field", default="source")
    p.add_argument("--ctx-field", default="context")
    p.add_argument("--glossary")
    p.add_argument("--batch-size", type=int, default=60)
    p.add_argument("--register", default="plain", choices=["epic", "plain", "casual"])
    c = sp.add_parser("check")
    c.add_argument("--work", required=True)
    ap_ = sp.add_parser("apply")
    ap_.add_argument("--work", required=True)
    ap_.add_argument("--out", required=True)
    s = sp.add_parser("style-ref", help="learn names/terms/style from human en/ar pairs")
    s.add_argument("pairs", nargs="*")
    s.add_argument("--pack", help="use a saved franchise pack from data/franchises/ (celeste, control, eldenring, fortnite, lol, minecraft, valorant, witcher3)")
    s.add_argument("--work", required=True)
    s.add_argument("--src-field", default="en")
    s.add_argument("--tgt-field", default="ar")
    s.add_argument("--filter", action="append", default=[], help="field=regex, e.g. bnd=_dlc02")
    s.add_argument("--min-count", type=int, default=2)
    s.add_argument("--examples", type=int, default=6)
    lf = sp.add_parser("learn-fixes", help="suggest terms/phrases from the user's corrections")
    lf.add_argument("mine")
    lf.add_argument("corrected")
    lf.add_argument("--work", required=True)
    lf.add_argument("--accept", help="'all' or comma list of suggestion numbers approved by the user")
    cf = sp.add_parser("carry-from", help="carry dossier/terms/style from a previous work dir")
    cf.add_argument("prev")
    cf.add_argument("--work", required=True)
    ex = sp.add_parser("exam", help="blind exam: compare applied output with an official reference")
    ex.add_argument("mine", help="apply output {id, target}")
    ex.add_argument("reference", help="pairs jsonl holding the official Arabic")
    ex.add_argument("--work", required=True)
    ex.add_argument("--id-field", default="id")
    ex.add_argument("--src-field", default="en")
    ex.add_argument("--tgt-field", default="ar")
    ex.add_argument("--show", type=int, default=40)
    rc = sp.add_parser("recheck", help="precise mode: blind second pass on doubtful lines")
    rc.add_argument("--work", required=True)
    rc.add_argument("--compare", action="store_true", help="compare recheck_batch.ar.txt with the first pass")
    a = ap.parse_args()
    {"recheck": cmd_recheck, "exam": cmd_exam, "doctor": cmd_doctor, "prepare": cmd_prepare, "check": cmd_check, "apply": cmd_apply,
     "style-ref": cmd_style_ref, "learn-fixes": cmd_learn_fixes, "carry-from": cmd_carry_from}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
