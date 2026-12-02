"""Northlight Engine Adapter (Alan Wake Remastered / Control).

Handles Remedy's Northlight string_table.bin format, pure LTR rasterization
via contextual Arabic shaping, token masking (0xE000 PUA), and chronological
sentence-aware line wrapping.
"""
from __future__ import annotations

import re
import struct
import textwrap
from pathlib import Path

from loc_adapter_base import Adapter, loc_units

ARABIC_CHAR_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)

TOKEN_PATTERN = re.compile(
    r'(\{@\w+\}'
    r'|<[a-zA-Z/][^>]*>'
    r'|\{[a-zA-Z0-9_]+\}'
    r'|%(?:(?:[0-9]+)\$)?[-+# 0\']*(?:[0-9]+|\*)?(?:\.[0-9]+|\.\*)?(?:hh|h|ll|l|L|z|j|t)?[diuoxXfFeEgGaAcspn%]'
    r'|\\(?:[nrt\\\"\'/]|u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2})'
    r'|\[[a-zA-Z0-9_\s]+\]'
    r'|\"\\'
    r')'
)


def parse_string_table(data: bytes) -> list[tuple[str, str]]:
    """Unpack Remedy string_table.bin format."""
    num_strings, = struct.unpack('<I', data[:4])
    pos = 4
    items = []
    for _ in range(num_strings):
        klen, = struct.unpack('<I', data[pos:pos+4])
        pos += 4
        k = data[pos:pos+klen].decode('ascii', errors='ignore')
        pos += klen
        vlen, = struct.unpack('<I', data[pos:pos+4])
        pos += 4
        v = data[pos:pos+vlen*2].decode('utf-16le', errors='ignore')
        pos += vlen * 2
        items.append((k, v))
    return items


def pack_string_table(items: list[tuple[str, str]]) -> bytes:
    """Pack Remedy string_table.bin format."""
    buf = bytearray()
    buf.extend(struct.pack('<I', len(items)))
    for k, v in items:
        k_bytes = k.encode('ascii')
        buf.extend(struct.pack('<I', len(k_bytes)))
        buf.extend(k_bytes)
        v_bytes = v.encode('utf-16le')
        char_len = len(v_bytes) // 2
        buf.extend(struct.pack('<I', char_len))
        buf.extend(v_bytes)
    return bytes(buf)


class NorthlightAdapter(Adapter):
    engine = "northlight"
    token_profile = "generic"
    rtl = "needs_preshape"

    @staticmethod
    def has_arabic(text: str) -> bool:
        return bool(ARABIC_CHAR_RE.search(text or ""))

    def inventory(self) -> list[str]:
        candidates = [
            "locale/en/string_table.bin",
            "data/locale/en/string_table.bin",
            "ep999-000-en/locale/en/string_table.bin"
        ]
        found = [p for p in candidates if (self.game_root / p).is_file()]
        if found:
            return [found[0]]
        # Fallback search
        for p in self.game_root.rglob("string_table.bin"):
            return [str(p.relative_to(self.game_root)).replace("\\", "/")]
        return ["locale/en/string_table.bin"]

    def extract(self) -> list[dict]:
        inv_path = self.inventory()[0]
        full_path = self.game_root / inv_path
        if not full_path.is_file():
            return []

        data = full_path.read_bytes()
        items = parse_string_table(data)
        units = []
        for k, v in items:
            units.append(
                loc_units.new_unit(
                    f"string_table:{k}",
                    inv_path,
                    v,
                    key=k,
                    context=k
                )
            )
        return units

    def render_line_safe(self, line: str, anchor_punct: bool = True) -> str:
        """Token-masked shaping and visual reversal with right punctuation anchoring."""
        if not line:
            return line
            
        import arabic_reshaper
        from bidi.algorithm import get_display

        tokens = []
        def save_token(m):
            tokens.append(m.group(0))
            return chr(0xE000 + len(tokens) - 1)

        isolated = TOKEN_PATTERN.sub(save_token, line)
        reshaped = arabic_reshaper.reshape(isolated)
        vis = get_display(reshaped)

        # Move line-ending punctuation from left (index 0) to far right (index -1)
        if anchor_punct:
            for p in ['.', '!', '؟', '؛', ':']:
                if vis.startswith(p):
                    vis = vis[len(p):] + p
                    break

        for idx, token in enumerate(tokens):
            vis = vis.replace(chr(0xE000 + idx), token)
        return vis

    def render(self, target: str, box: str | None = None) -> str:
        if self.rtl != "needs_preshape" or not target or not self.has_arabic(target):
            return target
            
        max_width = self.options.get("line_width", 44)
        if box and self.options.get("boxes", {}).get(box):
            max_width = self.options["boxes"][box]
        
        text = target.replace(r'\n', '\n')
        text = re.sub(r'\b[أا]لان\b', 'آلان', text)

        # Special handling for Title Page (Departure / by / Alan Wake)
        if 'Departure' in text or ('الرحيل' in text and 'تأليف' in text and 'آلان ويك' in text):
            l1 = self.render_line_safe('الرحيل', anchor_punct=False)
            l2 = self.render_line_safe('تأليف', anchor_punct=False)
            l3 = self.render_line_safe('آلان ويك', anchor_punct=False)
            return f"\n\n\n\n            {l1}\n\n               {l2}\n\n            {l3}"
        
        # Split into logical paragraphs separated by blank lines (\n\n)
        raw_paras = re.split(r'\n\s*\n', text)
        proc_paras = []
        
        for p in raw_paras:
            p_clean = p.strip()
            if not p_clean:
                proc_paras.append('')
                continue
            sub_lines = p.split('\n')
            para_lines = []
            for sl in sub_lines:
                sl_clean = sl.strip()
                if not sl_clean:
                    continue
                if len(sl_clean) <= max_width:
                    para_lines.append(self.render_line_safe(sl_clean, anchor_punct=True))
                else:
                    wrapped = textwrap.wrap(sl_clean, width=max_width, break_long_words=False)
                    for wl in wrapped:
                        para_lines.append(self.render_line_safe(wl, anchor_punct=True))
            proc_paras.append('\n'.join(para_lines))

        return '\n\n'.join(proc_paras)

    def rebuild(self, units: list[dict], out_dir: Path) -> list[str]:
        target_map = {
            (u.get("key") or u["id"].removeprefix("string_table:")): u.get("target")
            for u in units
        }
        
        inv_path = self.inventory()[0]
        src_path = self.game_root / inv_path
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing {src_path}")
            
        original_items = parse_string_table(src_path.read_bytes())
        rebuilt_items = []
        for k, orig_val in original_items:
            ar_target = target_map.get(k)
            if not ar_target or not self.has_arabic(ar_target):
                rebuilt_items.append((k, orig_val))
            else:
                rendered_val = self.render(ar_target)
                rebuilt_items.append((k, rendered_val))
            
        out_file = out_dir / inv_path
        out_file.parent.mkdir(parents=True, exist_ok=True)
        packed_bin = pack_string_table(rebuilt_items)
        out_file.write_bytes(packed_bin)
        return [inv_path]

    def read_back(self, target_dir: Path) -> dict[str, str]:
        inv_path = self.inventory()[0]
        target_path = target_dir / inv_path
        if not target_path.is_file():
            return {}
        items = parse_string_table(target_path.read_bytes())
        return {f"string_table:{k}": v for k, v in items}


ADAPTER = NorthlightAdapter
