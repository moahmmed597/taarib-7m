"""Frostpunk 2 LocRes v3 Adapter.

Extracts player-visible strings from Frostpunk 2's Unreal Engine 5 LocRes v3
container (en/Game.locres), mapping one translation unit per unique string.
Rebuilds byte-identical LocRes v3 files preserving namespaces, keys, and hashes.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from loc_adapter_base import Adapter, loc_units

ROOT = Path(__file__).resolve().parents[1]


def _load_locres_io():
    spec = importlib.util.spec_from_file_location("locres_io", ROOT / "work" / "tools" / "locres_io.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


locres_io = _load_locres_io()

LOCRES_REL = "Frostpunk2/Content/Localization/Game/en/Game.locres"


class Frostpunk2LocresAdapter(Adapter):
    engine = "unreal"
    token_profile = "generic"
    rtl = "native"

    def inventory(self) -> list[str]:
        target = self.game_root / LOCRES_REL
        if target.is_file():
            return [LOCRES_REL]
        return []

    def extract(self) -> list[dict]:
        locres_path = self.game_root / LOCRES_REL
        if not locres_path.is_file():
            raise FileNotFoundError(f"Missing {LOCRES_REL} in {self.game_root}")
        loc = locres_io.load(locres_path)

        keys_by_idx: dict[int, list[tuple[str, str]]] = {}
        for ns, key, src_hash, idx in loc.entries:
            keys_by_idx.setdefault(idx, []).append((ns, key))

        units = []
        for idx, text in enumerate(loc.strings):
            ident = f"str_{idx:05d}"
            entry_list = keys_by_idx.get(idx, [])
            first_key = entry_list[0][1] if entry_list else f"idx_{idx}"
            first_ns = entry_list[0][0] if entry_list else ""

            ctx = {"namespace": first_ns}
            if len(entry_list) > 1:
                ctx["other_keys"] = len(entry_list) - 1

            unit = loc_units.new_unit(
                ident=ident,
                file=LOCRES_REL,
                source=text,
                key=first_key,
                context=ctx
            )
            units.append(unit)
        return units

    def rebuild(self, units: list[dict], out_dir: Path) -> list[str]:
        locres_path = self.game_root / LOCRES_REL
        if not locres_path.is_file():
            raise FileNotFoundError(f"Missing {LOCRES_REL} in {self.game_root}")

        loc = locres_io.load(locres_path)
        target_map = {u["id"]: u.get("target", "") for u in units if u.get("target")}

        for idx in range(len(loc.strings)):
            ident = f"str_{idx:05d}"
            if ident in target_map and target_map[ident]:
                loc.strings[idx] = self.render(target_map[ident])

        out_file = out_dir / LOCRES_REL
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(loc.to_bytes())
        return [LOCRES_REL]

    def read_back(self, game_dir: Path) -> dict[str, str]:
        locres_path = game_dir / LOCRES_REL
        if not locres_path.is_file():
            raise FileNotFoundError(f"Missing {LOCRES_REL} in {game_dir}")
        loc = locres_io.load(locres_path)
        return {f"str_{idx:05d}": s for idx, s in enumerate(loc.strings)}


ADAPTER = Frostpunk2LocresAdapter
