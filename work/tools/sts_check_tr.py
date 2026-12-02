# -*- coding: utf-8 -*-
"""Check a translated shard against its input shard (Slay the Spire).

usage: sts_check_tr.py shards/<S>.tsv tr/<S>.tsv
Input  columns: file, path, english, flag, current   Output columns: file, path, arabic (logical).
Checks: same line count/order; no presentation forms; Arabic present; token parity
(!x! [x] NL ~ @ digits-with-colour); colour codes only as word prefixes (no trailing/lone/number-glued);
no leftover Latin words (except allowed names); fragments keep leading/trailing space when English has it.
"""
import re, sys, collections
sys.stdout.reconfigure(encoding='utf-8')
ALLOW = {'Slay', 'the', 'Spire', 'Mega', 'Crit', 'Steam', 'VSync', 'DEPRECATED', 'ESC', 'NL', 'MMMM', 'yyyy', 'HH', 'mm', 'ss', 'dd', 'MM',
         'Kickstarter', 'Twitter', 'Discord', 'Reddit', 'Beta', 'Unity', 'FPS', 'HP', 'OK'}
TOK = [r'!.!', r'\[[A-Za-z]\]', r'\bNL\b', r'~', r'@', r'\*', r'#[ybrgp]']

def toks(s):
    c = collections.Counter()
    for t in TOK:
        c[t] = len(re.findall(t, s))
    c['num'] = len(re.findall(r'(?<![A-Za-z])\d+', s))
    return c

def main():
    if len(sys.argv) < 3 or sys.argv[1] in ('-h', '--help'):
        print(__doc__); sys.exit(0)
    a, b = sys.argv[1:3]
    A = [l.rstrip('\n').split('\t') for l in open(a, encoding='utf-8') if l.strip()]
    B = [l.rstrip('\n').split('\t') for l in open(b, encoding='utf-8') if l.strip()]
    bad = 0
    def err(i, m):
        nonlocal bad; bad += 1; print(f'{i+1}: {A[i][1] if i < len(A) else "?"}: {m}')
    if len(A) != len(B): print(f'LINE COUNT {len(A)} vs {len(B)}')
    for i, (x, y) in enumerate(zip(A, B)):
        if len(y) != 3 or (x[0], x[1]) != (y[0], y[1]): err(i, 'columns/path mismatch'); continue
        en, ar = x[2], y[2]
        if re.search('[ﭐ-﻿]', ar): err(i, 'presentation forms'); continue
        keep = not re.search('[A-Za-z]{3,}', re.sub(r'!.!|#.|\[.\]|\bNL\b', '', en)) or en.strip() == ar.strip()
        if not re.search('[؀-ۿ]', ar) and en.strip() != ar.strip() and re.search('[A-Za-z]{3,}', re.sub(r'!.!|#.|\[.\]|\bNL\b', '', en)):
            err(i, 'no Arabic'); continue
        te, ta = toks(en), toks(ar)
        for k in te:
            if k == 'num': 
                if te[k] != ta[k]: err(i, f'numbers {te[k]} vs {ta[k]}')
            elif k == '#[ybrgp]':
                if te[k] != ta[k]: err(i, f'colour codes {te[k]} vs {ta[k]}')
            elif te[k] != ta[k]: err(i, f'token {k}: {te[k]} vs {ta[k]}')
        for w in ar.split(' '):
            if re.fullmatch(r'#[ybrgp]', w): err(i, 'lone colour code')
            elif re.search(r'[^\s]#[ybrgp]', w) and not re.search(r'^[~@*"«(\[]*#', w) and not re.search(r'#[ybrgp][~@]', w): err(i, f'code not at word start: {w}')
            elif re.search(r'#[ybrgp]\d', w) and re.search('[؀-ۿ]', w): err(i, f'number glued to Arabic: {w}')
        lat = [w for w in re.findall(r'[A-Za-z]{3,}', re.sub(r'!.!|#[ybrgp]|\[.\]|\bNL\b', '', ar)) if w not in ALLOW]
        if lat and not keep: err(i, f'Latin leftovers {lat}')
        if (en.startswith(' ') != ar.startswith(' ')) or (en.endswith(' ') != ar.endswith(' ')):
            if '/DESCRIPTIONS/' in x[1]: err(i, 'fragment leading/trailing space differs from English')
    print('OK' if not bad else f'{bad} problems')
    sys.exit(1 if bad else 0)
main()
