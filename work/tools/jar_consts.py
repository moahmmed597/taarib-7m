"""Print the numeric and string constants of Java classes inside a jar (reading only).

Used to find layout constants (box widths, font sizes) of Slay the Spire classes without running the game.
usage: python work/tools/jar_consts.py <jar> <class path suffix> [...]    e.g. core/FontHelper tips/PowerTip
"""
import struct
import sys
import zipfile


def parse(data: bytes):
    pos = 8
    n = struct.unpack(">H", data[pos:pos + 2])[0]
    pos += 2
    pool = [None] * n
    i = 1
    while i < n:
        t = data[pos]
        pos += 1
        if t == 1:
            ln = struct.unpack(">H", data[pos:pos + 2])[0]
            pool[i] = ("utf8", data[pos + 2:pos + 2 + ln].decode("utf-8", "replace"))
            pos += 2 + ln
        elif t == 3:
            pool[i] = ("int", struct.unpack(">i", data[pos:pos + 4])[0]); pos += 4
        elif t == 4:
            pool[i] = ("float", round(struct.unpack(">f", data[pos:pos + 4])[0], 4)); pos += 4
        elif t == 5:
            pool[i] = ("long", struct.unpack(">q", data[pos:pos + 8])[0]); pos += 8; i += 1
        elif t == 6:
            pool[i] = ("double", struct.unpack(">d", data[pos:pos + 8])[0]); pos += 8; i += 1
        elif t in (7, 8, 16, 19, 20):
            pos += 2
        elif t in (9, 10, 11, 12, 17, 18):
            pos += 4
        elif t == 15:
            pos += 3
        else:
            raise ValueError(f"bad tag {t}")
        i += 1
    return pool


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    z = zipfile.ZipFile(sys.argv[1])
    for suffix in sys.argv[2:]:
        name = next((n for n in z.namelist() if n.endswith(suffix + ".class")), None)
        if not name:
            print("no class", suffix)
            continue
        pool = parse(z.read(name))
        print("==", name)
        print(" ", [v for k, v in (p for p in pool if p) if k in ("int", "float", "long", "double") and v not in (0, 1)])
        print(" ", [v for k, v in (p for p in pool if p) if k == "utf8" and len(v) < 40 and not v.startswith("(") and not v.startswith("L") and "/" not in v][:80])
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
