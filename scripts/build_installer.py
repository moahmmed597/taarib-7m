"""Build the 7M one-click Arabic localization package for a finished game.

The package (one ZIP) holds exactly three things:
  1. تعريب_<game>_7M.exe   the tool: a borderless Arabic window with the game's own art,
                           logo and icon; the player picks a font and presses install.
  2. التثبيت_اليدوي\        the same localization files laid out like the game folder, with
                           a guide naming where each file goes (for players who copy by hand).
                           The tool reads its files from here (one copy serves both ways).
  3. اقرأني_أولاً.txt       unzip first, the Windows SmartScreen prompt, install, remove, updates.

The tool is compiled from installer/app/Installer7M.cs with the csc.exe that ships with
Windows (.NET Framework 4.8). It keeps originals OUTSIDE the game folder
(%ProgramData%\\Taarib7M\\<slug>\\<dir-hash>\\, SHA-256 before/after), verifies every file,
refuses to put an old localization over a game file changed by an update (when
`originals` hashes are given), registers in Windows Settings > Apps, never touches saves.

    python scripts/build_installer.py installer/games/<game>.json --selftest
    python scripts/build_installer.py installer/games/<game>.json --selftest --package

Game JSON (required: game_name, slug, version, marker, output_dir, and steam_folder,
epic_folder or fallback_dir):
  game_name, title, slug, version, marker (file in the game root), steam_folder, steam_appid,
  epic_folder, fallback_dir, output_dir, mirror_dir (second copy of the ZIP if its parent
  exists), output_name, notes [..], links [{label,url}], credit, publisher, accent "#RRGGBB"
  background / logo   default: Steam librarycache/<appid>/library_hero.jpg and logo.png
  icon                .ico, .exe or image; default the icon inside fallback_dir/marker
  ui_font             OFL .ttf for the window (default Segoe UI, part of Windows)
  sample_font         the game's Arabic font (.ttf/.ufont): each font choice shows `sample_text` in it
  sample_text         the sentence shown in every font choice (default: a short Arabic sentence)
  variants[].scale    that choice's Arabic size relative to the first (1.15 bigger, 0.90 smaller)
  originals           {"rel/path": sha256 | [sha256..]} or "backup-manifest.json": game files the
                      localization was built against (enables the update guard)
  payload             files every font uses
  variants            0, or 2 to 5 font choices (sizes of the main face, then other faces with variants[].sample_font), shown as
                      «الخط الأول» «الخط الثاني» «الخط الثالث»; each one's payload goes on top
                      of `payload` (same path = replaced). Files identical in every choice are
                      moved to the common part automatically.
Payload items:
  {"zip": path, "exclude": [members], "only": ["prefix/"]}   whole game files from a ZIP
  {"file": path, "to": "rel/path"}                            one game file
  {"dir": path, "to": "rel/prefix", "exclude": [names]}       a folder of game files
  {"entries": dir, "container": "rel/game.jar"}               files that replace entries INSIDE a
                                                              game zip/jar (entry name = path in dir)
"""
from __future__ import annotations

import argparse
import colorsys
import datetime
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "installer" / "app" / "Installer7M.cs"
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
REFS = ["System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
        "System.IO.Compression.dll", "System.Web.Extensions.dll"]
REQUIRED = ("game_name", "slug", "version", "marker", "output_dir")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MANUAL = "التثبيت_اليدوي"
PREVIOUS = Path(r"<المستندات>\تعريبات_7M_الإصدارات_السابقة")   # private, not synced, not shared
README = "اقرأني_أولاً.txt"
MANUAL_GUIDE = "طريقة_التثبيت_اليدوي.txt"
COMMON = "1_الملفات_الأساسية"
ONLY = "ملفات_التعريب"
LABELS = ["الخط الأول", "الخط الثاني", "الخط الثالث", "الخط الرابع", "الخط الخامس"]
FOLDERS = ["2_الخط_الأول", "2_الخط_الثاني", "2_الخط_الثالث", "2_الخط_الرابع", "2_الخط_الخامس"]


def sha256(data_or_path) -> str:
    h = hashlib.sha256()
    if isinstance(data_or_path, (bytes, bytearray)):
        h.update(data_or_path)
    else:
        with open(data_or_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def safe_rel(name: str) -> str:
    rel = PurePosixPath(name.replace("\\", "/"))
    if rel.is_absolute() or not rel.parts or ".." in rel.parts or ":" in rel.parts[0]:
        raise ValueError(f"unsafe payload path: {name}")
    return str(rel)


# ---------------------------------------------------------------- payload
# A payload maps a key (game path, entry-or-None) to its source: a Path or bytes.
def collect(items: list, base: Path) -> dict[tuple[str, str | None], Path | bytes]:
    files: dict[tuple[str, str | None], Path | bytes] = {}

    def put(path: str, entry: str | None, src):
        key = (safe_rel(path), safe_rel(entry) if entry else None)
        if any((k[0].casefold(), (k[1] or "").casefold()) == (key[0].casefold(), (key[1] or "").casefold()) for k in files):
            raise ValueError(f"payload has duplicate path: {key}")
        files[key] = src

    for item in items:
        if "zip" in item:
            exclude = set(item.get("exclude", []))
            only = tuple(item.get("only", []))
            with zipfile.ZipFile(base / item["zip"]) as archive:
                for info in archive.infolist():
                    if info.is_dir() or info.filename in exclude or (only and not info.filename.startswith(only)):
                        continue
                    put(info.filename, None, archive.read(info))
        elif "file" in item:
            put(item["to"], None, base / item["file"])
        elif "dir" in item:
            src, exclude = base / item["dir"], set(item.get("exclude", []))
            for p in sorted(src.rglob("*")):
                if p.is_file() and p.name not in exclude:
                    put(str(PurePosixPath(item.get("to", "")) / p.relative_to(src).as_posix()), None, p)
        elif "entries" in item:
            src = base / item["entries"]
            for p in sorted(src.rglob("*")):
                if p.is_file():
                    put(item["container"], p.relative_to(src).as_posix(), p)
        else:
            raise ValueError(f"payload item needs zip, file, dir or entries: {item}")
    return files


def digest(src) -> tuple[str, int]:
    if isinstance(src, bytes):
        return sha256(src), len(src)
    return sha256(src), Path(src).stat().st_size


def load_originals(config: dict, base: Path) -> dict[str, list[str]]:
    spec = config.get("originals")
    if not spec:
        return {}
    if isinstance(spec, str):
        data = json.loads((base / spec).read_text(encoding="utf-8"))
        entries = data.get("files", data) if isinstance(data, dict) else data
        out: dict[str, list[str]] = {}
        items = entries.items() if isinstance(entries, dict) else ((e.get("path") or e.get("relative_path"), e) for e in entries)
        for rel, e in items:
            h = e if isinstance(e, str) else (e.get("original_sha256") or e.get("sha256_before") or e.get("sha256"))
            if rel and h:
                out[safe_rel(rel).casefold()] = [h.lower()]
        return out
    return {safe_rel(k).casefold(): ([v] if isinstance(v, str) else list(v)) for k, v in spec.items()}


# ---------------------------------------------------------------- art
def steam_cache(appid) -> Path | None:
    if not appid:
        return None
    for base in (Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")):
        d = base / "appcache" / "librarycache" / str(appid)
        if d.is_dir():
            return d
    return None


def find_in_cache(cache: Path | None, name: str) -> Path | None:
    if not cache:
        return None
    hits = sorted(cache.rglob(name), key=lambda p: p.stat().st_size, reverse=True)
    return hits[0] if hits else None


def exe_icon(exe: Path) -> bytes | None:
    """Return the first RT_GROUP_ICON of a PE file as .ico bytes (no external tools)."""
    data = exe.read_bytes()
    if data[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return None
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    dd = opt + (96 if magic == 0x10B else 112)
    rva = struct.unpack_from("<I", data, dd + 2 * 8)[0]
    if not rva:
        return None
    sec = opt + struct.unpack_from("<H", data, pe + 20)[0]
    sections = [struct.unpack_from("<8sIIII", data, sec + 40 * i) for i in range(nsec)]

    def off(r):
        for _, vsize, vaddr, rsize, raw in sections:
            if vaddr <= r < vaddr + max(vsize, rsize):
                return r - vaddr + raw
        raise ValueError("rva outside sections")

    base = off(rva)

    def entries(o):
        named, ids = struct.unpack_from("<HH", data, o + 12)
        return [struct.unpack_from("<II", data, o + 16 + 8 * i) for i in range(named + ids)]

    def leaf(o):
        while True:
            name_off = entries(o)[0][1]
            if name_off & 0x80000000:
                o = base + (name_off & 0x7FFFFFFF)
            else:
                d_rva, size = struct.unpack_from("<II", data, base + name_off)
                return data[off(d_rva):off(d_rva) + size]

    def by_type(t):
        for name, o in entries(base):
            if name == t and o & 0x80000000:
                return base + (o & 0x7FFFFFFF)
        return None

    groups, icons = by_type(14), by_type(3)
    if groups is None or icons is None:
        return None
    icon_dirs = {name: base + (o & 0x7FFFFFFF) for name, o in entries(icons)}
    grp = leaf(groups)
    count = struct.unpack_from("<H", grp, 4)[0]
    images = []
    for i in range(count):
        w, h, cc, res, planes, bits, size, ident = struct.unpack_from("<BBBBHHIH", grp, 6 + 14 * i)
        if ident in icon_dirs:
            images.append(((w, h, cc, res, planes, bits), leaf(icon_dirs[ident])))
    if not images:
        return None
    out = io.BytesIO()
    out.write(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for (w, h, cc, res, planes, bits), blob in images:
        out.write(struct.pack("<BBBBHHII", w, h, cc, res, planes, bits, len(blob), offset))
        offset += len(blob)
    for _, blob in images:
        out.write(blob)
    return out.getvalue()


def image_to_ico(src: Path) -> bytes:
    from PIL import Image
    img = Image.open(src).convert("RGBA")
    side = max(img.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    buf = io.BytesIO()
    canvas.save(buf, format="ICO", sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
    return buf.getvalue()


def prepare_background(src: Path) -> bytes:
    from PIL import Image
    img = Image.open(src).convert("RGB")
    if img.width > 1800:
        img = img.resize((1800, round(img.height * 1800 / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()


def pick_accent(bg: bytes) -> str:
    """Most frequent vivid colour of the background, brightened for buttons."""
    from PIL import Image
    img = Image.open(io.BytesIO(bg)).convert("RGB").resize((96, 54))
    best, score = (214, 160, 60), -1.0
    counts: dict[tuple, int] = {}
    raw = img.tobytes()
    for i in range(0, len(raw), 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        key = (r // 24, g // 24, b // 24)
        counts[key] = counts.get(key, 0) + 1
    for (r, g, b), n in counts.items():
        h, l, s = colorsys.rgb_to_hls((r * 24 + 12) / 255, (g * 24 + 12) / 255, (b * 24 + 12) / 255)
        if l < 0.18 or l > 0.85 or s < 0.35:
            continue
        sc = n * s * (1 - abs(l - 0.5))
        if sc > score:
            score, best = sc, colorsys.hls_to_rgb(h, 0.58, min(1.0, s * 1.1 + 0.15))
            best = tuple(round(c * 255) for c in best)
    return "#%02X%02X%02X" % best



# ---------------------------------------------------------------- guides
def readme_text(m: dict, exe: str) -> str:
    fonts = ""
    if m["variants"]:
        fonts = ("4. اختر خط التعريب داخل اللعبة (" + "، ".join(v["label"] for v in m["variants"])
                 + ") ثم اضغط «تثبيت التعريب». الخطوط نفس الخط بأحجام مختلفة، ويمكنك تغييره لاحقاً بزر «تغيير الخط».\n")
    else:
        fonts = "4. اضغط «تثبيت التعريب».\n"
    notes = "".join(f"- {n}\n" for n in m["notes"])
    return f"""{m['title']}
========================================

التثبيت بالأداة (الطريقة المقترحة):
1. فك ضغط ملف الـ zip كاملاً (زر يمين على الملف ← «استخراج الكل» / Extract All).
   لا تشغّل الأداة من داخل الـ zip؛ فهي تقرأ ملفاتها من مجلد «{MANUAL}» الذي بجانبها.
2. شغّل «{exe}».
   إذا ظهرت رسالة ويندوز «Windows protected your PC» فاضغط «More info» (مزيد من المعلومات)
   ثم «Run anyway» (تشغيل على أي حال). تظهر لأن الأداة غير موقّعة رقمياً.
3. تجد الأداة مجلد اللعبة تلقائياً (Steam أو Epic). إن لم تجده فاضغط «استعراض» واختر مجلد اللعبة
   (المجلد الذي فيه {m['marker']}).
{fonts}5. شغّل اللعبة من Steam أو Epic كالمعتاد.

الإزالة:
- افتح الأداة واضغط «إزالة التعريب»، أو من: الإعدادات ← التطبيقات ← {m['title']}.
- تُعاد ملفات اللعبة الأصلية كما كانت (محفوظة خارج مجلد اللعبة ومتحقق منها بالبصمة SHA-256).

التثبيت اليدوي:
- مجلد «{MANUAL}» فيه نفس ملفات التعريب مرتبة مثل مجلد اللعبة، مع ملف «{MANUAL_GUIDE}»
  يشرح أين يوضع كل ملف. زر «الملفات اليدوية» في الأداة يفتحه.

{('ملاحظات:' + chr(10) + notes + chr(10)) if notes else ''}⚠️ تنبيه التحديثات:
أي تحديث للعبة، أو أمر «التحقق من سلامة الملفات» (Verify) في Steam أو Epic، يعيد الملفات الإنجليزية.
عندها شغّل الأداة واضغط «تثبيت التعريب» مرة أخرى. وإذا غيّر التحديث الملفات المعرَّبة نفسها فقد ترفض
الأداة التثبيت حمايةً للعبة؛ انتظر إصداراً جديداً من التعريب مبنياً على نسخة اللعبة الجديدة.

ملفات الحفظ (Saves) لا تُمس.
الإصدار: {m['version']} — تعريبات 7M
"""


def manual_text(m: dict, game_hint: str) -> str:
    lines = [f"{m['title']} — التثبيت اليدوي", "=" * 40, "",
             "هذه نفس ملفات التعريب التي تستعملها الأداة، مرتبة مثل مجلد اللعبة.",
             f"مجلد اللعبة هو المجلد الذي فيه {m['marker']}" + (f" (مثلاً: {game_hint})" if game_hint else "") + ".", "",
             "قبل البدء: احتفظ بنسخة من كل ملف ستستبدله في مكان خارج مجلد اللعبة، أو استخدم لاحقاً",
             "«التحقق من سلامة الملفات» في Steam/Epic لإرجاع الملفات الأصلية. لا تضع النسخ داخل مجلد اللعبة.", "",
             "الخطوات:"]
    step = 1
    if m["files"]:
        folder = COMMON if m["variants"] else ONLY
        lines.append(f"{step}. انسخ محتوى مجلد «{folder}» إلى مجلد اللعبة ووافق على استبدال الملفات.")
        step += 1
    if m["variants"]:
        lines.append(f"{step}. اختر خطاً واحداً، وانسخ محتوى مجلده إلى مجلد اللعبة فوق ما سبق ووافق على الاستبدال:")
        for i, v in enumerate(m["variants"]):
            extra = "" if v["files"] else " (لا ملفات إضافية: يكفي ما في المجلد الأساسي)"
            lines.append(f"   - «{FOLDERS[i]}» = {v['label']}{extra}")
    containers = sorted({f["path"] for f in all_files(m) if f.get("entry")})
    for c in containers:
        name = PurePosixPath(c).name
        lines += ["", f"ملفات مجلد «داخل_{name}» لا تُنسخ إلى مجلد اللعبة مباشرة؛ مكانها داخل الملف {c}:",
                  f"   افتح {name} ببرنامج 7-Zip (زر يمين ← 7-Zip ← Open archive)، ثم اسحب محتويات «داخل_{name}»",
                  "   إلى داخله في نفس المسارات ووافق على الاستبدال، ثم أغلق 7-Zip."]
    lines += ["", "قائمة الملفات ومكان كل ملف داخل مجلد اللعبة:"]
    for f in all_files(m):
        where = f["path"].replace("/", "\\") + (f"  (داخله: {f['entry']})" if f.get("entry") else "")
        lines += [f"- {f['src']}", f"    ← {where}", f"    SHA-256: {f['sha256']}"]
    lines += ["", "⚠️ أي تحديث للعبة أو «التحقق من سلامة الملفات» يعيد الملفات الإنجليزية؛ أعد النسخ بعده.",
              "ملفات الحفظ لا تتأثر."]
    return "\n".join(lines) + "\n"


def all_files(m: dict) -> list[dict]:
    out = list(m["files"])
    for v in m["variants"]:
        out += v["files"]
    return out


def write_text(path: Path, text: str) -> None:
    path.write_text("﻿" + text.replace("\n", "\r\n"), encoding="utf-8")


# ---------------------------------------------------------------- build
def build(config_path: Path, out_dir_override: Path | None = None) -> tuple[Path, dict, dict, Path]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    base = config_path.parent
    missing = [k for k in REQUIRED if not config.get(k)]
    if missing:
        raise SystemExit(f"missing settings: {', '.join(missing)}")
    if not config.get("steam_folder") and not config.get("epic_folder") and not config.get("fallback_dir"):
        raise SystemExit("set steam_folder, epic_folder or fallback_dir")
    if not CSC.is_file():
        raise SystemExit(f"C# compiler missing: {CSC} (.NET Framework 4.8 is part of Windows 10/11)")
    config.setdefault("payload", [])
    vcfg = config.get("variants", [])
    if len(vcfg) == 1 or len(vcfg) > 5:
        raise SystemExit("variants: give 2 to 5 font choices, or none")
    out_dir = out_dir_override or (base / config["output_dir"])
    out_zip = (out_dir / f"تعريب_{config['game_name']}_7M.zip").resolve()
    every = config["payload"] + [i for v in vcfg for i in v.get("payload", [])]
    if any("zip" in i and (base / i["zip"]).resolve() == out_zip for i in every):
        raise SystemExit("payload reads the ZIP that --package replaces; point it at a copy under إصدارات_سابقة")

    common = collect(config["payload"], base)
    vfiles = [collect(v.get("payload", []), base) for v in vcfg]
    if vfiles:   # files identical in every font choice belong to the common part
        hashes = [{k: digest(s)[0] for k, s in vf.items()} for vf in vfiles]
        shared = set.intersection(*(set(h) for h in hashes))
        for k in shared:
            if all(h[k] == hashes[0][k] for h in hashes):
                common[k] = vfiles[0][k]
                for vf in vfiles:
                    del vf[k]
    if not common and not any(vfiles):
        raise SystemExit("payload is empty")
    originals = load_originals(config, base)

    work = ROOT / "build" / "installers" / config["slug"]
    if work.exists():
        shutil.rmtree(work)
    stage = work / "package"
    man = stage / MANUAL
    man.mkdir(parents=True)

    def place(key, src, folder):
        path, entry = key
        rel = path if entry is None else f"داخل_{PurePosixPath(path).name}/{entry}"
        dst = man / folder / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, bytes):
            dst.write_bytes(src)
        else:
            shutil.copyfile(src, dst)
        h, size = digest(dst)
        return {"path": path, "entry": entry, "sha256": h, "size": size, "src": f"{folder}/{rel}",
                "original_sha256": originals.get(path.casefold(), [])}

    order = lambda kv: (kv[0][0], kv[0][1] or "")
    files = [place(k, s, COMMON if vcfg else ONLY) for k, s in sorted(common.items(), key=order)]
    variants = []
    for i, (v, vf) in enumerate(zip(vcfg, vfiles)):
        (man / FOLDERS[i]).mkdir(exist_ok=True)
        item = {"id": v.get("id") or f"font{i + 1}", "label": v.get("label") or LABELS[i],
                "caption": v.get("caption"), "font": (f"sample{i}.ttf" if v.get("sample_font") else ("sample.ttf" if config.get("sample_font") else None)), "scale": float(v.get("scale", 1.0)),
                "files": [place(k, s, FOLDERS[i]) for k, s in sorted(vf.items(), key=order)]}
        if not item["files"]:
            write_text(man / FOLDERS[i] / "اقرأني.txt", f"{item['label']} موجود في مجلد «{COMMON}»؛ لا تحتاج نسخ شيء آخر.\n")
        variants.append(item)

    cache = steam_cache(config.get("steam_appid"))
    bg_src = Path(base / config["background"]) if config.get("background") else find_in_cache(cache, "library_hero.jpg")
    logo_src = Path(base / config["logo"]) if config.get("logo") else find_in_cache(cache, "logo.png")
    resources = {"manifest.json": work / "manifest.json"}
    if config.get("sample_font"):   # the game's own Arabic font: each choice's sample is drawn with it
        shutil.copyfile(base / config["sample_font"], work / "sample.ttf")
        resources["sample.ttf"] = work / "sample.ttf"
    for i, v in enumerate(vcfg):   # a choice with its own face (variants[].sample_font) is drawn in that face
        if v.get("sample_font"):
            shutil.copyfile(base / v["sample_font"], work / f"sample{i}.ttf")
            resources[f"sample{i}.ttf"] = work / f"sample{i}.ttf"
    accent = config.get("accent")
    if bg_src and bg_src.is_file():
        bg = prepare_background(bg_src)
        (work / "bg.jpg").write_bytes(bg)
        resources["bg.jpg"] = work / "bg.jpg"
        accent = accent or pick_accent(bg)
    if logo_src and logo_src.is_file():
        shutil.copyfile(logo_src, work / "logo.png")
        resources["logo.png"] = work / "logo.png"
    if config.get("ui_font"):
        shutil.copyfile(base / config["ui_font"], work / "font.ttf")
        resources["font.ttf"] = work / "font.ttf"

    ico = None
    icon_src = Path(base / config["icon"]) if config.get("icon") else None
    if icon_src is None and config.get("fallback_dir"):
        cand = Path(config["fallback_dir"]) / config["marker"]
        icon_src = cand if cand.is_file() and cand.suffix.lower() == ".exe" else None
    if icon_src and icon_src.is_file():
        ico = icon_src.read_bytes() if icon_src.suffix.lower() == ".ico" else (
            exe_icon(icon_src) if icon_src.suffix.lower() == ".exe" else image_to_ico(icon_src))
    if ico is None and logo_src and logo_src.is_file():
        ico = image_to_ico(logo_src)
    if ico:
        (work / "app.ico").write_bytes(ico)

    title = config.get("title") or f"تعريب {config['game_name']} — تعريبات 7M"
    manifest = {
        "game_name": config["game_name"], "title": title, "slug": config["slug"], "version": config["version"],
        "publisher": config.get("publisher", "تعريبات 7M"), "marker": config["marker"],
        "steam_folder": config.get("steam_folder", ""), "epic_folder": config.get("epic_folder", ""),
        "fallback_dir": config.get("fallback_dir", ""), "accent": accent or "#D6A03C",
        "credit": config.get("credit", "تعريبات 7M"), "notes": config.get("notes", []),
        "links": config.get("links", []), "files": files, "variants": variants, "manual_dir": MANUAL,
        "sample_text": config.get("sample_text", "هذا مثال لشكل التعريب داخل اللعبة"),
    }
    (work / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    def cs(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    numeric = [("".join(c for c in p if c.isdigit()) or "0") for p in config["version"].split(".")]
    numeric = ".".join(str(min(int(p), 65535)) for p in (numeric + ["0"] * 4)[:4])
    (work / "BuildInfo.cs").write_text(
        "using System.Reflection;\n"
        f'[assembly: AssemblyTitle("{cs(title)}")]\n'
        f'[assembly: AssemblyProduct("{cs(title)}")]\n'
        f'[assembly: AssemblyCompany("{cs(manifest["publisher"])}")]\n'
        f'[assembly: AssemblyDescription("{cs(title)}")]\n'
        f'[assembly: AssemblyCopyright("{cs(manifest["credit"])}")]\n'
        f'[assembly: AssemblyVersion("{numeric}")]\n'
        f'[assembly: AssemblyFileVersion("{numeric}")]\n'
        f'[assembly: AssemblyInformationalVersion("{cs(config["version"])}")]\n', encoding="utf-8")
    (work / "app.manifest").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">\n'
        ' <trustInfo xmlns="urn:schemas-microsoft-com:asm.v2"><security><requestedPrivileges>\n'
        '  <requestedExecutionLevel level="asInvoker" uiAccess="false"/>\n'
        ' </requestedPrivileges></security></trustInfo>\n'
        ' <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>\n'
        '  <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>\n'
        ' </application></compatibility>\n'
        ' <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>\n'
        '  <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>\n'
        '  <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>\n'
        ' </windowsSettings></application>\n'
        '</assembly>\n', encoding="utf-8")

    exe = stage / ((config.get("output_name") or f"تعريب_{config['game_name']}_7M") + ".exe")
    tmp_exe = work / "installer.exe"   # csc cannot write a non-ASCII output path reliably
    args = [str(CSC), "/nologo", "/target:winexe", "/optimize+", "/platform:anycpu",
            f"/out:{tmp_exe}", f"/win32manifest:{work / 'app.manifest'}"]
    if ico:
        args.append(f"/win32icon:{work / 'app.ico'}")
    args += [f"/r:{r}" for r in REFS]
    args += [f"/resource:{p},{name}" for name, p in resources.items()]
    args += [str(APP), str(work / "BuildInfo.cs")]
    result = subprocess.run(args, capture_output=True, text=True, creationflags=NO_WINDOW)
    if result.returncode:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"csc failed ({result.returncode})")
    shutil.copyfile(tmp_exe, exe)
    write_text(stage / README, readme_text(manifest, exe.name))
    write_text(man / MANUAL_GUIDE, manual_text(manifest, config.get("fallback_dir", "")))
    top = sorted(p.name for p in stage.iterdir())
    if len(top) != 3:
        raise SystemExit(f"package must hold exactly 3 items, has {top}")
    size = sum(p.stat().st_size for p in stage.rglob("*") if p.is_file())
    info = {"exe": str(exe), "exe_bytes": exe.stat().st_size, "package_bytes": size, "files": len(all_files(manifest)),
            "fonts": len(variants) or 1, "background": str(bg_src) if bg_src else None,
            "logo": str(logo_src) if logo_src else None, "icon": bool(ico), "accent": manifest["accent"],
            "originals_checked": sum(1 for f in all_files(manifest) if f["original_sha256"])}
    (work / "build_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return exe, manifest, config, out_zip


# ---------------------------------------------------------------- self-test
def run_exe(exe: Path, *args: str) -> dict:
    with tempfile.TemporaryDirectory() as t:
        res = Path(t) / "r.json"
        code = subprocess.run([str(exe), *args, "--quiet", "--no-registry", "--result", str(res)],
                              creationflags=NO_WINDOW, timeout=3600).returncode
        out = json.loads(res.read_text(encoding="utf-8")) if res.exists() else {"code": code, "message": "no result"}
        out["exit"] = code
        return out


def items(m: dict, variant: str | None) -> list[dict]:
    """The files one install writes: common files plus the chosen (default: first) font's files."""
    vs = m["variants"]
    v = next((x for x in vs if x["id"] == variant), vs[0] if vs else None)
    key = lambda f: (f["path"].casefold(), (f.get("entry") or "").casefold())
    over = {key(f) for f in v["files"]} if v else set()
    return [f for f in m["files"] if key(f) not in over] + (v["files"] if v else [])


def entry_sha(container: Path, entry: str) -> str | None:
    try:
        with zipfile.ZipFile(container) as z:
            return sha256(z.read(entry))
    except (KeyError, zipfile.BadZipFile, FileNotFoundError):
        return None


def selftest(exe: Path, m: dict) -> None:
    """Install, switch fonts and remove on a synthetic game copy: hashes, entries inside
    containers, version guard, missing-files guard, backup location, saves untouched."""
    every = all_files(m)
    whole = sorted({f["path"] for f in every if not f.get("entry")})
    containers = sorted({f["path"] for f in every if f.get("entry")})

    def check(cond, what):
        if not cond:
            raise SystemExit(f"SELFTEST FAILED: {what}")

    with tempfile.TemporaryDirectory(prefix="taarib7m_test_") as t:
        game, store = Path(t) / "game", Path(t) / "store"
        game.mkdir()
        (game / m["marker"]).write_bytes(b"marker")
        originals = {}
        for i, path in enumerate(whole + [c for c in containers if c not in whole]):
            if path in containers or i % 2 == 0:   # containers must exist; half the plain files are new
                p = game / path
                p.parent.mkdir(parents=True, exist_ok=True)
                if path in containers:
                    with zipfile.ZipFile(p, "w") as z:
                        z.writestr("keep/me.txt", b"untouched entry")
                        for f in every:
                            if f["path"] == path and f.get("entry"):
                                z.writestr(f["entry"], os.urandom(32))
                else:
                    p.write_bytes(os.urandom(64) + path.encode())
                originals[path] = sha256(p)
        save = game / "Saved" / "slot1.sav"
        save.parent.mkdir()
        save.write_bytes(b"progress")
        guarded = any(f["original_sha256"] for f in items(m, None) if f["path"] in originals)

        def verify_installed(vid):
            patched = {f["path"] for f in items(m, vid) if f.get("entry")}
            for f in items(m, vid):
                p = game / f["path"]
                if not f.get("entry") and f["path"] in patched:
                    continue   # a whole file whose entries this font replaces: its entries are checked instead
                got = entry_sha(p, f["entry"]) if f.get("entry") else (sha256(p) if p.exists() else None)
                check(got == f["sha256"], f"font {vid}: {f['path']} {f.get('entry') or ''}")
            if containers:
                for c in containers:
                    check(entry_sha(game / c, "keep/me.txt") is not None or c in whole, f"container {c} lost other entries")
            wanted = whole_set = {f["path"] for f in items(m, vid)} | {m["marker"], "Saved/slot1.sav"} | set(originals)
            actual = {p.relative_to(game).as_posix() for p in game.rglob("*") if p.is_file()}
            check(actual <= wanted, f"unexpected files in game folder: {sorted(actual - wanted)}")

        st = run_exe(exe, "--status", "--game", str(game), "--backup-root", str(store))
        check(st["exit"] == 0 and st["state"] in ("NotInstalled", "VersionMismatch"), f"status before install: {st}")
        r = run_exe(exe, "--install", "--game", str(game), "--backup-root", str(store))
        if guarded:
            check(r["exit"] == 3, f"version guard did not stop a mismatched game: {r}")
            r = run_exe(exe, "--install", "--force", "--game", str(game), "--backup-root", str(store))
        check(r["exit"] == 0 and r["state"] == "Installed", f"install: {r}")
        verify_installed(None)
        inside = [p for p in game.rglob("*") if p.is_file() and (
            "backup" in p.name.lower() or p.suffix.lower() in (".bak", ".original_backup") or "taarib7m" in p.name.lower())]
        check(not inside, f"backup files inside the game folder: {inside}")
        state = json.loads(next(store.rglob("state.json")).read_text(encoding="utf-8"))
        check(all(e["installed_sha256"] for e in state["files"]), "state.json lacks hashes")
        r2 = run_exe(exe, "--install", "--force", "--game", str(game), "--backup-root", str(store))
        check(r2["exit"] == 0 and r2["state"] == "Installed", f"reinstall: {r2}")
        for v in m["variants"][1:] + m["variants"][:1]:   # every other font, then back to the first
            rv = run_exe(exe, "--install", "--force", "--variant", v["id"], "--game", str(game), "--backup-root", str(store))
            check(rv["exit"] == 0 and rv["state"] == "Installed" and rv["variant"] == v["id"], f"font {v['id']}: {rv}")
            verify_installed(v["id"])
        hidden = exe.parent / (MANUAL + "_hidden")
        (exe.parent / MANUAL).rename(hidden)
        try:
            miss = run_exe(exe, "--install", "--game", str(game), "--backup-root", str(store))
        finally:
            hidden.rename(exe.parent / MANUAL)
        check(miss["exit"] == 7, f"missing manual folder not reported: {miss}")
        u = run_exe(exe, "--uninstall", "--game", str(game), "--backup-root", str(store))
        check(u["exit"] == 0, f"uninstall: {u}")
        for path in set(whole) | set(containers):
            p = game / path
            if path in originals:
                check(p.is_file() and sha256(p) == originals[path], f"original not restored: {path}")
            else:
                check(not p.exists(), f"added file not removed: {path}")
        check(save.read_bytes() == b"progress", "save file changed")
        check(not any(store.rglob("*.json")), "backup store not cleaned after removal")
        n = run_exe(exe, "--uninstall", "--game", str(game), "--backup-root", str(store))
        check(n["exit"] == 6, f"second uninstall should report nothing installed: {n}")
        bad = run_exe(exe, "--install", "--game", str(Path(t)), "--backup-root", str(store))
        check(bad["exit"] == 2, f"non-game folder accepted: {bad}")
    print(f"SELFTEST=PASS files={len(every)} fonts={len(m['variants']) or 1} containers={len(containers)} guarded={guarded}")


# ---------------------------------------------------------------- package
def compressible(path: Path) -> bool:
    if path.stat().st_size < (8 << 20):
        return True
    import zlib
    with open(path, "rb") as fh:
        sample = fh.read(4 << 20)
    return len(zlib.compress(sample, 1)) < 0.9 * len(sample)


def package(stage: Path, out_zip: Path, config: dict) -> Path:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        # Previous versions are for the author only: a private local folder, never the shared output folder.
        old = Path(config.get("previous_dir") or (PREVIOUS / config["game_name"]))
        old.mkdir(parents=True, exist_ok=True)
        stamp = datetime.date.fromtimestamp(out_zip.stat().st_mtime).isoformat()
        target, n = old / f"{out_zip.stem}_{stamp}.zip", 2
        while target.exists():
            target, n = old / f"{out_zip.stem}_{stamp}_{n}.zip", n + 1
        shutil.move(str(out_zip), target)
        print(f"PREVIOUS={target}")
    tmp = out_zip.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w") as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                mode = zipfile.ZIP_DEFLATED if compressible(p) else zipfile.ZIP_STORED
                z.write(p, p.relative_to(stage).as_posix(), compress_type=mode, compresslevel=6 if mode == zipfile.ZIP_DEFLATED else None)
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise SystemExit(f"package check failed: {tmp}")
        tops = {n.split("/")[0] for n in z.namelist()}
        if len(tops) != 3:
            raise SystemExit(f"package must hold 3 items, has {sorted(tops)}")
    tmp.replace(out_zip)
    mirror = config.get("mirror_dir")
    if mirror and Path(mirror).parent.is_dir():   # CONSTITUTION item 6: also the local Desktop folder
        Path(mirror).mkdir(exist_ok=True)
        dst = Path(mirror) / out_zip.name
        shutil.copyfile(out_zip, dst)
        if sha256(dst) != sha256(out_zip):
            raise SystemExit(f"mirror copy differs: {dst}")
        print(f"MIRROR={dst}")
    return out_zip


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", type=Path)
    parser.add_argument("--selftest", action="store_true", help="automated install/font-switch/remove test after building")
    parser.add_argument("--package", action="store_true", help="write the 3-item ZIP to output_dir (old one -> إصدارات_سابقة)")
    parser.add_argument("--out-dir", type=Path, help="override output_dir (e.g. a build/ folder for a trial)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    exe, manifest, config, out_zip = build(args.config.resolve(), args.out_dir)
    work = ROOT / "build" / "installers" / config["slug"]
    info = json.loads((work / "build_info.json").read_text(encoding="utf-8"))
    print(f"EXE={exe} EXE_BYTES={info['exe_bytes']} PACKAGE_BYTES={info['package_bytes']} FILES={info['files']} "
          f"FONTS={info['fonts']} ACCENT={info['accent']} BG={'yes' if info['background'] else 'no'} "
          f"LOGO={'yes' if info['logo'] else 'no'} ICON={'yes' if info['icon'] else 'no'} ORIGINAL_HASHES={info['originals_checked']}")
    shot = work / "preview.png"
    subprocess.run([str(exe), "--screenshot", str(shot), "--game", config.get("fallback_dir") or ""],
                   creationflags=NO_WINDOW, timeout=300)
    if shot.exists():
        print(f"PREVIEW={shot}")
    if args.selftest:
        selftest(exe, manifest)
    if args.package:
        print(f"ZIP={package(exe.parent, out_zip, config)} BYTES={out_zip.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
