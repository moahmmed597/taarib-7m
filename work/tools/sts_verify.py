# -*- coding: utf-8 -*-
"""Verify a built Slay the Spire jar.
usage: sts_verify.py --jar new.jar --current current.jar --original original.jar
Checks: every non-localization/eng/*.json entry byte-identical to --current; JSON valid; same leaf
paths as the original (keyword NAMES arrays may differ in length); token parity (!x! [x] NL ~ @ colour
codes) with the English for every leaf that changed; no colour code after its word; no leftover
English words; every character used exists in font/Kreon-Regular.ttf and Kreon-Bold.ttf inside the jar.
"""
import argparse, hashlib, io, json, os, re, sys, zipfile, collections
sys.path.insert(0, os.path.dirname(__file__))
from sts_text import *
sys.stdout.reconfigure(encoding='utf-8')
ALLOW = {'Slay', 'the', 'Spire', 'Mega', 'Crit', 'Steam', 'VSync', 'DEPRECATED', 'DEPERCATED', 'deprecated', 'ESC', 'macOS', 'Dock', 'Alt', 'Tab', 'JUST', 'FOR', 'DEVS', 'DONT', 'TRANSLATE',
         'MMMM', 'yyyy', 'HH', 'mm', 'ss', 'IN', 'SPIRE', 'Kakehashi', 'Games', 'Humble', 'Bundle', 'NL'}
TOK = [r'!.!', r'\[[A-Za-z]\]', r'\bNL\b', r'~', r'@', r'#[ybrgp]']
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--jar', required=True); ap.add_argument('--current', required=True); ap.add_argument('--original', required=True); ap.add_argument('--units'); ap.add_argument('--report')
    a = ap.parse_args()
    zn, zc, zo = (zipfile.ZipFile(x) for x in (a.jar, a.current, a.original))
    strict = set(); appr = set()
    if a.units:
        for l in open(a.units, encoding='utf-8'):
            u = json.loads(l)
            if u['reason'].startswith('translated') or u['reason'].startswith('approved'): strict.add(u['key'])
            if u['reason'].startswith('approved'): appr.add(u['key'])
    bad = collections.Counter(); msgs = []
    def err(k, m): bad[k] += 1; msgs.append(f'{k}: {m}')
    # 1 untouched entries
    ni, ci = zn.infolist(), zc.infolist()
    if [i.filename for i in ni] != [i.filename for i in ci]: err('entries', 'entry list differs')
    diff = []
    for x, y in zip(ni, ci):
        if x.filename.startswith('localization/eng/') and x.filename.endswith('.json'): continue
        if hashlib.sha256(zn.read(x)).digest() != hashlib.sha256(zc.read(y)).digest(): diff.append(x.filename)
    if diff: err('entries', f'non-localization entries changed: {diff[:5]}')
    print('entries:', len(ni), 'non-json entries changed:', len(diff))
    # 2 fonts
    from fontTools.ttLib import TTFont
    cmaps = [set(TTFont(io.BytesIO(zn.read(f'font/Kreon-{s}.ttf'))).getBestCmap()) for s in ('Regular', 'Bold')]
    used = collections.Counter(); changed = 0; leaves_n = 0
    for n in sorted(x for x in zo.namelist() if x.startswith('localization/eng/') and x.endswith('.json')):
        try: J = load_jar_json(zn, n)
        except Exception as e: err('json', f'{n} invalid {e}'); continue
        A = dict(leaves(J)); O = dict(leaves(load_jar_json(zo, n))); C = dict(leaves(load_jar_json(zc, n)))
        f = n.split('/')[-1]
        if f != 'keywords.json' and set(A) != set(O): err('paths', f'{f} leaf paths differ ({len(set(A) ^ set(O))})')
        leaves_n += len(A)
        for p, v in A.items():
            for ch in v: used[ch] += 1
            if v == C.get(p): continue
            changed += 1
            o = O.get(p)
            if o is None: continue
            lg = logical(v); key = f'{f}{p}'
            for t in TOK:
                if t == r'#[ybrgp]' and (f in ('cards.json',) or (f[:-5] + p) in appr): continue
                if len(re.findall(t, o)) != len(re.findall(t, lg)):
                    if (f[:-5] + p) in strict or len(re.findall(t, o)) == len(re.findall(t, logical(C.get(p, '')))):
                        err('tokens', f'{key} {t}: {o!r} -> {lg!r}'); break
            if misplaced_code(v): err('code', key)
            if re.search(r'#[ybrgp]\d?[\u0600-\u06ff]*\d', lg) and re.search('[\u0600-\u06ff]', lg) and re.search(r'#[ybrgp]\d+[\u0600-\u06ff]', lg): err('glued', key)
            if ARABIC.search(v) or re.search('[A-Za-z]{3,}', re.sub(r'!.!|#[ybrgp]|\[.\]|\bNL\b', '', o)):
                lat = [w for w in re.findall('[A-Za-z]{3,}', re.sub(r'!.!|#[ybrgp]|\[.\]|\bNL\b', '', v)) if w not in ALLOW]
                if lat and not (f == 'credits.json' and not p.endswith('/HEADER')): err('latin', f'{key} {lat}')
    missing = {ch for ch in used if ord(ch) > 0x7f and not all(ord(ch) in cm for cm in cmaps) and ch not in '\u200f\u200e\ufeff'}
    if missing: err('glyphs', 'missing in Kreon: ' + ' '.join(f'U+{ord(c):04X}' for c in sorted(missing)))
    print('leaves:', leaves_n, 'changed vs current:', changed)
    for m in msgs[:15]: print(' ', m)
    if a.report: open(a.report, 'w', encoding='utf-8').write(chr(10).join(msgs))
    print('RESULT', 'OK' if not bad else dict(bad)); sys.exit(1 if bad else 0)
main()
