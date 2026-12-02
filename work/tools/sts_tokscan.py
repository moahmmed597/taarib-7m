# -*- coding: utf-8 -*-
"""List leaves whose game tokens (!x!, [x], NL count) differ from the English original.
usage: sts_tokscan.py --jar X --original Y [--out report.tsv]   (one line per mismatch: file path kind en ar)"""
import argparse, os, re, sys, zipfile, collections
sys.path.insert(0, os.path.dirname(__file__))
from sts_text import *
def sig(s):
    return (tuple(sorted(re.findall(r'!.!', s))), tuple(sorted(re.findall(r'\[[A-Za-z]\]', s))), len(re.findall(r'\bNL\b', s)))
ap = argparse.ArgumentParser(description=__doc__); ap.add_argument('--jar', required=True); ap.add_argument('--original', required=True); ap.add_argument('--out')
a = ap.parse_args(); sys.stdout.reconfigure(encoding='utf-8')
z = zipfile.ZipFile(a.jar); o = zipfile.ZipFile(a.original); rows = []; c = collections.Counter()
for n in sorted(x for x in o.namelist() if x.startswith('localization/eng/') and x.endswith('.json') and 'keywords' not in x):
    A = dict(leaves(load_jar_json(z, n))); O = dict(leaves(load_jar_json(o, n)))
    for p, ov in O.items():
        v = A.get(p)
        if v is None: continue
        lg = logical(v); s1, s2 = sig(ov), sig(lg)
        for i, k in enumerate(('var', 'icon', 'NL')):
            if s1[i] != s2[i]:
                rows.append((n.split('/')[-1], p, k, ov, lg)); c[n.split('/')[-1], k] += 1
for k, v in sorted(c.items()): print(k, v)
if a.out: open(a.out, 'w', encoding='utf-8').write('\n'.join('\t'.join(r) for r in rows) + '\n')
