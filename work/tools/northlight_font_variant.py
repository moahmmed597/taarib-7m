"""Make a font-size variant of an already built Northlight (Alan Wake) Arabic package.

Takes the shipped Arabic .bin/.rmdp packages, scales only the Arabic glyphs of every
.binfnt font inside them (advance and plane bounds; the atlas image is untouched),
and repacks with `northlighttools rmdp pack --original`, so every other file keeps
its exact bytes and place. Then it extracts the new package and proves that only the
font files changed.

    python work/tools/northlight_font_variant.py --game alan-wake-remastered \
        --package build/font_variants/awr/shipped/ep999-000-de.rmdp \
        --package build/font_variants/awr/shipped/ep999-000-en.rmdp \
        --scale 1.15 --out build/font_variants/awr/font2

Arabic ranges: U+0600-06FF, U+0750-077F, U+08A0-08FF, U+FB50-FDFF, U+FE70-FEFF.
Read-only for game folders; writes only under --out and a temp folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NT = Path(r"<tools>\northlighttools.exe")
RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def arabic(cp: int) -> bool:
    return any(a <= cp <= b for a, b in RANGES)


def nt(*args: str) -> None:
    r = subprocess.run([str(NT), *args], capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode:
        raise SystemExit(f"northlighttools {' '.join(args[:2])} failed:\n{r.stdout}\n{r.stderr}")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree(d: Path) -> dict[str, str]:
    return {p.relative_to(d).as_posix(): sha(p) for p in d.rglob("*") if p.is_file()}


def scale_font(binfnt: Path, work: Path, scale: float, line_scale: float) -> bool:
    dec = work / ("dec_" + binfnt.stem)
    dec.mkdir(parents=True)
    nt("binfnt", "decompile", str(binfnt), str(dec))
    js = next(dec.glob("*.json"))
    data = json.loads(js.read_text(encoding="utf-8"))
    n = 0
    for g in data["glyphs"]:
        if arabic(g.get("unicode", -1)):
            g["advance"] = round(g["advance"] * scale, 6)
            for k in ("left", "right", "top", "bottom"):
                g["planeBounds"][k] = round(g["planeBounds"][k] * scale, 6)
            n += 1
    if not n:
        return False
    data["metrics"]["lineHeight"] = round(data["metrics"]["lineHeight"] * line_scale, 6)
    js.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    nt("binfnt", "compile", str(js), str(binfnt))
    print(f"  {binfnt.name}: scaled {n} Arabic glyphs x{scale}")
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True, choices=["alan-wake", "alan-wake-remastered"])
    ap.add_argument("--package", action="append", required=True, type=Path, help=".rmdp (its .bin must sit next to it)")
    ap.add_argument("--scale", type=float, required=True, help="Arabic glyph size factor, e.g. 1.15")
    ap.add_argument("--line-scale", type=float, default=1.0, help="lineHeight factor (default 1.0 = unchanged)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    report = {"scale": a.scale, "line_scale": a.line_scale, "packages": {}}
    for pkg in a.package:
        with tempfile.TemporaryDirectory(prefix="nlfv_") as t:
            t = Path(t)
            src = t / "src"
            nt("rmdp", "extract", str(pkg), str(src))
            before = tree(src)
            changed = [f.relative_to(src).as_posix() for f in sorted(src.rglob("*.binfnt"))
                       if scale_font(f, t / "w" / f.parent.name, a.scale, a.line_scale)]
            out_rmdp = a.out / pkg.name
            nt("rmdp", "pack", "--original", str(pkg), str(src), str(out_rmdp))   # --original also fixes the format
            chk = t / "chk"
            nt("rmdp", "extract", str(out_rmdp), str(chk))
            after = tree(chk)
            diff = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
            if set(diff) != set(changed) or before.keys() != after.keys():
                raise SystemExit(f"{pkg.name}: unexpected differences {diff} (expected {changed})")
            report["packages"][pkg.name] = {"fonts_changed": changed, "rmdp_sha256": sha(out_rmdp),
                                            "bin_sha256": sha(out_rmdp.with_suffix(".bin"))}
            print(f"{pkg.name}: OK, only {len(changed)} font file(s) differ")
    (a.out / "variant_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
