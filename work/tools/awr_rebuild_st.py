# -*- coding: utf-8 -*-
"""Rebuild Alan Wake Remastered Arabic packages from corrected units.

Takes the shipped (F-003) packages, regenerates only the string-table values whose
unit target changed (compared with --baseline units), with the same layout rules as
F-003 (awr_f003_layout.py): shaped + reordered per visual line, wrapped by real glyph
width of customer_facing (subtitles), notebook pages via awr_manuscript_layout,
goals single-line, cutouts via process_cutout, newlines written as the two
characters backslash+n. Every other key keeps its exact value. Then it repacks both
ep999-000-de and ep999-000-en with `rmdp pack --original` and proves that only
locale/*/string_table.bin changed, and that every character used exists in the
package fonts.

    python work/tools/awr_rebuild_st.py --units archive/.../units/alan_wake.jsonl \
        --baseline BASE.jsonl --shipped-dir build/font_variants/awr/shipped --out DIR

Writes only under --out and a temp folder. Never touches the game folder.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[2]
ARCH_TOOLS = ROOT / 'archive' / 'alan-wake-remastered-2026-11-07' / 'work' / 'tools'
sys.path[:0] = [str(ARCH_TOOLS)]
import awr_manuscript_layout as L  # noqa: E402

NT = r'<tools>\northlighttools.exe'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
ESC = '\\n'
CUTOUTS = {'cutout_alice', 'cutout_barry', 'cutout_odin', 'cutout_sarah', 'cutout_tor', 'cutout_weaver', 'dlc2_typewriter'}
PKGS = ('ep999-000-de', 'ep999-000-en')


def nt(*args):
    r = subprocess.run([NT, *args], capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode:
        raise SystemExit(f'northlighttools {args[:2]} failed:\n{r.stdout}\n{r.stderr}')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tree(d):
    d = Path(d)
    return {p.relative_to(d).as_posix(): sha(p) for p in d.rglob('*') if p.is_file()}


def font_info(binfnt):
    data, _, tmp = L.font_metrics(str(binfnt))
    shutil.rmtree(tmp, ignore_errors=True)
    return {g['unicode']: g['advance'] for g in data['glyphs'] if 'unicode' in g}


def load_units(p):
    return {json.loads(l)['key']: json.loads(l) for l in open(p, encoding='utf-8')}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--units', required=True, type=Path)
    ap.add_argument('--baseline', required=True, type=Path, help='units the shipped table was built from')
    ap.add_argument('--shipped-dir', required=True, type=Path, help='folder with ep999-000-de/en .bin/.rmdp')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--sub-w', type=float, default=60.0)
    ap.add_argument('--nb-w', type=float, default=36.0)
    a = ap.parse_args()

    M = L.load_build_module()
    NUMRANGE = r'|\d+(?:[-–/:.,]\d+)+'
    M.TOKEN_PATTERN = re.compile(M.TOKEN_PATTERN.pattern[:-1] + NUMRANGE + ')')
    from bidi.algorithm import get_display as _gd
    M.get_display = lambda s, **kw: _gd(s, base_dir='R')
    reshape, get_display = L.shaper()
    L.MAX_W = a.nb_w
    goals = set(M.GOAL_TRANSLATIONS)

    new, base = load_units(a.units), load_units(a.baseline)
    changed = sorted(k for k in new if new[k].get('target') != base.get(k, {}).get('target'))
    print(f'changed units: {len(changed)}')

    a.out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='awr_rb_'))
    try:
        src = {p: tmp / ('src_' + p) for p in PKGS}
        for p in PKGS:
            nt('rmdp', 'extract', str(a.shipped_dir / (p + '.bin')), str(src[p]))
        de_root = src['ep999-000-de']
        st_path = de_root / 'locale' / 'de' / 'string_table.bin'
        cf = font_info(de_root / 'fonts' / 'locale' / 'de' / 'customer_facing.binfnt')
        tw = font_info(de_root / 'fonts' / 'locale' / 'de' / 'customer_facing_typewriter.binfnt')
        wcf = lambda s: sum(cf.get(ord(c), 1.0) for c in s)

        def sub(text):
            text = M.enforce_maddah(text.replace(ESC, '\n'))
            lines = []
            for para in text.split('\n'):
                para = para.strip()
                if not para:
                    lines.append(''); continue
                cur = []
                for word in para.split():
                    cand = cur + [word]
                    if cur and wcf(M.process_single_line_safe(' '.join(cand))) > a.sub_w:
                        lines.append(M.process_single_line_safe(' '.join(cur))); cur = [word]
                    else:
                        cur = cand
                lines.append(M.process_single_line_safe(' '.join(cur)))
            return '\n'.join(lines)

        items = L.parse_st(str(st_path))
        keys = {k for k, _ in items}
        missing = [k for k in changed if k not in keys]
        assert not missing, f'units not in table: {missing[:5]}'
        out, nchg, glyph_gaps = [], 0, {}
        for k, v in items:
            if k not in changed:
                out.append((k, v)); continue
            t = new[k]['target']
            if not t.strip():
                nv = ''
            elif k.startswith('NOTEBOOK\\'):
                nv = L.layout_page(t, reshape, get_display, tw, M.enforce_maddah)
            elif k in CUTOUTS:
                nv = M.process_cutout(t, max_width=42)
            elif k in goals or 'Goal' in k:
                nv = M.process_goal_safe(M.enforce_maddah(t))
            else:
                nv = sub(t)
            nv = nv.replace('\n', ESC)
            fnt = tw if k.startswith('NOTEBOOK\\') else cf
            for ch in set(nv.replace(ESC, '')):
                if ord(ch) not in fnt and ch not in ' \t':
                    glyph_gaps.setdefault(ch, []).append(k)
            nchg += nv != v
            out.append((k, nv))
        if glyph_gaps:
            for ch, ks in glyph_gaps.items():
                print(f'  missing glyph U+{ord(ch):04X} {ch!r} in {ks[:3]}')
            raise SystemExit('characters missing from the font; fix the text first')
        blob = L.encode_st(out)
        (a.out / 'string_table.bin').write_bytes(blob)
        back = L.parse_st(str(a.out / 'string_table.bin'))
        assert [k for k, _ in back] == [k for k, _ in items]
        assert not any('\n' in v for _, v in back)
        raw = [k for k, v in back if re.search(r'<distorted>|<[a-z][a-z ,]+>', v)]
        print(f'values rewritten: {nchg}; raw English tags left: {raw}')

        report = {'changed_units': len(changed), 'values_rewritten': nchg, 'string_table_sha256': sha(a.out / 'string_table.bin'), 'packages': {}}
        for p in PKGS:
            lang = p.rsplit('-', 1)[1]
            before = tree(src[p])
            shutil.copy2(a.out / 'string_table.bin', src[p] / 'locale' / lang / 'string_table.bin')
            out_bin = a.out / (p + '.bin')
            nt('rmdp', 'pack', '--original', str(a.shipped_dir / (p + '.bin')), str(src[p]), str(out_bin))
            chk = tmp / ('chk_' + p)
            nt('rmdp', 'extract', str(out_bin), str(chk))
            after = tree(chk)
            diff = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
            if diff != [f'locale/{lang}/string_table.bin']:
                raise SystemExit(f'{p}: unexpected differences {diff}')
            report['packages'][p] = {'rmdp_sha256': sha(a.out / (p + '.rmdp')), 'bin_sha256': sha(out_bin)}
            print(f'{p}: OK, only string_table.bin differs')
        (a.out / 'rebuild_report.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
