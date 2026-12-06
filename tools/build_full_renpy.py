"""Build a complete multi-route Ren'Py project with layered WebP bustshots and full OGG audio."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from PIL import Image

from bgi_decompiler import extract_bgi_events, events_to_ir
from ir_to_renpy import _rpy_escape, _sanitized_id

CATEGORY_MARKERS = [
    ("_r_", "R"),
    ("_e_", "E"),
    ("_y_", "Y"),
    ("_o_", "O"),
    ("_h_", "H"),
    ("_b_", "B"),
    ("_z_", "Z"),
]


def _layer_category(name: str, idx: int) -> str:
    low = name.lower()
    for marker, cat in CATEGORY_MARKERS:
        if marker in low:
            return cat
    if low.endswith("_h"):
        return "H"
    return f"MISC_{idx}"


def resolve_bustshot(
    body: str,
    layers: list[str],
    anim_sets: dict[str, list[str]],
    bs_dir: Path,
    bs_sizes: dict[str, list[int]],
) -> tuple[str, list[str], tuple[int, int]]:
    body_id = _sanitized_id(body)
    cat_map: dict[str, str] = {}
    if layers:
        first = layers[0].lower()
        base_layers = anim_sets.get(first, [first])
        for idx, lyr in enumerate(base_layers):
            cat_map[_layer_category(lyr, idx)] = lyr
        for idx, extra in enumerate(layers[1:], start=len(base_layers)):
            ex = extra.lower()
            cat_map[_layer_category(ex, idx)] = ex

    resolved_ids: list[str] = []
    if (bs_dir / f"{body_id}.webp").exists():
        resolved_ids.append(body_id)
    for lyr in cat_map.values():
        lid = _sanitized_id(lyr)
        if lid != body_id and (bs_dir / f"{lid}.webp").exists():
            resolved_ids.append(lid)

    key_str = "|".join(resolved_ids) if resolved_ids else body_id
    digest = hashlib.md5(key_str.encode("utf-8")).hexdigest()[:10]
    expr_id = f"{body_id}_{digest}"

    max_w, max_h = bs_sizes.get(body_id, [640, 640])
    for rid in resolved_ids:
        w, h = bs_sizes.get(rid, [0, 0])
        if w > max_w:
            max_w = w
        if h > max_h:
            max_h = h
    return expr_id, resolved_ids, (max_w, max_h)


def _collect_vars(ops: list[dict[str, Any]], out_vars: set[str]) -> None:
    for node in ops:
        op = node["op"]
        if op == "if":
            out_vars.add(node["cond"]["var"])
            _collect_vars(node["then"], out_vars)
            _collect_vars(node["else"], out_vars)
        elif op == "choice":
            for opt in node["options"]:
                _collect_vars(opt["body"], out_vars)
        elif op == "set_var":
            out_vars.add(node["var"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Build complete Ren'Py project from decompressed BGI scripts.")
    parser.add_argument("--work-dir", type=Path, default=Path(os.environ.get("BGI_WORK_DIR", ".")))
    parser.add_argument("--game-title", default="BGI Port Project")
    parser.add_argument("--default-mc-name", default="主人公")
    args = parser.parse_args()

    work_dir = args.work_dir
    dec_dir = work_dir / "decompressed"
    ir_chapters_dir = work_dir / "ir_output/chapters"
    ir_chapters_dir.mkdir(parents=True, exist_ok=True)

    rpy_game_dir = work_dir / "renpy_prototype/game"
    rpy_chapters_dir = rpy_game_dir / "chapters"
    rpy_chapters_dir.mkdir(parents=True, exist_ok=True)
    img_dir = rpy_game_dir / "images"
    bs_dir = img_dir / "bs"
    img_dir.mkdir(parents=True, exist_ok=True)
    bs_dir.mkdir(parents=True, exist_ok=True)

    anim_tables = json.loads((work_dir / "ir_output/anim_tables.json").read_text(encoding="utf-8"))
    anim_sets: dict[str, list[str]] = anim_tables.get("sets", {})
    bs_sizes_path = work_dir / "ir_output/bs_sizes.json"
    bs_sizes: dict[str, list[int]] = json.loads(bs_sizes_path.read_text(encoding="utf-8")) if bs_sizes_path.exists() else {}

    chapter_irs: list[tuple[str, dict[str, Any]]] = []
    chapter_labels: set[str] = set()
    all_speakers: list[str] = []
    all_vars: set[str] = {"sys_flag_0", "last_choice", "work_80"}

    def collect_speakers(ops: list[dict[str, Any]]) -> None:
        for node in ops:
            op = node["op"]
            if op == "say" and node.get("speaker") and node["speaker"] not in all_speakers:
                all_speakers.append(node["speaker"])
            elif op == "if":
                collect_speakers(node["then"])
                collect_speakers(node["else"])
            elif op == "choice":
                for opt in node["options"]:
                    collect_speakers(opt["body"])

    for sub in sorted(dec_dir.iterdir()):
        if not sub.is_dir() or not (sub.name.startswith("data015") or sub.name.startswith("data016")):
            continue
        for p in sorted(sub.iterdir()):
            if not p.is_file():
                continue
            events = extract_bgi_events(p, start_off=0x20C)
            ops = events_to_ir(events, full_mode=True)
            ir = {"schema_version": "1.0", "game": args.game_title, "script": p.name, "ops": ops}
            (ir_chapters_dir / f"{p.name}.json").write_text(
                json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            lbl = _sanitized_id(p.name)
            chapter_labels.add(lbl)
            chapter_irs.append((p.name, ir))
            collect_speakers(ops)
            _collect_vars(ops, all_vars)

    bgm_files = {p.stem.lower(): p.name for p in (rpy_game_dir / "audio/bgm").glob("*.ogg")} if (rpy_game_dir / "audio/bgm").exists() else {}
    se_files = {p.stem.lower(): p.name for p in (rpy_game_dir / "audio/se").glob("*.ogg")} if (rpy_game_dir / "audio/se").exists() else {}
    bgv_files = {p.stem.lower(): p.name for p in (rpy_game_dir / "audio/bgv").glob("*.ogg")} if (rpy_game_dir / "audio/bgv").exists() else {}
    voice_files = {p.stem.lower(): p.name for p in (rpy_game_dir / "audio/voice").glob("*.ogg")} if (rpy_game_dir / "audio/voice").exists() else {}

    spk_var_map: dict[str, str] = {}
    char_lines = ["# Auto-generated Character definitions and VM variables"]
    for v in sorted(all_vars):
        init_val = 1 if v == "sys_flag_0" else 0
        char_lines.append(f"default {v} = {init_val}")
    char_lines.append("")
    for idx, spk in enumerate(all_speakers):
        var = f"ch_{idx}"
        spk_var_map[spk] = var
        display_spk = args.default_mc_name if ("主人公" in spk) else spk
        char_lines.append(f'define {var} = Character("{_rpy_escape(display_spk)}")')
    (rpy_game_dir / "characters.rpy").write_text("\n".join(char_lines) + "\n", encoding="utf-8")

    composite_defs: dict[tuple[int, str], tuple[list[str], tuple[int, int]]] = {}
    fallback_bg_cache: set[str] = set()

    def ensure_bg(bg_name: str) -> str:
        bg_id = _sanitized_id(bg_name)
        if bg_id not in fallback_bg_cache:
            webp_p = img_dir / f"bg {bg_id}.webp"
            png_p = img_dir / f"bg {bg_id}.png"
            if not webp_p.exists() and not png_p.exists():
                Image.new("RGB", (1280, 720), (20, 24, 34)).save(webp_p, format="WEBP", quality=75)
            fallback_bg_cache.add(bg_id)
        return bg_id

    for name, ir in chapter_irs:
        lbl = _sanitized_id(name)
        lines = [f"label {lbl}:"]

        def emit_ops(node_list: list[dict[str, Any]], indent: int) -> None:
            pad = "    " * indent
            start_len = len(lines)
            for node in node_list:
                op = node["op"]
                if op == "bg":
                    bg_id = ensure_bg(node["image"])
                    lines.append(f"{pad}scene bg {bg_id} with dissolve")
                elif op == "show":
                    slot = node["slot"]
                    tag = _sanitized_id(f"slot_{slot}")
                    if node.get("visible", True) and node.get("body"):
                        layers = node.get("layers") or ([node["face"]] if node.get("face") else [])
                        expr_id, resolved_ids, size = resolve_bustshot(
                            node["body"], layers, anim_sets, bs_dir, bs_sizes
                        )
                        if resolved_ids:
                            composite_defs[(slot, expr_id)] = (resolved_ids, size)
                            x_val = node.get("x", 0)
                            if x_val <= -350:
                                pos = "bs_far_left"
                            elif x_val < -80:
                                pos = "bs_left"
                            elif x_val <= 80:
                                pos = "bs_center"
                            elif x_val < 350:
                                pos = "bs_right"
                            else:
                                pos = "bs_far_right"
                            lines.append(f"{pad}show {tag} {expr_id} at {pos}")
                    else:
                        lines.append(f"{pad}hide {tag}")
                elif op == "bgm":
                    if node.get("action") == "play" and node.get("track"):
                        tk = node["track"].lower()
                        if tk in bgm_files:
                            lines.append(f'{pad}play music "audio/bgm/{bgm_files[tk]}"')
                        else:
                            lines.append(f'{pad}# play music "audio/bgm/{tk}.ogg"')
                    else:
                        lines.append(f"{pad}stop music fadeout {node.get('fade_ms', 0) / 1000:.2f}")
                elif op == "se":
                    sk = node["track"].lower()
                    if sk in se_files:
                        lines.append(f'{pad}play sound "audio/se/{se_files[sk]}"')
                elif op == "ambient":
                    if node.get("action") == "play" and node.get("track"):
                        ak = node["track"].lower()
                        if ak in se_files:
                            lines.append(f'{pad}play ambient "audio/se/{se_files[ak]}"')
                    else:
                        lines.append(f"{pad}stop ambient fadeout 0.5")
                elif op == "bgv":
                    if node.get("action") == "play" and node.get("track"):
                        bk = node["track"].lower()
                        if bk in bgv_files:
                            lines.append(f'{pad}play bgv "audio/bgv/{bgv_files[bk]}"')
                    else:
                        lines.append(f"{pad}stop bgv fadeout 0.5")
                elif op == "clear_bs":
                    for s_id in (4, 5, 6, 7, 9):
                        lines.append(f"{pad}hide slot_{s_id}")
                elif op == "fx":
                    if node.get("kind") == "shake":
                        lines.append(f"{pad}with hpunch")
                elif op == "wait":
                    lines.append(f"{pad}pause {node['ms'] / 1000:.2f}")
                elif op == "sns":
                    spk_s = _rpy_escape(node.get("speaker", ""))
                    txt_s = _rpy_escape(node.get("text", ""))
                    lines.append(f'{pad}call sns_show("{spk_s}", "{txt_s}")')
                elif op == "set_var":
                    lines.append(f"{pad}$ {node['var']} = {node['value']}")
                elif op == "call_script":
                    target_lbl = _sanitized_id(node["script"])
                    if target_lbl == "playmovie":
                        lines.append(f'{pad}$ renpy.movie_cutscene("video/op.webm")')
                    elif target_lbl in chapter_labels:
                        lines.append(f"{pad}call {target_lbl}")
                elif op == "say":
                    if node.get("voice"):
                        vk = node["voice"].lower()
                        if vk in voice_files:
                            lines.append(f'{pad}voice "audio/voice/{voice_files[vk]}"')
                    txt = _rpy_escape(node["text"])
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
                    lines.append(f'{pad}$ renpy.save("prev_choice")')
                    lines.append(f"{pad}menu:")
                    for opt in node["options"]:
                        lines.append(f'{pad}    "{_rpy_escape(opt["text"])}":')
                        emit_ops(opt["body"], indent + 2)
            if not any(ln.strip() and not ln.strip().startswith("#") for ln in lines[start_len:]):
                lines.append(f"{pad}pass")

        emit_ops(ir["ops"], 1)
        lines.append("    return")
        (rpy_chapters_dir / f"{lbl}.rpy").write_text("\n".join(lines) + "\n", encoding="utf-8")

    bs_lines = [
        "# Auto-generated layered bustshot definitions (Composite)",
        "transform bs_far_left:",
        "    xalign 0.12",
        "    yalign 1.0",
        "transform bs_left:",
        "    xalign 0.25",
        "    yalign 1.0",
        "transform bs_center:",
        "    xalign 0.50",
        "    yalign 1.0",
        "transform bs_right:",
        "    xalign 0.75",
        "    yalign 1.0",
        "transform bs_far_right:",
        "    xalign 0.88",
        "    yalign 1.0",
        "",
    ]
    for (slot, expr_id), (resolved_ids, (w, h)) in sorted(composite_defs.items()):
        tag = _sanitized_id(f"slot_{slot}")
        parts = [f"({w}, {h})"]
        for rid in resolved_ids:
            parts.append(f'(0, 0), "images/bs/{rid}.webp"')
        bs_lines.append(f"image {tag} {expr_id} = Composite({', '.join(parts)})")
    (rpy_game_dir / "bs_images.rpy").write_text("\n".join(bs_lines) + "\n", encoding="utf-8")

    # Dynamically discover route scripts under decompressed/data01300/
    route_dir = dec_dir / "data01300"
    route_lines = ["# Auto-generated route flow from data01300/root_*", ""]
    sub_routes: list[str] = []
    if route_dir.exists():
        for rp in sorted(route_dir.iterdir()):
            if not rp.is_file() or rp.name.lower() == "root_common":
                continue
            r_lbl = _sanitized_id(rp.name)
            sub_routes.append(r_lbl)
            ir = events_to_ir(extract_bgi_events(rp, start_off=0x20C), full_mode=True)
            route_lines.append(f"label {r_lbl}:")
            called = 0
            for n in ir:
                if n.get("op") == "call_script":
                    tgt = _sanitized_id(n["script"])
                    if tgt in chapter_labels:
                        route_lines.append(f"    call {tgt}")
                        called += 1
            if called == 0:
                route_lines.append("    pass")
            route_lines.append("    return")
            route_lines.append("")

    # Build root_common + route_select_screen dynamically
    first_chap = sorted(chapter_labels)[0] if chapter_labels else "start"
    if (route_dir / "root_common").exists():
        rc_ir = events_to_ir(extract_bgi_events(route_dir / "root_common", start_off=0x20C), full_mode=True)
        route_lines.append("label root_common:")
        route_lines.append("    $ work_80 = 0")
        for n in rc_ir:
            if n.get("op") == "call_script":
                tgt = _sanitized_id(n["script"])
                if tgt in chapter_labels:
                    route_lines.append(f"    call {tgt}")
                    route_lines.append("    if work_80 > 0:")
                    route_lines.append("        jump label_root_dispatch")
        route_lines.append("")
        route_lines.append("label label_root_dispatch:")
        if sub_routes:
            for idx, r_lbl in enumerate(sub_routes, start=1):
                kw = "if" if idx == 1 else "elif"
                route_lines.append(f"    {kw} work_80 == {idx}:")
                route_lines.append(f"        call {r_lbl}")
            route_lines.append("    else:")
            route_lines.append("        menu:")
            for r_lbl in sub_routes:
                route_lines.append(f'            "{r_lbl}":')
                route_lines.append(f"                call {r_lbl}")
        else:
            route_lines.append("    pass")
        route_lines.append("    return")
        route_lines.append("")

    route_lines.extend([
        "screen route_select_screen():",
        "    tag menu",
        "    modal True",
        '    key "K_AC_BACK" action Return()',
        '    add Solid("#0f141e")',
        "    frame:",
        "        xalign 0.5",
        "        yalign 0.5",
        "        padding (36, 28)",
        "        vbox:",
        "            spacing 14",
        '            text "路线 / 章节直达" size 30 color "#ffffff"',
        '            textbutton "从序章开始 (root_common)" action Start("root_common")',
    ])
    for r_lbl in sub_routes:
        route_lines.append(f'            textbutton "{r_lbl}" action Start("{r_lbl}")')
    route_lines.append('            textbutton "返回" action Return()')
    (rpy_game_dir / "routes.rpy").write_text("\n".join(route_lines) + "\n", encoding="utf-8")

    entry_target = "root_common" if (route_dir / "root_common").exists() else first_chap
    (rpy_game_dir / "script.rpy").write_text(
        f"# Main entry point\nlabel start:\n    jump {entry_target}\n",
        encoding="utf-8",
    )

    print(
        f"Built Ren'Py project: chapters={len(chapter_irs)}, "
        f"composite_bustshots={len(composite_defs)}, speakers={len(all_speakers)}, vars={len(all_vars)}"
    )


if __name__ == "__main__":
    main()
