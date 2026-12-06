"""Convert ADV JSON IR into a standalone Ren'Py prototype project with placeholder PNGs."""

from __future__ import annotations

import argparse
import json
import re
import struct
import zlib
from pathlib import Path
from typing import Any


def _make_png(width: int, height: int, rgba: tuple[int, int, int, int]) -> bytes:
    """Create a solid RGBA PNG file using only Python stdlib."""
    r, g, b, a = rgba
    row = b"\x00" + bytes([r, g, b, a]) * width
    raw = row * height

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(raw, level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _rpy_escape(text: str) -> str:
    ruby_tokens: list[tuple[str, str]] = []

    def _stash(m: re.Match[str]) -> str:
        idx = len(ruby_tokens)
        ruby_tokens.append((m.group(2), m.group(1)))
        return f"@@RUBY_{idx}@@"

    staged = re.sub(r"<R([^>]+)>(.*?)</R>", _stash, text)
    escaped = (
        staged.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("[", "[[")
        .replace("{", "{{")
        .replace("\n", "\\n")
    )
    for idx, (base_txt, rt_txt) in enumerate(ruby_tokens):
        escaped = escaped.replace(f"@@RUBY_{idx}@@", f"{{rb}}{base_txt}{{/rb}}{{rt}}{rt_txt}{{/rt}}")
    return escaped


def _sanitized_id(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", name).lower()
    if not s or s[0].isdigit():
        s = "id_" + s
    return s


def _collect_assets_and_speakers(
    ops: list[dict[str, Any]], bgs: set[str], chars: dict[str, set[str]], speakers: list[str]
) -> None:
    for node in ops:
        op = node["op"]
        if op == "bg":
            bgs.add(_sanitized_id(node["image"]))
        elif op == "show" and node.get("visible", True) and node.get("body"):
            tag = _sanitized_id(f"slot_{node['slot']}")
            body_id = _sanitized_id(node["body"])
            chars.setdefault(tag, set()).add(body_id)
        elif op == "say":
            spk = node.get("speaker")
            if spk and spk not in speakers:
                speakers.append(spk)
        elif op == "if":
            _collect_assets_and_speakers(node["then"], bgs, chars, speakers)
            _collect_assets_and_speakers(node["else"], bgs, chars, speakers)
        elif op == "choice":
            for opt in node["options"]:
                _collect_assets_and_speakers(opt["body"], bgs, chars, speakers)


def ir_to_renpy_project(ir_path: Path, out_project_dir: Path) -> dict[str, Any]:
    ir = json.loads(ir_path.read_text(encoding="utf-8"))
    ops = ir["ops"]

    bgs: set[str] = set()
    chars: dict[str, set[str]] = {}
    speakers: list[str] = []
    _collect_assets_and_speakers(ops, bgs, chars, speakers)

    game_dir = out_project_dir / "game"
    img_dir = game_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    bg_png = _make_png(64, 36, (28, 34, 48, 255))
    char_palette = [
        (220, 120, 140, 220),
        (120, 170, 220, 220),
        (150, 200, 140, 220),
        (210, 180, 120, 220),
    ]
    created_images: list[str] = []
    for bg in sorted(bgs):
        fname = f"bg {bg}.png"
        (img_dir / fname).write_bytes(bg_png)
        created_images.append(fname)

    for idx, (tag, bodies) in enumerate(sorted(chars.items())):
        rgba = char_palette[idx % len(char_palette)]
        sp_png = _make_png(32, 48, rgba)
        for body in sorted(bodies):
            fname = f"{tag} {body}.png"
            (img_dir / fname).write_bytes(sp_png)
            created_images.append(fname)

    options_rpy = (
        'define config.name = _("BGI Port Prototype")\n'
        'define config.version = "0.1.0"\n'
        'define config.screen_width = 1280\n'
        'define config.screen_height = 720\n'
        'define config.has_sound = True\n'
        'define config.has_music = True\n'
    )
    (game_dir / "options.rpy").write_text(options_rpy, encoding="utf-8")

    lines: list[str] = [
        "# Auto-generated from BGI JSON IR by ir_to_renpy.py",
        "",
        "default sys_flag_0 = 1",
        "",
    ]

    spk_var_map: dict[str, str] = {}
    for idx, spk in enumerate(speakers):
        var = f"ch_{idx}_{_sanitized_id(spk)}"
        spk_var_map[spk] = var
        lines.append(f'define {var} = Character("{_rpy_escape(spk)}")')

    lines.extend(["", "label start:"])

    def emit_ops(node_list: list[dict[str, Any]], indent: int) -> None:
        pad = "    " * indent
        start_len = len(lines)
        for node in node_list:
            op = node["op"]
            if op == "bg":
                lines.append(f"{pad}scene bg {_sanitized_id(node['image'])} with dissolve")
            elif op == "show":
                tag = _sanitized_id(f"slot_{node['slot']}")
                if node.get("visible", True) and node.get("body"):
                    body_id = _sanitized_id(node["body"])
                    x_val = node.get("x", 0)
                    pos = "left" if x_val < -100 else ("right" if x_val > 100 else "center")
                    lines.append(f"{pad}show {tag} {body_id} at {pos}")
                else:
                    lines.append(f"{pad}hide {tag}")
            elif op == "bgm":
                if node.get("action") == "play" and node.get("track"):
                    lines.append(f'{pad}# play music "audio/{node["track"]}.ogg"')
                else:
                    lines.append(f'{pad}stop music fadeout {node.get("fade_ms", 0) / 1000:.2f}')
            elif op == "say":
                txt = _rpy_escape(node["text"])
                if node.get("voice"):
                    lines.append(f'{pad}# voice "voice/{node["voice"]}.ogg"')
                spk = node.get("speaker")
                if spk:
                    lines.append(f'{pad}{spk_var_map[spk]} "{txt}"')
                else:
                    lines.append(f'{pad}"{txt}"')
            elif op == "if":
                cond = node["cond"]
                lines.append(f"{pad}if {cond['var']} {cond['op']} {cond['value']}:")
                emit_ops(node["then"], indent + 1)
                if node["else"]:
                    lines.append(f"{pad}else:")
                    emit_ops(node["else"], indent + 1)
            elif op == "choice":
                lines.append(f"{pad}menu:")
                for opt in node["options"]:
                    lines.append(f'{pad}    "{_rpy_escape(opt["text"])}":')
                    emit_ops(opt["body"], indent + 2)
        if not any(ln.strip() and not ln.strip().startswith("#") for ln in lines[start_len:]):
            lines.append(f"{pad}pass")

    emit_ops(ops, 1)
    lines.append("    return")

    script_path = game_dir / "script.rpy"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "project_dir": str(out_project_dir),
        "script_rpy": str(script_path),
        "line_count": len(lines),
        "image_count": len(created_images),
        "speaker_count": len(speakers),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert JSON IR to a Ren'Py project.")
    parser.add_argument("ir", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    res = ir_to_renpy_project(args.ir, args.out_dir)
    print("Generated Ren'Py prototype:", res)


if __name__ == "__main__":
    main()
