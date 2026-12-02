# -*- coding: utf-8 -*-
"""Build the completed Slay the Spire Arabic jar.

Inputs : --current  jar with the existing Arabic (visual form)
         --original English reference jar (never modified)
         --tr       folder of tr/*.tsv (file<TAB>path<TAB>logical Arabic) from translators + credits
         --todo     folder of todo/*.tsv from sts_prepare.py (to find auto-repairable 'misplaced' rows)
         --samples  python file with STS=[(file,path,proposed_or_None,reason)] approved by the user (applied last)
NOTE   : step 5 swaps two-part number slots; it is NOT idempotent, so --current must be the unswapped baseline
         (build/font_variants/sts/baseline_unswapped/desktop-1.0.jar), never an already built output.
Output : --out jar (current jar with only localization/eng/*.json replaced), --units units.jsonl
Each changed leaf is stored as visual(logical) (see sts_text.py); tokens/colour codes untouched.
"""
import argparse, glob, importlib.util, io, json, os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(__file__))
from sts_text import *

EXTRA_KEYWORD_NAMES = {  # one-word matchers (shown visual); first item is the tooltip title
    'INTANGIBLE': ['لامادية', 'اللامادية', 'لامادي'],
}

def put(root, path, val):
    parts = path.split('/')[1:]; cur = root
    for q in parts[:-1]:
        cur = cur[int(q)] if isinstance(cur, list) else cur[q]
    last = parts[-1]
    if isinstance(cur, list):
        i = int(last)
        while len(cur) <= i: cur.append('')
        cur[i] = val
    else: cur[last] = val

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--current', required=True); ap.add_argument('--original', required=True)
    ap.add_argument('--tr', required=True); ap.add_argument('--todo', required=True)
    ap.add_argument('--samples'); ap.add_argument('--slot', help='language folder (e.g. ind) that receives the Arabic JSON while eng/ is restored to the original English'); ap.add_argument('--no-number-swap', dest='no_number_swap', action='store_true'); ap.add_argument('--out', required=True); ap.add_argument('--units', required=True)
    a = ap.parse_args(); sys.stdout.reconfigure(encoding='utf-8')
    zc = zipfile.ZipFile(a.current); zo = zipfile.ZipFile(a.original)
    new = {}; orig = {}; cur = {}
    for n in zc.namelist():
        if n.startswith('localization/eng/') and n.endswith('.json'):
            cur[n] = load_jar_json(zc, n); orig[n] = load_jar_json(zo, n); new[n] = json.loads(json.dumps(cur[n]))
    units = []
    def setv(f, path, logical_new, reason, vis=None):
        n = f'localization/eng/{f}.json'
        try: old = get_leaf(cur[n], path)
        except Exception: old = ''
        try: src = get_leaf(orig[n], path)
        except Exception: src = ''
        v = vis if vis is not None else visual(logical_new)
        put(new[n], path, v)
        if v != old:
            units.append({'key': f'{f}{path}', 'source': src, 'old': logical(old) if old else '', 'new': logical_new, 'reason': reason})
    # 1 translated shards
    for fp in sorted(glob.glob(a.tr + '/*.tsv')):
        for l in open(fp, encoding='utf-8'):
            if not l.strip(): continue
            f, p, ar = l.rstrip('\n').split('\t')
            if f == 'credits' and not p.endswith('/HEADER'): continue
            if ar == '=KEEP': continue
            setv(f, p, ar, 'translated' if f != 'credits' else 'credits header')
    # credits names: restore the English original (names stay as they are)
    n = 'localization/eng/credits.json'
    for p, v in leaves(orig[n]):
        if not p.endswith('/HEADER'): put(new[n], p, v)
    keep = set()
    for fp in glob.glob(a.tr + '/*.tsv'):
        for l in open(fp, encoding='utf-8'):
            c = l.rstrip(chr(10)).split(chr(9))
            if len(c) == 3 and c[2] == '=KEEP': keep.add((c[0], c[1]))
    # 2 auto repair of misplaced colour codes
    for fp in glob.glob(a.todo + '/*.tsv'):
        f = os.path.basename(fp)[:-4]
        for l in open(fp, encoding='utf-8'):
            c = l.rstrip('\n').split('\t')
            if len(c) >= 4 and c[2] == 'misplaced':
                nn = f'localization/eng/{f}.json'
                if get_leaf(new[nn], c[0]) != get_leaf(cur[nn], c[0]) or (f, c[0]) in keep: continue  # already rewritten or kept
                lg = logical(get_leaf(cur[nn], c[0]))
                setv(f, c[0], lg, 'colour code moved to the front of its word')
    # 3 keyword matchers
    kw = new['localization/eng/keywords.json']['Game Dictionary']
    for k, names in EXTRA_KEYWORD_NAMES.items():
        old = [logical(x) for x in kw[k]['NAMES']]
        kw[k]['NAMES'] = [visual(x) for x in names]
        units.append({'key': f'keywords/Game Dictionary/{k}/NAMES', 'source': '', 'old': ' / '.join(old), 'new': ' / '.join(names), 'reason': 'one-word keyword'})
    # 4 approved samples (verbatim)
    if a.samples:
        sp = importlib.util.spec_from_file_location('samples', a.samples); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
        for f, p, prop, why in m.STS:
            if prop is None or f == 'credits.json' or not p.startswith('/'): continue
            setv(f[:-5], p, prop, 'approved by user: ' + why)
    # 5 number slots: the game prints DESCRIPTIONS[0] + number + DESCRIPTIONS[1] left to right, but every
    # stored part is visually reversed, so the sentence would read tail-number-head. Swap the two parts
    # (tail first, then the number, then the head) so Arabic reads head-number-tail.
    skipped = []
    for n in sorted(new):
        for k, v in list(new[n].items()) if isinstance(new[n], dict) else []:
            if not isinstance(v, dict): continue
            for fld in ('DESCRIPTIONS', 'DESCRIPTION'):
                pa, o = v.get(fld), orig[n].get(k, {}).get(fld) if isinstance(orig[n].get(k), dict) else None
                if not (isinstance(pa, list) and isinstance(o, list) and len(pa) == 2 == len(o)): continue
                if not o[0].rstrip().endswith('#b') or o[1].rstrip().endswith('#b'): continue
                if not any(ARABIC.search(x) for x in pa): continue
                fix = lambda t: re.sub(r'(#[ybrgp])([.,!:؟،]+)(\S+)', lambda m: m.group(1) + m.group(3) + m.group(2), t)  # colour code glued before the punctuation of an old pass
                H, T = fix(logical(pa[0]).strip()), fix(logical(pa[1]).strip())
                m = re.match(r'^(.*?)\s*#b(\S*)$', H, re.S)
                if a.no_number_swap or not m or re.search(r'#[ybrgp][^\w\s]', H + ' ' + T):
                    skipped.append((n, k)); continue
                Hrest, frag = m.group(1).strip(), m.group(2)  # frag: word piece glued to the number (e.g. the prefix of "3")
                v[fld] = [visual(T) + ' #b', (visual(frag) if frag else '') + ' ' + visual(Hrest)]
                units.append({'key': f"{n[17:-5]}/{k}/{fld}", 'source': ' | '.join(o), 'old': pa and (H + ' | ' + T), 'new': 'tail, number, head order', 'reason': 'number slot order (RTL)'})
    if skipped: print('number slot skipped (inspect):', skipped)
    # 6 manual layout fixes from in-game photos (2026-11-13)
    def lget(n, path):
        try: return get_leaf(new[n], path)
        except Exception: return None
    def lset(n, path, logical_text, why):
        old = lget(n, path)
        if old is None: return
        nv = visual(logical_text)
        if nv != old:
            put(new[n], path, nv)
            units.append({'key': f"{n[17:-5]}{path}", 'source': '', 'old': logical(old), 'new': logical_text, 'reason': why})
    gold = lget('localization/eng/tutorials.json', '/Top Panel Tips/LABEL/4')  # English title "Money Pouch"
    if gold is not None and 'كيس' in logical(gold): lset('localization/eng/tutorials.json', '/Top Panel Tips/LABEL/4', 'ذهب', 'gold tooltip title matches the term used everywhere')
    # "Tip:" header is joined in front of the tip text by the game, so on screen it landed after the text (RTL).
    # Put the header inside the texts it is joined with and blank the joining part.
    nu, nt = 'localization/eng/ui.json', 'localization/eng/tutorials.json'
    if lget(nu, '/CombatRewardScreen/TEXT/12') and 'تلميح' in logical(lget(nu, '/CombatRewardScreen/TEXT/12')):
        for p_, v_ in list(leaves(new[nt])):
            if p_.startswith('/Random Tips/TEXT/') and ARABIC.search(v_) and not logical(v_).startswith('تلميح:'):
                lset(nt, p_, 'تلميح: ' + logical(v_), 'tip header moved into the tip text')
        lset(nu, '/CombatRewardScreen/TEXT/12', '', 'tip header moved into the tip text')
    if lget(nt, '/FTUE Tips/LABEL/0') and 'تلميح' in logical(lget(nt, '/FTUE Tips/LABEL/0')):
        for p_, v_ in list(leaves(new[nt])):
            if p_.endswith('/LABEL/0') and not p_.startswith('/FTUE Tips') and ARABIC.search(v_) and not logical(v_).startswith('تلميح:'):
                lset(nt, p_, 'تلميح: ' + logical(v_), 'tip header moved into the tip label')
        lset(nt, '/FTUE Tips/LABEL/0', '', 'tip header moved into the tip label')
    # reward lines: the amount is printed first, then this text; "label: amount" reads right in Arabic
    for p_ in ('/RewardItem/TEXT/1',):
        v_ = lget(nu, p_)
        if v_ and logical(v_).strip() == 'ذهب': lset(nu, p_, ' ذهب:', 'label before the amount (RTL)')
    # 7 missing colour codes, then pre-wrap lines that the game would otherwise wrap in reverse order
    import sts_layout as L
    terms = L.build_terms(load_jar_json(zo, 'localization/eng/keywords.json')['Game Dictionary'], new['localization/eng/keywords.json']['Game Dictionary'],
                          orig['localization/eng/powers.json'], new['localization/eng/powers.json'])
    ncol = nwrap = 0
    CTX = [('cards', lambda p_: p_.endswith('/DESCRIPTION') or p_.endswith('/UPGRADE_DESCRIPTION'), 237 * .96, 24, 'NL')]
    for f_ in ('powers', 'relics', 'potions', 'blights', 'orbs', 'stances', 'keywords'):
        CTX.append((f_, lambda p_: (p_.endswith('/DESCRIPTION') or '/DESCRIPTIONS/' in p_), 280 * .96, 22, 'NL'))
    CTX.append(('tutorials', lambda p_: p_.startswith('/Top Panel Tips/TEXT/'), 280 * .96, 22, 'NL'))
    CTX.append(('ui', lambda p_: p_.startswith('/MenuPanels/TEXT/'), 280 * .96, 26, '\n'))
    for f_, test, bud, size, nlmode in CTX:
        n = f'localization/eng/{f_}.json'
        if n not in new: continue
        for p_, v_ in list(leaves(new[n])):
            if not ARABIC.search(v_): continue
            try: ev = get_leaf(orig[n], p_)
            except Exception: continue
            multi = re.search(r'/(DESCRIPTIONS)/\d+$', p_) and len(get_leaf(orig[n], p_.rsplit('/', 1)[0])) > 1
            if not multi:
                nv = L.add_codes(ev, v_, terms) if f_ != 'ui' else None
                if nv: put(new[n], p_, nv); v_ = nv; ncol += 1; units.append({'key': f'{f_}{p_}', 'source': ev, 'old': '', 'new': logical(nv), 'reason': 'colour code added'})
            if multi or not test(p_): continue
            nv = L.prewrap(v_, bud, size, nlmode)
            if nv: put(new[n], p_, nv); nwrap += 1; units.append({'key': f'{f_}{p_}', 'source': ev, 'old': logical(v_), 'new': logical(nv).replace(' NL ', ' | '), 'reason': 'pre-wrapped (line order)'})
    print('colour codes added:', ncol, 'pre-wrapped leaves:', nwrap)
    # write jar: copy every entry unchanged except changed json
    changed = {n: (json.dumps(new[n], ensure_ascii=False, indent=2) + '\n').encode('utf-8') for n in new if new[n] != cur[n]}
    with zipfile.ZipFile(a.out, 'w') as zout:
        for info in zc.infolist():
            data = changed[info.filename] if info.filename in changed else zc.read(info)
            if a.slot and info.filename.endswith('.json'):
                # Arabic goes into localization/<slot>/, English stays the untouched original in eng/
                if info.filename.startswith('localization/eng/'):
                    data = zo.read(info.filename)
                elif info.filename.startswith(f'localization/{a.slot}/'):
                    en = 'localization/eng/' + info.filename.split('/', 2)[2]
                    data = changed[en] if en in changed else zc.read(en)
            zi = zipfile.ZipInfo(info.filename, info.date_time); zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr; zi.create_system = info.create_system
            zout.writestr(zi, data)
    with open(a.units, 'w', encoding='utf-8') as fh:
        for u in units: fh.write(json.dumps(u, ensure_ascii=False) + '\n')
    print('changed json files:', sorted(changed), 'units:', len(units))

if __name__ == '__main__':
    main()
