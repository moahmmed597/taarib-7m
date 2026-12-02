# -*- coding: utf-8 -*-
"""Prepare Slay the Spire translation work lists.

Reads the current jar and the English original, classifies every leaf of
localization/eng/*.json and writes, under --out:
  todo/<file>.tsv   path<TAB>english<TAB>flag<TAB>current_logical   (needs translation or repair)
  terms_ref.tsv     english<TAB>arabic  for existing good NAME leaves + keyword names
  state.json        counts
Flags: untrans (no Arabic), mixed (Arabic + leftover English), glued (colour code or
number glued to an Arabic word), misplaced (colour code after its word; auto-repairable).
"""
import argparse, json, os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(__file__))
from sts_text import *

STRIP = lambda v: re.sub(r'!.!|#.|\[.\]|\bNL\b|~|@', '', v)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--current', required=True)
    ap.add_argument('--original', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    z = zipfile.ZipFile(a.current); o = zipfile.ZipFile(a.original)
    os.makedirs(a.out + '/todo', exist_ok=True)
    terms, counts = [], {}
    for n in sorted(x for x in o.namelist() if x.startswith('localization/eng/') and x.endswith('.json')):
        f = n.split('/')[-1]
        A = dict(leaves(load_jar_json(z, n))); O = dict(leaves(load_jar_json(o, n)))
        rows = []
        for k, ov in O.items():
            v = A.get(k, ov)
            eng = len(re.findall('[A-Za-z]{3,}', STRIP(ov))) > 0
            if f == 'credits.json':
                flag = 'credits' if eng else None
            elif not eng:
                flag = None
            elif not ARABIC.search(v): flag = 'untrans'
            elif re.search('[A-Za-z]{3,}', STRIP(v)): flag = 'mixed'
            elif any(ARABIC.search(w) and re.search(r'\d', w) for w in v.split(' ')): flag = 'glued'
            elif misplaced_code(v): flag = 'misplaced'
            else: flag = None
            if flag:
                rows.append((k, ov, flag, logical(v) if ARABIC.search(v) else ''))
            elif k.endswith('/NAME') and ARABIC.search(v) and f in ('cards.json','relics.json','powers.json','potions.json','monsters.json','orbs.json','stances.json'):
                terms.append((f.replace('.json','') + ':' + ov, logical(v)))
        counts[f] = {fl: sum(1 for r in rows if r[2] == fl) for fl in set(r[2] for r in rows)}
        with open(f'{a.out}/todo/{f[:-5]}.tsv', 'w', encoding='utf-8') as fh:
            for r in rows:
                fh.write('\t'.join(x.replace('\t', ' ').replace('\n', '\n') for x in r) + '\n')
    kw = load_jar_json(z, 'localization/eng/keywords.json')['Game Dictionary']
    kwo = load_jar_json(o, 'localization/eng/keywords.json')['Game Dictionary']
    for k, v in kw.items():
        if isinstance(v, dict) and 'NAMES' in v:
            terms.append(('keyword:' + k + ' (' + '/'.join(kwo[k]['NAMES']) + ')', ' / '.join(logical(x) for x in v['NAMES'])))
    with open(a.out + '/terms_ref.tsv', 'w', encoding='utf-8') as fh:
        for e, ar in terms: fh.write(e + '\t' + ar + '\n')
    json.dump(counts, open(a.out + '/state.json', 'w'), indent=1)
    print(json.dumps(counts, indent=1))

if __name__ == '__main__':
    main()
