# -*- coding: utf-8 -*-
"""Rebuild the Alan Wake (2012) Arabic string table from the reviewed Remastered units.

5,538 of the 5,546 keys of AW2012 have the same English as Alan Wake Remastered, so the
reviewed AWR unit targets are re-shaped with the original AW2012 pipeline
(assemble_and_pack_final.process_arabic_safe; goals keep their `|`), with one fix:
Arabic sound descriptions inside < > are shaped like the rest (the old pattern protected
them unshaped, so they drew as separate letters). The 8 keys only AW2012 has keep their
value. Then repacks ep999-000-de with `rmdp pack --original` and proves only
locale/de/string_table.bin changed.

    python work/tools/aw12_rebuild_st.py --units <awr units.jsonl> --shipped-dir build/font_variants/aw2012/shipped --out DIR
Writes only under --out and a temp folder.
"""
import argparse, hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
sys.path[:0] = [r'<workspace>\tools', r'<workspace>\awr']
import assemble_and_pack_final as A  # noqa: E402
import build_awr_master_ar as M  # noqa: E402
NT = r'<tools>\northlighttools.exe'
NW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
A.TOKEN_PATTERN = re.compile(r'(\{@\w+\}|\n|<[a-zA-Z/][^>]*>|\{[a-zA-Z0-9_]+\}|%[0-9]*\$?[sdif]|\[[a-zA-Z0-9_\s]+\])')


def nt(*a):
    r = subprocess.run([NT, *a], capture_output=True, text=True, creationflags=NW)
    if r.returncode: raise SystemExit(f'nt {a[:2]} failed {r.stderr}')


def tree(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(d).rglob('*') if p.is_file()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--units', required=True); ap.add_argument('--shipped-dir', required=True, type=Path); ap.add_argument('--out', required=True, type=Path)
    a = ap.parse_args()
    U = {json.loads(l)['key']: json.loads(l) for l in open(a.units, encoding='utf-8')}
    a.out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='aw12_'))
    try:
        src = tmp / 'src'; nt('rmdp', 'extract', str(a.shipped_dir / 'ep999-000-de.bin'), str(src))
        st = src / 'locale' / 'de' / 'string_table.bin'
        items = M.parse_pristine_st(str(st)); out = []; n = 0
        for k, v in items:
            u = U.get(k)
            if u and (u.get('target') or '').strip():
                t = u['target']
                nv = A.process_goal_safe(t) if 'Goal' in k else A.process_arabic_safe(t)
                n += nv != v; v = nv
            out.append((k, v))
        left = [k for k, v in out if re.search(r'<distorted>|<[a-z][a-z ,]+>', v)]
        print('rewritten', n, 'raw english tags left', left)
        blob = M.encode_st(out); (a.out / 'string_table.bin').write_bytes(blob)
        before = tree(src); st.write_bytes(blob)
        ob = a.out / 'ep999-000-de.bin'
        nt('rmdp', 'pack', '--original', str(a.shipped_dir / 'ep999-000-de.bin'), str(src), str(ob))
        chk = tmp / 'chk'; nt('rmdp', 'extract', str(ob), str(chk)); after = tree(chk)
        diff = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        assert diff == ['locale/de/string_table.bin'], diff
        print('OK only string_table.bin differs')
        for f in a.shipped_dir.glob('ep999-00[1-4]-de.*'): shutil.copy2(f, a.out / f.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

main()
