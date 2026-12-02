"""Install or remove the Frostpunk 2 Arabic patch pak (adds one new file only).

The patch never replaces a game file: it adds `zz_Taarib_Arabic_P.pak` to
`Frostpunk2/Content/Paks/`, which Unreal mounts with higher priority than the
base paks. The install record lives OUTSIDE the game folder (constitution
item 14) in `Documents/Taarib/backups/Frostpunk2/install_manifest.json`.

Usage:
    python work/tools/fp2_install.py install --game <Frostpunk2 root> --pak <built pak>
    python work/tools/fp2_install.py uninstall --game <Frostpunk2 root>
    python work/tools/fp2_install.py status --game <Frostpunk2 root>
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

PAK_NAME = "zz_Taarib_Arabic_P.pak"
REL = Path("Frostpunk2/Content/Paks") / PAK_NAME
STATE = Path(__file__).resolve().parents[2] / "backups" / "Frostpunk2"
MANIFEST = STATE / "install_manifest.json"
BACKUP_MARKERS = ("backup", ".bak", ".original")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_game(game: Path) -> None:
    if not (game / "Frostpunk2.exe").is_file() or not (game / "Frostpunk2/Content/Paks").is_dir():
        raise SystemExit(f"not a Frostpunk 2 install: {game}")


def backups_inside(game: Path) -> list[str]:
    hits = []
    for p in (game / "Frostpunk2").rglob("*"):
        if any(m in p.name.lower() for m in BACKUP_MARKERS):
            hits.append(str(p))
    return hits


def install(game: Path, pak: Path) -> int:
    check_game(game)
    dest = game / REL
    if dest.exists() and MANIFEST.exists():
        prev = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if sha256(dest) != prev.get("sha256"):
            raise SystemExit("installed pak differs from the recorded one; refusing to overwrite an unknown file")
    elif dest.exists():
        raise SystemExit(f"{dest} exists but no install record; refusing to overwrite an unknown file")
    tmp = dest.with_name(dest.name + ".tmp-taarib")
    shutil.copyfile(pak, tmp)
    digest = sha256(tmp)
    if digest != sha256(pak):
        tmp.unlink()
        raise SystemExit("copy verification failed")
    tmp.replace(dest)
    STATE.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps({
        "game_root": str(game), "added_file": str(REL).replace("\\", "/"), "sha256": digest,
        "size": dest.stat().st_size, "installed_at": dt.datetime.now().isoformat(timespec="seconds"),
        "replaced_game_files": [],
    }, indent=2), encoding="utf-8")
    print(f"INSTALLED {dest} sha256={digest}")
    inside = backups_inside(game)
    print("BACKUPS_INSIDE_GAME_FOLDER", inside if inside else "none")
    return 0


def uninstall(game: Path) -> int:
    check_game(game)
    dest = game / REL
    if not dest.exists():
        print("NOT_INSTALLED")
        return 0
    if MANIFEST.exists() and sha256(dest) != json.loads(MANIFEST.read_text(encoding="utf-8"))["sha256"]:
        raise SystemExit("installed pak differs from the recorded one; remove it by hand after checking")
    dest.unlink()
    print(f"REMOVED {dest}")
    return 0


def status(game: Path) -> int:
    check_game(game)
    dest = game / REL
    rec = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else None
    print(json.dumps({"installed": dest.exists(), "sha256": sha256(dest) if dest.exists() else None,
                      "record": rec, "backups_inside_game_folder": backups_inside(game)}, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["install", "uninstall", "status"])
    ap.add_argument("--game", required=True, type=Path)
    ap.add_argument("--pak", type=Path)
    a = ap.parse_args()
    if a.action == "install":
        if not a.pak:
            ap.error("--pak is required for install")
        return install(a.game, a.pak)
    return uninstall(a.game) if a.action == "uninstall" else status(a.game)


if __name__ == "__main__":
    sys.exit(main())
