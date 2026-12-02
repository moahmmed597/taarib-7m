"""Patch the shipped Alan Wake Remastered Arabic string table with corrected units.

Reads the shipped string_table_ar.bin, replaces only the keys listed in --ids with
the unit targets, processed by the same functions as the original build script
(D:\\AlanWake_Workspace\\awr\\build_awr_master_ar.py), and writes a new table.
Every other entry stays byte-identical.

usage: python work/tools/awr_patch_st.py --units units/alan_wake.jsonl \
           --ids IDS.txt --shipped string_table_ar.bin --out OUT.bin
"""
import argparse, json, os, re, struct, sys

sys.stdout.reconfigure(encoding='utf-8')
AWR = r'<workspace>\awr'
sys.path[:0] = [r'<workspace>\tools', AWR]
import build_awr_master_ar as M  # noqa: E402

GOAL_KEYS = set(M.GOAL_TRANSLATIONS)
CUTOUTS = {'cutout_alice', 'cutout_barry', 'cutout_odin', 'cutout_sarah', 'cutout_tor', 'cutout_weaver', 'dlc2_typewriter'}


def process(key, text):
    if key.startswith('NOTEBOOK\\'):
        return M.process_manuscript_page(key, text, max_width=44)
    if key in CUTOUTS:
        return M.process_cutout(text, max_width=42)
    if key in GOAL_KEYS:
        return M.process_goal_safe(text)
    return M.process_arabic_safe(M.enforce_maddah(text))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--units', required=True)
    ap.add_argument('--ids', required=True, help='file of unit ids (string_table:<key>), one per line')
    ap.add_argument('--shipped', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    ids = {l.strip() for l in open(a.ids, encoding='utf-8') if l.strip()}
    units = {}
    for l in open(a.units, encoding='utf-8'):
        u = json.loads(l)
        if u['id'] in ids:
            units[u['key']] = u
    missing = ids - {u['id'] for u in units.values()}
    assert not missing, f'ids not in units: {sorted(missing)[:5]}'
    items = M.parse_pristine_st(a.shipped)
    out, changed = [], 0
    for k, v in items:
        if k in units:
            u = units[k]
            assert u['status'] in ('proofread', 'integrated', 'tested'), (k, u['status'])
            nv = process(k, u['target'])
            changed += nv != v
            out.append((k, nv))
        else:
            out.append((k, v))
    data = M.encode_st(out)
    open(a.out, 'wb').write(data)
    # verify: reparse, same keys/order, only selected keys differ
    re_items = M.parse_pristine_st(a.out)
    assert [k for k, _ in re_items] == [k for k, _ in items]
    diff = [k for (k, v1), (_, v2) in zip(items, re_items) if v1 != v2]
    assert set(diff) <= set(units), 'unexpected key changed'
    print(f'entries={len(items)} selected={len(units)} changed={changed} out={a.out} bytes={len(data)}')


if __name__ == '__main__':
    main()
