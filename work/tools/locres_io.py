"""Read and write Unreal LocRes v3 files (Frostpunk 2, UE5) without changing keys.

The key section (namespaces, keys, key hashes, source-string hashes) is copied
byte for byte; only the localized-string table at the end is rebuilt, so the
game keeps resolving every key exactly as before.

Usage:
    python work/tools/locres_io.py info  <Game.locres>
    python work/tools/locres_io.py dump  <Game.locres> --out strings.jsonl
    python work/tools/locres_io.py roundtrip <Game.locres>   # rebuild unchanged, compare bytes
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

MAGIC = bytes.fromhex("0E147475674A03FC4A15909DC3377F1B")


def _read_fstring(b: bytes, o: int) -> tuple[str, int]:
    n = struct.unpack_from("<i", b, o)[0]
    o += 4
    if n == 0:
        return "", o
    if n < 0:
        n = -n
        return b[o:o + 2 * n].decode("utf-16-le")[:-1], o + 2 * n
    return b[o:o + n].decode("latin-1")[:-1], o + n


def _write_fstring(s: str) -> bytes:
    if s == "":
        return struct.pack("<i", 0)
    if all(ord(c) < 128 for c in s):
        raw = s.encode("latin-1") + b"\0"
        return struct.pack("<i", len(raw)) + raw
    raw = s.encode("utf-16-le") + b"\0\0"
    return struct.pack("<i", -(len(raw) // 2)) + raw


class LocRes:
    def __init__(self, data: bytes):
        if data[:16] != MAGIC:
            raise ValueError("not a LocRes file (magic mismatch)")
        self.version = data[16]
        if self.version != 3:
            raise ValueError(f"unsupported LocRes version {self.version}; this tool is proven on v3 only")
        self.str_offset = struct.unpack_from("<q", data, 17)[0]
        self.key_section = data[25:self.str_offset]  # entries count + namespaces/keys, verbatim
        o = self.str_offset
        count = struct.unpack_from("<i", data, o)[0]
        o += 4
        self.strings: list[str] = []
        self.refcounts: list[int] = []
        for _ in range(count):
            s, o = _read_fstring(data, o)
            self.strings.append(s)
            self.refcounts.append(struct.unpack_from("<i", data, o)[0])
            o += 4
        if o != len(data):
            raise ValueError(f"trailing bytes after string table: {len(data) - o}")
        self.entries = self._parse_keys()

    def _parse_keys(self) -> list[tuple[str, str, int, int]]:
        b = self.key_section
        o = 4  # entries count
        nns = struct.unpack_from("<I", b, o)[0]
        o += 4
        out = []
        for _ in range(nns):
            o += 4
            ns, o = _read_fstring(b, o)
            nk = struct.unpack_from("<I", b, o)[0]
            o += 4
            for _ in range(nk):
                o += 4
                key, o = _read_fstring(b, o)
                src_hash, idx = struct.unpack_from("<Ii", b, o)
                o += 8
                out.append((ns, key, src_hash, idx))
        return out

    def text(self, idx: int) -> str:
        return self.strings[idx]

    def to_bytes(self) -> bytes:
        head = bytearray(MAGIC + bytes([self.version]) + struct.pack("<q", self.str_offset) + self.key_section)
        assert len(head) == self.str_offset
        body = bytearray(struct.pack("<i", len(self.strings)))
        for s, rc in zip(self.strings, self.refcounts):
            body += _write_fstring(s) + struct.pack("<i", rc)
        return bytes(head + body)


def load(path: str | Path) -> LocRes:
    return LocRes(Path(path).read_bytes())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("info", "dump", "roundtrip"):
        p = sub.add_parser(name)
        p.add_argument("locres")
        if name == "dump":
            p.add_argument("--out", required=True)
    a = ap.parse_args()
    lr = load(a.locres)
    if a.cmd == "info":
        print(f"version={lr.version} entries={len(lr.entries)} unique_strings={len(lr.strings)}")
    elif a.cmd == "dump":
        with open(a.out, "w", encoding="utf-8") as f:
            for ns, key, h, idx in lr.entries:
                f.write(json.dumps({"ns": ns, "key": key, "src_hash": h, "idx": idx, "text": lr.text(idx)}, ensure_ascii=False) + "\n")
        print(f"wrote {len(lr.entries)} entries to {a.out}")
    else:
        same = lr.to_bytes() == Path(a.locres).read_bytes()
        print("ROUNDTRIP", "IDENTICAL" if same else "DIFFERENT")
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
