# -*- coding: utf-8 -*-
"""Slay the Spire Arabic text helpers (visual <-> logical).

The shipped Arabic is stored visually: each ' NL '-separated line is shaped with
arabic_reshaper and reversed (bidi) so the LTR game renderer shows it correctly.
Game tokens (!D! !B! !M!, [R][G][B][E], #y #b #g #r #p colour prefixes, NL, ~, @)
stay forward; a colour prefix stays attached to the FRONT of its visual word.

  logical(visual)  -> readable logical Arabic (for review/translation)
  visual(logical)  -> string to store in the jar
Run `python work/tools/sts_text.py --selftest` to round-trip every current line.
"""
import argparse, json, re, sys, unicodedata, zipfile

ARABIC = re.compile('[؀-ۿﭐ-﻿]')
MIR = str.maketrans('()[]<>«»', ')(][><»«')
TOKEN = re.compile(r'^(?:!.!|\[[A-Za-z]\]|#[ybrgp]?\d+%?|[0-9]+%?|~|@|[A-Za-z0-9_!%+\-./*:]+)$')


def leaves(x, p=''):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v, p + '/' + k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from leaves(v, p + '/' + str(i))
    elif isinstance(x, str):
        yield p, x


def set_leaf(root, path, value):
    parts = path.split('/')[1:]
    cur = root
    for q in parts[:-1]:
        cur = cur[int(q)] if isinstance(cur, list) else cur[q]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def get_leaf(root, path):
    cur = root
    for q in path.split('/')[1:]:
        cur = cur[int(q)] if isinstance(cur, list) else cur[q]
    return cur


def _flip_latin(m):
    s = m.group(0)
    return s[::-1] if re.search('[A-Za-z0-9]', s) else s


CODE_PRE = re.compile(r'^(#[ybrgp])(.+)$')
CODE_SUF = re.compile(r'^(.+?)(#[ybrgp])$')


def _logical_word(w):
    if not re.search('[ﭐ-﻿]', w):
        return w
    code = ''
    m = CODE_PRE.match(w)
    mid = re.match(r'^([~@"«(\[]+)(#[ybrgp])(.+)$', w)
    if m:
        code, w = m.group(1), m.group(2)
    elif mid:
        code, w = mid.group(2), mid.group(1) + mid.group(3)
    else:
        m = CODE_SUF.match(w)
        if m:  # colour code displaced to the end by an old pass: repair on read
            w, code = m.group(1), m.group(2)
    r = unicodedata.normalize('NFKC', w[::-1].translate(MIR))
    r = re.sub(r'[A-Za-z0-9%!#*+.:,\-]{2,}', _flip_latin, r)
    return code + r


def _map_segments(text, fn):
    out, seg = [], []
    for w in text.split(' '):
        if w == 'NL':
            out.extend(fn(seg)); out.append('NL'); seg = []
        else:
            seg.append(w)
    out.extend(fn(seg))
    return ' '.join(out)


def _rev_runs(seg, wordfn, isar):
    """Reverse word order but keep runs of non-Arabic words (Latin phrases, tokens) in order."""
    runs, cur = [], []
    for w in seg:
        if isar(w):
            if cur: runs.append(cur); cur = []
            runs.append([w])
        else:
            cur.append(w)
    if cur: runs.append(cur)
    return [wordfn(w) for r in reversed(runs) for w in r]


def logical(v):
    return _map_segments(v, lambda seg: _rev_runs(seg, _logical_word, lambda w: bool(re.search('[ﭐ-﻿]', w))))


def misplaced_code(v):
    """True if a colour code sits after (not before) its Arabic word."""
    return any(CODE_SUF.match(w) or re.match(r'^[~@"«(\[]+#[ybrgp].', w) for w in v.split(' '))


_RESHAPER = None


def _reshape(word):
    global _RESHAPER
    if _RESHAPER is None:
        import arabic_reshaper
        _RESHAPER = arabic_reshaper.ArabicReshaper(configuration={'delete_harakat': False, 'support_ligatures': True})
    return _RESHAPER.reshape(word)


def _vis_word(w):
    """One space-free logical word -> visual word."""
    if not ARABIC.search(w):
        return w
    m = re.match(r'^(#[ybrgp])(.*)$', w)
    pre, rest = (m.group(1), m.group(2)) if m else ('', w)
    # split leading/trailing tokens glued to Arabic (e.g. !D!, [R], digits) is not expected; keep simple
    from bidi.algorithm import get_display
    return pre + get_display(_reshape(rest), base_dir='R')


def visual(lg):
    return _map_segments(lg, lambda seg: _rev_runs(seg, _vis_word, lambda w: bool(ARABIC.search(w))))


def load_jar_json(z, name):
    return json.loads(z.read(name).decode('utf-8-sig'))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--jar', default=None)
    ap.add_argument('--text', help='logical text -> print visual')
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    if a.text:
        print(visual(a.text))
    if a.selftest:
        z = zipfile.ZipFile(a.jar)
        ok = bad = mis = 0
        shown = 0
        for n in z.namelist():
            if n.startswith('localization/eng/') and n.endswith('.json'):
                for p, v in leaves(load_jar_json(z, n)):
                    if not re.search('[ﭐ-﻿]', v) or re.search('[A-Za-z]{3,}', re.sub(r'!.!|#.|\[.\]|NL', '', v)):
                        continue
                    if misplaced_code(v):
                        mis += 1
                    elif visual(logical(v)) == v:
                        ok += 1
                    else:
                        bad += 1
                        if shown < 15:
                            shown += 1; print(n, p, '\n  ', v, '\n  ', visual(logical(v)), '\n  ', logical(v))
        print('roundtrip ok', ok, 'bad', bad, 'misplaced_code', mis)
