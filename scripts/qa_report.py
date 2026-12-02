"""Translation QA report: compare the original text with its Arabic translation.

Read-only. Writes an HTML report (Arabic, filterable) and a CSV (opens in Excel).

    # two files paired by key (CSV/TSV, JSON, YAML, key=value, plain lines)
    python scripts/qa_report.py en.json ar.json
    # one table holding both columns
    python scripts/qa_report.py --table strings.csv --source-column en --target-column ar
    # this project's translation units (default: units/)
    python scripts/qa_report.py --units

Checks, each a category in the report:
  missing       error    a source key has no entry in the translated file
  tokens        error    {0} %s \\n <color=..> [tags] ... removed, added, or broken
  untranslated  warning  empty target, target equals source, or no Arabic letters
  newlines      warning  real line-break count differs from the source
  length        warning  visible text longer than --max-ratio x the source,
                         or longer than --max-chars (tags and placeholders excluded)
  inconsistent  warning  the same source text translated in different ways
  glossary      warning  a glossary.yaml term in the source without its approved
                         Arabic form in the target (--glossary none to skip)
  extra         info     a key only in the translated file

Exit code 1 when any error-level finding exists (missing or broken tokens), else 0.
Token detection is shared with loc_qa.py (`--profile` for rpgmaker, renpy, paradox).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import importlib.util
import io
import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


loc_qa = _load("loc_qa")

CATEGORIES = OrderedDict([
    ("missing", ("error", "مفقودة من الملف المترجم")),
    ("tokens", ("error", "رموز محذوفة أو مضافة أو مكسورة")),
    ("untranslated", ("warning", "غير مترجمة")),
    ("newlines", ("warning", "عدد الأسطر تغيّر")),
    ("length", ("warning", "أطول من المسموح")),
    ("inconsistent", ("warning", "نفس النص بترجمات مختلفة")),
    ("glossary", ("warning", "مصطلح المسرد غير مستخدم")),
    ("extra", ("info", "مفاتيح زائدة في الترجمة")),
])
SEVERITY_AR = {"error": "خطأ", "warning": "تنبيه", "info": "معلومة"}
WORD_RE = re.compile(r"[^\W\d_]{2,}")  # a lone letter (A, X / Y) is a button label, not text
CODE_LIKE_RE = re.compile(r"^[^a-z]*$")  # DLSS, FSR4, PS5, F12: no lowercase letters
WS_RE = re.compile(r"\s+")

# --------------------------------------------------------------------------- input


def _read(path: Path) -> str:
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if b"\x00" in data[:4096]:
        raise ValueError(f"{path}: binary file; extract its text first (adapters/, loc.py)")
    return data.decode("utf-8-sig")


def _flatten(node, prefix: str, out: dict) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            _flatten(value, f"{prefix}.{key}" if prefix else str(key), out)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _flatten(value, f"{prefix}[{index}]", out)
    elif isinstance(node, str):
        out[prefix] = node


def _pick(fields: list[str], wanted: str | None, preferred: tuple[str, ...], fallback: int) -> str:
    if wanted:
        if wanted not in fields:
            raise ValueError(f"column {wanted!r} not found; columns are {fields}")
        return wanted
    lowered = {f.lower().strip(): f for f in fields}
    for name in preferred:
        if name in lowered:
            return lowered[name]
    return fields[min(fallback, len(fields) - 1)]


KEY_COLUMNS = ("id", "key", "string_id", "name")


def read_table(path: Path, key_col: str | None, text_col: str | None, prefer: tuple[str, ...]) -> dict:
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.DictReader(io.StringIO(_read(path), newline=""), delimiter=delimiter)
    fields = reader.fieldnames or []
    if len(fields) < 2:
        raise ValueError(f"{path}: a table needs a key column and a text column")
    key = _pick(fields, key_col, KEY_COLUMNS, 0)
    text = _pick(fields, text_col, prefer, 1)
    out: dict[str, str] = OrderedDict()
    for line, row in enumerate(reader, 2):
        ident = (row.get(key) or "").strip() or f"line {line}"
        out[ident] = row.get(text) or ""
    return out


KV_RE = re.compile(r"^\s*([^#;=\s][^=]*?)\s*=\s?(.*)$")


def read_entries(path: Path, key_col: str | None, text_col: str | None, prefer: tuple[str, ...]) -> dict:
    """Key -> text for one file, in file order."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv"):
        return read_table(path, key_col, text_col, prefer)
    out: dict[str, str] = OrderedDict()
    if suffix == ".json":
        _flatten(json.loads(_read(path)), "", out)
    elif suffix in (".yaml", ".yml"):
        import yaml
        _flatten(yaml.safe_load(_read(path)), "", out)
    elif suffix in (".ini", ".properties", ".cfg", ".lang", ".strings"):
        section = ""
        for line in _read(path).splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped[1:-1] + "."
                continue
            match = KV_RE.match(line)
            if match:
                out[section + match.group(1)] = match.group(2)
    else:  # plain text: one string per line, paired by line number
        for number, line in enumerate(_read(path).splitlines(), 1):
            out[f"line {number}"] = line
    return out


def pairs_from_files(source: Path, target: Path, a) -> tuple[list[dict], list[str]]:
    src = read_entries(source, a.key_column, a.text_column,
                       ("source", "en", "english", "original", "text", "value"))
    tgt = read_entries(target, a.key_column, a.target_text_column or a.text_column,
                       ("target", "ar", "arabic", "translation", "text", "value"))
    rows = [{"key": k, "source": v, "target": tgt.get(k), "file": source.name} for k, v in src.items()]
    extra = [k for k in tgt if k not in src]
    return rows, extra


def pairs_from_table(path: Path, a) -> list[dict]:
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.DictReader(io.StringIO(_read(path), newline=""), delimiter=delimiter)
    fields = reader.fieldnames or []
    key = _pick(fields, a.key_column, KEY_COLUMNS, 0)
    src = _pick(fields, a.source_column, ("source", "en", "english", "original"), 1)
    tgt = _pick(fields, a.target_column, ("target", "ar", "arabic", "translation"), 2)
    return [{"key": (r.get(key) or "").strip() or f"line {n}", "source": r.get(src) or "",
             "target": r.get(tgt) or "", "file": path.name} for n, r in enumerate(reader, 2)]


def pairs_from_units(path: Path) -> list[dict]:
    files = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    rows = []
    for file in files:
        for line in _read(file).splitlines():
            if not line.strip():
                continue
            unit = json.loads(line)
            if unit.get("decision", "translate") != "translate" or not isinstance(unit.get("source"), str):
                continue
            rows.append({"key": unit.get("id", "?"), "source": unit["source"],
                         "target": unit.get("target") or "", "file": unit.get("file") or file.name,
                         "status": unit.get("status", ""), "max_length": unit.get("max_length")})
    return rows


# --------------------------------------------------------------------------- checks

EMPTY_CLOSE_RE = re.compile(r"</>")  # Unreal rich text closes any style with </>


def tokens(text: str, profile: str) -> Counter:
    """loc_qa.tokens plus the Unreal empty closing tag, which loc_qa does not count."""
    found = loc_qa.tokens(text, profile)
    found.update(EMPTY_CLOSE_RE.findall(text or ""))
    return found



def visible(text: str, profile: str) -> str:
    """Text as the player reads it: placeholders and tags removed, whitespace collapsed."""
    for _ in range(4):  # nested: <img id="{Icon}"> shows its tag only once {Icon} is gone
        found = tokens(text, profile)
        if not found:
            break
        for token in sorted(found, key=len, reverse=True):
            text = text.replace(token, " ")
    return WS_RE.sub(" ", text).strip()


def norm_source(text: str) -> str:
    return WS_RE.sub(" ", unicodedata.normalize("NFC", text)).strip().casefold()


def norm_target(text: str) -> str:
    return WS_RE.sub(" ", unicodedata.normalize("NFC", text)).strip()


def load_glossary(spec: str | None, ignore_case: bool = False):
    if spec == "none":
        return None
    path = Path(spec) if spec else ROOT / "glossary.yaml"
    if not path.exists():
        if spec:
            raise ValueError(f"glossary not found: {path}")
        return None
    import yaml
    loc_tools = _load("loc_tools")
    data = yaml.safe_load(_read(path)) or {}
    entries = loc_tools.glossary_entries(data)
    flags = re.IGNORECASE if ignore_case else 0
    keep = {t for t in data.get("keep_latin") or [] if isinstance(t, str)}
    return [(re.compile(rf"(?<![\w]){re.escape(term)}(?![\w])", flags), term, forms, kind)
            for term, forms, kind in entries], loc_tools.normalize_arabic, keep


def check(rows: list[dict], extra_keys: list[str], a) -> list[dict]:
    findings: list[dict] = []
    glossary = load_glossary(a.glossary, a.glossary_ignore_case)
    keep_latin = glossary[2] if glossary else set()
    ignore = re.compile(a.ignore_keys) if a.ignore_keys else None
    allow_same = re.compile(a.allow_same, re.IGNORECASE) if a.allow_same else None

    def add(category, row, detail):
        findings.append({"category": category, "severity": CATEGORIES[category][0], "key": row["key"],
                         "file": row.get("file", ""), "source": row["source"], "target": row.get("target") or "",
                         "detail": detail})

    by_source: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        if ignore and ignore.search(row["key"]):
            continue
        src, tgt = row["source"], row.get("target")
        translatable = bool(WORD_RE.search(visible(src, a.profile)))
        if tgt is None:
            add("missing", row, "المفتاح غير موجود في الملف المترجم")
            continue
        if not tgt.strip():
            if translatable:
                add("untranslated", row, "الترجمة فارغة")
            continue
        st, tt = tokens(src, a.profile), tokens(tgt, a.profile)
        if st != tt:
            parts = []
            if st - tt:
                parts.append("محذوف: " + "  ".join(f"{k}" + (f" ×{n}" if n > 1 else "") for k, n in (st - tt).items()))
            if tt - st:
                parts.append("زائد: " + "  ".join(f"{k}" + (f" ×{n}" if n > 1 else "") for k, n in (tt - st).items()))
            add("tokens", row, " | ".join(parts))
        if translatable:
            vis_tgt = visible(tgt, a.profile)
            same = norm_target(src) == norm_target(tgt)
            if same and (norm_target(tgt) in keep_latin or CODE_LIKE_RE.match(vis_tgt)
                         or (allow_same and allow_same.search(norm_target(src)))):
                pass  # kept on purpose: glossary keep_latin, an acronym/key code, or --allow-same
            elif same:
                add("untranslated", row, "الترجمة مطابقة للأصل")
            elif not loc_qa.ARABIC_RE.search(vis_tgt):
                add("untranslated", row, "لا توجد حروف عربية في الترجمة")
        if src.count("\n") != tgt.count("\n"):
            add("newlines", row, f"عدد فواصل الأسطر {src.count(chr(10))} ← {tgt.count(chr(10))}")
        vs, vt = visible(src, a.profile), visible(tgt, a.profile)
        limit = row.get("max_length") or a.max_chars
        if limit and len(vt) > int(limit):
            add("length", row, f"{len(vt)} حرفاً، والحد {limit}")
        elif len(vs) >= a.min_length and len(vt) > len(vs) * a.max_ratio:
            add("length", row, f"{len(vt)} مقابل {len(vs)} حرفاً (×{len(vt) / len(vs):.2f}، الحد ×{a.max_ratio:g})")
        if translatable:
            by_source.setdefault(norm_source(src), {}).setdefault(norm_target(tgt), []).append(row["key"])
        if glossary and translatable:
            patterns, fold, _ = glossary
            masked, folded = src, fold(tgt)
            missing = []
            for pattern, term, forms, kind in patterns:
                match = pattern.search(masked)
                if not match:
                    continue
                masked = masked[:match.start()] + " " * len(match.group(0)) + masked[match.end():]
                ok = term in tgt if kind == "keep_latin" else any(fold(f) in folded for f in forms)
                if not ok:
                    missing.append(f"{term} ← {' / '.join(forms)}")
            if missing:
                add("glossary", row, "؛ ".join(missing))

    index = {row["key"]: row for row in rows}
    for variants in by_source.values():
        if len(variants) < 2:
            continue
        ranked = sorted(variants.items(), key=lambda kv: -len(kv[1]))
        summary = " | ".join(f"«{t}» ×{len(keys)}" for t, keys in ranked)
        for _, keys in ranked[1:]:  # the most common rendering is the reference
            for key in keys:
                add("inconsistent", index[key], f"الترجمات الموجودة: {summary}")
    for key in extra_keys:
        if not (ignore and ignore.search(key)):
            findings.append({"category": "extra", "severity": "info", "key": key, "file": "", "source": "",
                             "target": "", "detail": "المفتاح موجود في الترجمة فقط"})
    order = list(CATEGORIES)
    findings.sort(key=lambda f: order.index(f["category"]))
    return findings


# --------------------------------------------------------------------------- output


def write_csv(path: Path, findings: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["severity", "category", "category_ar", "key", "file", "source", "target", "detail"])
        for f in findings:
            writer.writerow([f["severity"], f["category"], CATEGORIES[f["category"]][1], f["key"], f["file"],
                             f["source"], f["target"], f["detail"]])


def _cell(text: str) -> str:
    return html.escape(text).replace("\n", '<span class="nl">↵</span><br>')


def write_html(path: Path, findings: list[dict], total: int, title: str, a) -> None:
    counts = Counter(f["category"] for f in findings)
    flagged = len({f["key"] for f in findings if f["category"] != "extra"})
    cards = "".join(
        f'<button class="card {sev}" data-cat="{cat}"><b>{counts.get(cat, 0)}</b><span>{label}</span></button>'
        for cat, (sev, label) in CATEGORIES.items())
    body = "".join(
        f'<tr data-cat="{f["category"]}"><td><span class="tag {f["severity"]}">{CATEGORIES[f["category"]][1]}</span></td>'
        f'<td class="key" dir="ltr">{html.escape(f["key"])}</td><td dir="ltr" class="src">{_cell(f["source"])}</td>'
        f'<td dir="rtl" class="tgt">{_cell(f["target"])}</td><td dir="auto">{html.escape(f["detail"])}</td></tr>'
        for f in findings)
    settings = (f"النسبة القصوى للطول ×{a.max_ratio:g} · أقل طول للفحص {a.min_length} حرفاً"
                + (f" · الحد المطلق {a.max_chars} حرفاً" if a.max_chars else "")
                + f" · ملف الرموز: {a.profile}")
    page = f"""<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>تقرير فحص الترجمة</title>
<style>
:root{{--bg:#f7f7f5;--fg:#1d1d1b;--mut:#6b6b66;--card:#fff;--line:#e3e2dc;--err:#c0392b;--warn:#b7791f;--info:#2b6cb0;--hi:#fff3c4}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1a1a19;--fg:#ecebe6;--mut:#a3a29c;--card:#252524;--line:#3a3a37;--err:#ff6b5e;--warn:#f0b452;--info:#6aa9ff;--hi:#4a4120}}}}
*{{box-sizing:border-box}}body{{margin:0;padding:24px 16px;background:var(--bg);color:var(--fg);font:15px/1.6 "Segoe UI",Tahoma,sans-serif}}
h1{{margin:0 0 4px;font-size:22px}}.meta{{color:var(--mut);font-size:13px;margin-bottom:16px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin-bottom:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px;text-align:right;cursor:pointer;color:var(--fg);font:inherit;border-inline-start:4px solid var(--mut)}}
.card b{{display:block;font-size:22px}}.card span{{font-size:13px;color:var(--mut)}}.card.on{{outline:2px solid var(--fg)}}
.card.error{{border-inline-start-color:var(--err)}}.card.warning{{border-inline-start-color:var(--warn)}}.card.info{{border-inline-start-color:var(--info)}}
.bar{{display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap}}input{{flex:1;min-width:200px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);font:inherit}}
.wrap{{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}}
table{{border-collapse:collapse;width:100%;min-width:760px}}th,td{{padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top;text-align:start}}
th{{position:sticky;top:0;background:var(--card);font-size:13px;color:var(--mut)}}td.key{{font:12px Consolas,monospace;color:var(--mut);word-break:break-all;max-width:180px}}
td.src{{text-align:left}}.tag{{font-size:12px;padding:2px 8px;border-radius:999px;white-space:nowrap;color:#fff}}
.tag.error{{background:var(--err)}}.tag.warning{{background:var(--warn)}}.tag.info{{background:var(--info)}}.nl{{color:var(--mut)}}
.empty{{padding:24px;text-align:center;color:var(--mut)}}
</style></head><body>
<h1>تقرير فحص الترجمة</h1>
<div class="meta">{html.escape(title)} · {total} نصاً مفحوصاً · {flagged} نصاً عليه ملاحظة · {dt.datetime.now():%Y-%m-%d %H:%M}<br>{html.escape(settings)}</div>
<div class="cards">{cards}</div>
<div class="bar"><input id="q" placeholder="ابحث في المفتاح أو الأصل أو الترجمة..."></div>
<div class="wrap"><table><thead><tr><th>الفئة</th><th>المفتاح</th><th>الأصل</th><th>الترجمة</th><th>التفاصيل</th></tr></thead>
<tbody>{body}</tbody></table>{'' if findings else '<div class="empty">لا ملاحظات. كل النصوص اجتازت الفحص.</div>'}</div>
<script>
let cat=null;const q=document.getElementById('q'),rows=[...document.querySelectorAll('tbody tr')];
function apply(){{const s=q.value.trim().toLowerCase();rows.forEach(r=>{{r.hidden=(cat&&r.dataset.cat!==cat)||(s&&!r.textContent.toLowerCase().includes(s))}})}}
document.querySelectorAll('.card').forEach(c=>c.onclick=()=>{{cat=cat===c.dataset.cat?null:c.dataset.cat;document.querySelectorAll('.card').forEach(x=>x.classList.toggle('on',x.dataset.cat===cat));apply()}});
q.oninput=apply;
</script></body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")


# --------------------------------------------------------------------------- main


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", type=Path, help="original file (two-file mode)")
    p.add_argument("target", nargs="?", type=Path, help="translated file (two-file mode)")
    p.add_argument("--table", type=Path, help="one CSV/TSV with key, source, and target columns")
    p.add_argument("--units", nargs="?", const=ROOT / "units", type=Path, help="translation units (default units/)")
    p.add_argument("--key-column", help="key column for tables (default: id/key/name, else first)")
    p.add_argument("--text-column", help="text column in two-file mode (default: auto)")
    p.add_argument("--target-text-column", help="text column of the translated file, if different")
    p.add_argument("--source-column", help="--table: source column (default source/en)")
    p.add_argument("--target-column", help="--table: target column (default target/ar)")
    p.add_argument("--profile", choices=["generic", *loc_qa.PROFILE_RES], default="generic",
                   help="extra engine tokens: rpgmaker, renpy, paradox")
    p.add_argument("--max-ratio", type=float, default=1.6, help="flag targets longer than this x the source (default 1.6)")
    p.add_argument("--min-length", type=int, default=8, help="ratio check skips sources shorter than this (default 8)")
    p.add_argument("--max-chars", type=int, help="flag any target longer than this many visible characters")
    p.add_argument("--glossary", help="glossary.yaml to check terms against (default project glossary; 'none' to skip)")
    p.add_argument("--glossary-ignore-case", action="store_true",
                   help="match glossary terms in any case (default: as written, so 'On' skips 'go on')")
    p.add_argument("--ignore-keys", help="regex of keys to skip")
    p.add_argument("--allow-same", help="regex of source texts that may stay untranslated (key names, brands)")
    p.add_argument("--out", type=Path, default=ROOT / "reports" / "qa" / "qa_report.html", help="HTML report path")
    p.add_argument("--csv", type=Path, help="CSV path (default: next to the HTML)")
    p.add_argument("--no-html", action="store_true")
    a = p.parse_args(argv)

    try:
        if a.units:
            rows, extra, title = pairs_from_units(a.units), [], f"وحدات الترجمة: {a.units}"
        elif a.table:
            rows, extra, title = pairs_from_table(a.table, a), [], str(a.table)
        elif a.source and a.target:
            rows, extra = pairs_from_files(a.source, a.target, a)
            title = f"{a.source} ← {a.target}"
        else:
            p.error("give SOURCE TARGET, --table FILE, or --units")
        findings = check(rows, extra, a)
    except (OSError, ValueError, json.JSONDecodeError, csv.Error, UnicodeDecodeError) as exc:
        print(f"ERROR {exc}")
        return 2

    csv_path = a.csv or a.out.with_suffix(".csv")
    write_csv(csv_path, findings)
    if not a.no_html:
        write_html(a.out, findings, len(rows), title, a)
    counts = Counter(f["category"] for f in findings)
    print(f"ROWS={len(rows)} " + " ".join(f"{c}={counts.get(c, 0)}" for c in CATEGORIES))
    if not a.no_html:
        print(f"HTML={a.out}")
    print(f"CSV={csv_path}")
    return 1 if any(f["severity"] == "error" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
