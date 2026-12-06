"""Parse BGI BurikoAnimationDefinition (animation*) and BurikoAnimationDefinitionSet (animationset*)."""

from __future__ import annotations

import argparse
import json
import os
import struct
from pathlib import Path
from typing import Any


def _read_u16_str(data: bytes, pos: int) -> tuple[str, int]:
    ln = struct.unpack_from("<H", data, pos)[0]
    s = data[pos + 2 : pos + 2 + ln].decode("cp932", errors="replace")
    return s, pos + 2 + ln


def parse_animation_def(path: Path) -> dict[str, dict[str, int]]:
    data = path.read_bytes()
    if not data.startswith(b"BurikoAnimationDefinition\x00"):
        raise ValueError(f"Unexpected header in {path}")
    count = struct.unpack_from("<I", data, 40)[0]
    pos = 64
    out: dict[str, dict[str, int]] = {}
    for _ in range(count):
        anim_name, pos = _read_u16_str(data, pos)
        img_name, pos = _read_u16_str(data, pos)
        cols, rows = struct.unpack_from("<2I", data, pos + 18)
        pos += 162
        key = img_name.lower()
        if key:
            out[key] = {"cols": cols, "rows": rows}
        anim_key = anim_name.lower()
        if anim_key and anim_key not in out:
            out[anim_key] = {"cols": cols, "rows": rows}
    if pos != len(data):
        raise ValueError(f"{path.name}: parsed to {pos}, expected {len(data)}")
    return out


def parse_animation_set(path: Path) -> dict[str, list[str]]:
    data = path.read_bytes()
    if not data.startswith(b"BurikoAnimationDefinitionSet\x00"):
        raise ValueError(f"Unexpected header in {path}")
    count = struct.unpack_from("<I", data, 40)[0]
    pos = 64
    out: dict[str, list[str]] = {}
    for _ in range(count):
        preset_name, pos = _read_u16_str(data, pos)
        layers: list[str] = []
        for _ in range(20):
            layer_name, pos = _read_u16_str(data, pos)
            if layer_name:
                layers.append(layer_name.lower())
        if preset_name:
            out[preset_name.lower()] = layers
    if pos != len(data):
        raise ValueError(f"{path.name}: parsed to {pos}, expected {len(data)}")
    return out


def build_anim_tables(data06_dir: Path, out_json: Path) -> dict[str, Any]:
    animations: dict[str, dict[str, int]] = {}
    sets: dict[str, list[str]] = {}
    for p in sorted(data06_dir.iterdir()):
        if not p.is_file():
            continue
        if p.name.startswith("animationset"):
            sets.update(parse_animation_set(p))
        elif p.name.startswith("animation"):
            animations.update(parse_animation_def(p))
    tables = {"animations": animations, "sets": sets}
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(tables, ensure_ascii=False, indent=2), encoding="utf-8")
    return tables


def main() -> None:
    default_work = Path(os.environ.get("BGI_WORK_DIR", "."))
    parser = argparse.ArgumentParser(description="Parse BGI animation and expression tables.")
    parser.add_argument("--input-dir", type=Path, default=default_work / "decompressed/data06000")
    parser.add_argument("--out", type=Path, default=default_work / "ir_output/anim_tables.json")
    args = parser.parse_args()

    tables = build_anim_tables(args.input_dir, args.out)
    print(f"Parsed animations={len(tables['animations'])}, sets={len(tables['sets'])} -> {args.out}")


if __name__ == "__main__":
    main()
