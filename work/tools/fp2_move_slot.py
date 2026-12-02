"""Move the Frostpunk 2 Arabic pak from the English culture slot to another (default: de).

Constitution pillar 2, item 6: put Arabic in another language slot when possible so English stays original.
Unpacks <src pak>, renames Content/Localization/Game/en/Game.locres and Content/Movies/*_en.srt to the
target culture, repacks with the same settings as fp2_build_pak.py (V11, seed 0x0E83039D) and verifies
that every other file is byte-identical. Writes nothing in the game folder.

usage: python work/tools/fp2_move_slot.py --src build/font_variants/fp2/shipped/zz_Taarib_Arabic_P.pak \
           --dst build/font_variants/fp2/de_shipped/zz_Taarib_Arabic_P.pak [--culture de]
"""
import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPAK = ROOT / ".tools/repak-0.2.3/repak.exe"
SEED = str(0x0E83039D)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--culture", default="de")
    a = ap.parse_args()
    src, dst = (ROOT / a.src), (ROOT / a.dst)
    if dst.exists():
        raise SystemExit(f"{dst} exists")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        stage = Path(tmp) / "stage"
        subprocess.run([str(REPAK), "unpack", "-q", "-o", str(stage), str(src)], check=True)
        loc = stage / "Frostpunk2/Content/Localization/Game"
        (loc / a.culture).mkdir(parents=True, exist_ok=True)
        shutil.move(str(loc / "en/Game.locres"), str(loc / a.culture / "Game.locres"))
        (loc / "en").rmdir()
        for f in (stage / "Frostpunk2/Content/Movies").glob("*_en.srt"):
            f.rename(f.with_name(f.name[:-len("_en.srt")] + f"_{a.culture}.srt"))
        subprocess.run([str(REPAK), "pack", "--version", "V11", "-p", SEED, "-q", str(stage), str(dst)], check=True)
    def hashes(p):
        out = subprocess.run([str(REPAK), "hash-list", str(p)], capture_output=True, text=True, check=True).stdout
        return {ln.split()[1]: ln.split()[0] for ln in out.splitlines() if len(ln.split()) == 2}
    h1, h2 = hashes(src), hashes(dst)
    moved = {k: (k.replace("/en/Game.locres", f"/{a.culture}/Game.locres").replace("_en.srt", f"_{a.culture}.srt")) for k in h1
             if "/en/Game.locres" in k or k.endswith("_en.srt")}
    expect = {moved.get(k, k): v for k, v in h1.items()}
    if expect != h2:
        raise SystemExit("verification failed: pak contents differ beyond the renames")
    print("OK", dst, hashlib.sha256(dst.read_bytes()).hexdigest(), "renamed:", sorted(moved.values()))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
