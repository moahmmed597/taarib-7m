"""Build the Frostpunk 2 Arabic patch pak from translation units (no game files touched).

Steps: loc.py rebuild of en/Game.locres from the original English copy in
work/extracted -> copy work/pak_staging (fonts) -> swap in the new Game.locres
-> repak pack (V11, mount ../../../, seed 0x0E83039D, as the shipped r1) ->
verify that only Game.locres differs from the staging fonts.

Usage:
  python work/tools/fp2_build_pak.py --out builds/r3_2026-11-07 [--min-status translated]
Then install with: python work/tools/fp2_install.py install --game <root> --pak <out>/zz_Taarib_Arabic_P.pak
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REL = "Frostpunk2/Content/Localization/Game/en/Game.locres"
REPAK = ROOT / ".tools/repak-0.2.3/repak.exe"
SEED = str(0x0E83039D)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-status", default="translated")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out = (ROOT / a.out).resolve()
    if out.exists():
        raise SystemExit(f"{out} exists; choose a new build folder")
    subprocess.run([sys.executable, str(ROOT / "scripts/loc.py"), "rebuild", "--adapter", "adapters/frostpunk2_locres.py",
                    "--game", "work/extracted", "--min-status", a.min_status, "--out", str(out)], cwd=ROOT, check=True)
    stage = out / "pak_staging"
    shutil.copytree(ROOT / "work/pak_staging", stage)
    shutil.copyfile(out / REL, stage / REL)
    pak = out / "zz_Taarib_Arabic_P.pak"
    subprocess.run([str(REPAK), "pack", "--version", "V11", "-p", SEED, "-q", str(stage), str(pak)], check=True)
    listing = subprocess.run([str(REPAK), "hash-list", str(pak)], capture_output=True, text=True, check=True).stdout
    packed = {ln.split()[1]: ln.split()[0] for ln in listing.splitlines() if len(ln.split()) == 2}
    staged = {str(p.relative_to(ROOT / "work/pak_staging")).replace("\\", "/"): sha(p)
              for p in (ROOT / "work/pak_staging").rglob("*") if p.is_file()}
    differ = sorted(k for k in staged if packed.get(k) != staged[k])
    if set(packed) != set(staged) or differ not in ([REL], []):
        raise SystemExit(f"unexpected pak content: differ={differ[:5]} files={len(packed)}/{len(staged)}")
    print(f"PAK={pak} SHA256={sha(pak)} SIZE={pak.stat().st_size} FILES={len(packed)} CHANGED_ONLY={REL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
