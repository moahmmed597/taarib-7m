"""Extract the original (unmodified) Frostpunk 2 .ufont files from the game's own paks into a build folder.

Read-only on the game folder. usage: python work/tools/fp2_extract_fonts.py <out dir> [--game <root>]
"""
import argparse
import glob
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPAK = ROOT / ".tools/repak-0.2.3/repak.exe"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--game", default=r"D:\SteamLibrary\steamapps\common\Frostpunk2")
    a = ap.parse_args()
    paks = sorted(glob.glob(str(Path(a.game) / "Frostpunk2/Content/Paks/pakchunk*-Windows.pak")))
    for p in paks:
        listing = subprocess.run([str(REPAK), "list", p], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        if "UI/Assets/Fonts/Barlow/" in listing:
            subprocess.run([str(REPAK), "unpack", "-q", "-o", a.out, "-i", "Frostpunk2/Content/UI/Assets/Fonts", p], check=True)
            print("extracted from", Path(p).name)
            return 0
    raise SystemExit("fonts not found in any pakchunk")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
