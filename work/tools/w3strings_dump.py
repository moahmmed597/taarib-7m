"""Read Witcher 3 .w3strings files and write aligned language pairs as JSONL.

Read-only learning-corpus tool (user decision 2026-12-02): it never writes to the
game folder. Independent Python implementation of the publicly documented
w3strings layout (magic RTSW, version, 6-bit VLQ counts, per-language XOR key).

Usage:
  python work/tools/w3strings_dump.py --src "<game>/content/content0" --langs en,ar --out <file.jsonl>
"""
import argparse
import json
import struct
import sys
import unicodedata
from pathlib import Path

# language key (key1<<16 | key2) -> id/string magic
MAGIC_BY_KEY = {
    0x00000000: 0x00000000,  # ar, br, esMX, kr, tr (not scrambled)
    0x83496237: 0x73946816,  # pl
    0x43975139: 0x79321793,  # en
    0x75886138: 0x42791159,  # de
    0x45931894: 0x12375973,  # it
    0x23863176: 0x75921975,  # fr
    0x24987354: 0x21793217,  # cz
    0x18796651: 0x42387566,  # es
    0x18632176: 0x16875467,  # zh
    0x63481486: 0x42386347,  # ru
    0x42378932: 0x67823218,  # hu
    0x54834893: 0x59825646,  # jp
}


# the renderer draws some Arabic letters with Persian presentation forms
FARSI_TO_ARABIC = str.maketrans({"ی": "ي", "ھ": "ه", "ک": "ك", "ہ": "ه"})


def read_bit6(data, pos):
    result, shift, i = 0, 0, 1
    while True:
        b = data[pos]
        pos += 1
        s, mask = 6, 0xFF
        if b > 127:
            mask, s = 127, 7
        elif b > 63 and i == 1:
            mask = 63
        result |= (b & mask) << shift
        shift += s
        if b < 64 or (i >= 3 and b < 128):
            return result, pos
        i += 1


def read_w3strings(path):
    data = Path(path).read_bytes()
    if data[:4] != b"RTSW":
        raise ValueError(f"{path}: not a w3strings file")
    key1 = struct.unpack_from("<H", data, 8)[0]
    key2 = struct.unpack_from("<H", data, len(data) - 2)[0]
    key = (key1 << 16) | key2
    if key not in MAGIC_BY_KEY:
        raise ValueError(f"{path}: unknown language key {key:#010x}")
    magic = MAGIC_BY_KEY[key]
    pos = 10
    n1, pos = read_bit6(data, pos)
    entries = []
    for _ in range(n1):
        sid, off, ln = struct.unpack_from("<III", data, pos)
        pos += 12
        entries.append((sid ^ magic, off, ln))
    n2, pos = read_bit6(data, pos)
    keys = {}
    for _ in range(n2):
        khash, sid = struct.unpack_from("<II", data, pos)
        pos += 8
        keys[sid ^ magic] = khash
    _, pos = read_bit6(data, pos)
    start = pos
    init = (magic >> 8) & 0xFFFF
    out = {}
    version = struct.unpack_from("<I", data, 4)[0]
    if version >= 164:  # Next-Gen: byte offsets, UTF-8, per-byte XOR
        for sid, off, ln in entries:
            p = start + off
            k = init
            buf = bytearray(data[p:p + ln])
            for i in range(ln):
                buf[i] ^= ((ln + 1) * k) & 0xFF
                k = ((k << 1) | (k >> 15)) & 0xFFFF
            out[sid] = buf.decode("utf-8", "replace")
        return out, keys
    for sid, off, ln in entries:
        p = start + off * 2
        k = init
        chars = []
        for _ in range(ln):
            v = data[p] | (data[p + 1] << 8)
            p += 2
            ck = ((ln + 1) * k) & 0xFFFF
            chars.append(v ^ ck)
            k = ((k << 1) | (k >> 15)) & 0xFFFF
        out[sid] = struct.pack(f"<{len(chars)}H", *chars).decode("utf-16-le", "replace")
    return out, keys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="folder with <lang>.w3strings files")
    ap.add_argument("--langs", default="en,ar", help="comma list; first is the source language")
    ap.add_argument("--out", required=True, help="output JSONL (one record per string id)")
    a = ap.parse_args()
    langs = a.langs.split(",")
    tables, keyhash = {}, {}
    for lg in langs:
        tables[lg], kh = read_w3strings(Path(a.src) / f"{lg}.w3strings")
        keyhash.update(kh)
    src = tables[langs[0]]
    n = 0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for sid in sorted(src):
            rec = {"id": sid}
            if sid in keyhash:
                rec["keyhash"] = keyhash[sid]
            for lg in langs:
                t = tables[lg].get(sid)
                if t is not None and lg == "ar":
                    # game stores pre-shaped presentation forms; keep logical letters
                    t = unicodedata.normalize("NFKC", t).translate(FARSI_TO_ARABIC)
                rec[lg] = t
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    print(json.dumps({"written": n, **{lg: len(t) for lg, t in tables.items()}, "out": a.out}))


if __name__ == "__main__":
    sys.exit(main())
