"""Dump FromSoftware msg bundles (*.msgbnd.dcx, Elden Ring era) to JSONL, optionally paired with English FMG XML.

Read-only learning-corpus tool. DCX/KRAK is decompressed with the game's own
oo2core DLL (loaded read-only, never modified). BND4 and FMG v2 are parsed in
Python. English can come from Carian/Impaler-style dumps (*.fmg.xml with
<text id="...">...</text>).

Usage:
  python work/tools/er_msg_dump.py --msg <dir with *.msgbnd.dcx> --oodle "<game>/oo2core_6_win64.dll"
         [--en-xml <dir or zip with *.fmg.xml>]... --out pairs.jsonl
"""
import argparse
import ctypes
import json
import re
import struct
import sys
import zipfile
from html import unescape
from pathlib import Path

_oodle = None


def oodle_decompress(path_dll, comp, raw_size):
    global _oodle
    if _oodle is None:
        _oodle = ctypes.WinDLL(str(path_dll))
        _oodle.OodleLZ_Decompress.restype = ctypes.c_int64
        _oodle.OodleLZ_Decompress.argtypes = [ctypes.c_char_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int64,
                                              ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                                              ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.c_int64, ctypes.c_int]
    out = ctypes.create_string_buffer(raw_size)
    n = _oodle.OodleLZ_Decompress(comp, len(comp), out, raw_size, 0, 0, 0, None, 0, None, None, None, 0, 3)
    if n != raw_size:
        raise ValueError(f"oodle returned {n}, expected {raw_size}")
    return out.raw


def read_dcx(data, dll):
    if data[:4] != b"DCX\0":
        return data
    raw_size, comp_size = struct.unpack_from(">II", data, 0x1C)
    algo = data[0x28:0x2C]
    start = struct.unpack_from(">I", data, 0x14)[0] + 0x00
    # header layout: DCS at 0x18, DCP at 0x24, DCA at 0x44 (+8) -> data at 0x4C
    start = 0x4C
    comp = data[start:start + comp_size]
    if algo == b"KRAK":
        return oodle_decompress(dll, comp, raw_size)
    if algo == b"DFLT":
        import zlib
        return zlib.decompress(comp)
    raise ValueError(f"unsupported DCX algorithm {algo}")


def read_bnd4(data):
    if data[:4] != b"BND4":
        raise ValueError("not BND4")
    count = struct.unpack_from("<i", data, 0x0C)[0]
    hdr_size = struct.unpack_from("<q", data, 0x20)[0]
    unicode_names = data[0x30]
    files = []
    for i in range(count):
        p = 0x40 + i * hdr_size
        comp_size, size = struct.unpack_from("<qq", data, p + 8)
        off = struct.unpack_from("<I", data, p + 0x18)[0]
        name_off = struct.unpack_from("<I", data, p + 0x20)[0]
        if unicode_names:
            end = name_off
            while data[end:end + 2] != b"\0\0":
                end += 2
            name = data[name_off:end].decode("utf-16-le")
        else:
            name = data[name_off:data.index(b"\0", name_off)].decode("shift_jis", "replace")
        files.append((name.replace("\\", "/").split("/")[-1], data[off:off + size]))
    return files


def read_fmg(data):
    version = data[2]
    if version != 2:
        raise ValueError(f"FMG version {version} not handled")
    groups, nstr = struct.unpack_from("<ii", data, 0x0C)
    str_offs_off = struct.unpack_from("<q", data, 0x18)[0]
    out = {}
    for g in range(groups):
        idx, first, last = struct.unpack_from("<iii", data, 0x28 + g * 16)
        for k in range(last - first + 1):
            so = struct.unpack_from("<q", data, str_offs_off + (idx + k) * 8)[0]
            if so <= 0:
                continue
            end = so
            while data[end:end + 2] != b"\0\0":
                end += 2
            out[first + k] = data[so:end].decode("utf-16-le", "replace")
    return out


def load_en_xml(sources):
    en = {}
    pat = re.compile(r'<text id="(-?\d+)">(.*?)</text>', re.S)
    for src in sources:
        p = Path(src)
        items = []
        if p.suffix == ".zip":
            z = zipfile.ZipFile(p)
            items = [(n, z.read(n).decode("utf-8", "replace")) for n in z.namelist()
                     if n.endswith(".fmg.xml") and "/engUS/" in n.replace("\\", "/") or (n.endswith(".fmg.xml") and "JP" not in n and "engUS" not in n and "jp" not in n.lower())]
        else:
            items = [(str(f), f.read_text("utf-8", "replace")) for f in p.rglob("*.fmg.xml")]
        for name, txt in items:
            fmg = name.replace("\\", "/").split("/")[-1].replace(".xml", "")
            d = en.setdefault(fmg, {})
            for m in pat.finditer(txt):
                t = unescape(m.group(2))
                if t != "%null%":
                    d[int(m.group(1))] = t
    return en


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--msg", required=True)
    ap.add_argument("--oodle", required=True)
    ap.add_argument("--en-xml", action="append", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    en = load_en_xml(a.en_xml)
    n = paired = 0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for bnd in sorted(Path(a.msg).glob("*.msgbnd.dcx")):
            for name, blob in read_bnd4(read_dcx(bnd.read_bytes(), a.oodle)):
                table = read_fmg(blob)
                for sid, ar in sorted(table.items()):
                    e = en.get(name, {}).get(sid)
                    f.write(json.dumps({"bnd": bnd.name.split(".")[0], "file": name, "id": sid, "en": e, "ar": ar},
                                       ensure_ascii=False) + "\n")
                    n += 1
                    paired += e is not None
    print(json.dumps({"written": n, "paired_with_en": paired, "en_files": len(en), "out": a.out}))


if __name__ == "__main__":
    sys.exit(main())
