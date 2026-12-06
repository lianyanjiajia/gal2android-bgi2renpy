"""BGI (BurikoCompiledScriptVer1.00) decompiler and JSON IR converter."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from bgi_disasm import decode_script


def _infer_char_name(asset: str, prefix_map: dict[str, str] | None = None) -> str:
    prefix = asset[:2].upper()
    if prefix_map and prefix in prefix_map:
        return prefix_map[prefix]
    return prefix or "unknown"


def _clean_int(v: Any, default: int = 0) -> int:
    if isinstance(v, int):
        return default if v == 0x10000000 else v
    return default


def extract_bgi_events(script_path: Path, start_off: int = 0x20C, end_off: int | None = None) -> list[dict[str, Any]]:
    """Simulate BGI VM stack linearly to extract high-level VM events with byte offsets."""
    insns = decode_script(script_path)
    events: list[dict[str, Any]] = []
    stack: list[Any] = []
    mem_strings: list[str] = []
    cur_line: int | None = None
    cur_tag: str | None = None

    for off, op, _name, args in insns:
        if off < start_off:
            continue
        if end_off is not None and off > end_off:
            break

        if op == 0x00:
            stack.append(args[0])
        elif op == 0x01:
            stack.append(("OFF", args[0]))
        elif op == 0x02:
            stack.append(("MEM", args[0]))
        elif op == 0x03:
            stack.append(args[0])
        elif op in (0x04, 0x05):
            stack.append(("VAR", op, args[0]))
        elif op == 0x08:
            if stack:
                stack.pop()
            stack.append(("LOAD", args[0]))
        elif op == 0x09:
            val = stack.pop() if stack else None
            dst = stack.pop() if stack else None
            if isinstance(val, str) and isinstance(dst, tuple) and dst[0] == "MEM":
                mem_strings.append(val)
        elif op in (0x10, 0x12):
            stack.append(("REG", op))
        elif op in (0x11, 0x13):
            if stack:
                stack.pop()
        elif op == 0x20:
            b = stack.pop() if stack else 0
            a = stack.pop() if stack else 0
            stack.append(a + b if isinstance(a, int) and isinstance(b, int) else ("ADD", a, b))
        elif op == 0x21:
            b = stack.pop() if stack else 0
            a = stack.pop() if stack else 0
            stack.append(a - b if isinstance(a, int) and isinstance(b, int) else ("SUB", a, b))
        elif op == 0x2B:
            a = stack.pop() if stack else 0
            stack.append(-a if isinstance(a, int) else ("NEG", a))
        elif op in (0x30, 0x31, 0x32, 0x33, 0x34, 0x35):
            b = stack.pop() if stack else 0
            a = stack.pop() if stack else 0
            cmp_map = {0x30: "==", 0x31: "!=", 0x32: "<=", 0x33: ">=", 0x34: "<", 0x35: ">"}
            stack.append(("CMP", cmp_map[op], a, b))
        elif op == 0x3F:
            argc, sid = args
            call_args = stack[-argc:] if argc else []
            if argc:
                del stack[-argc:]
            if sid == 0xFE and len(call_args) >= 2:
                cur_line = call_args[1] if isinstance(call_args[1], int) else cur_line
            elif sid == 0xFB and call_args:
                cur_tag = str(call_args[0])
            elif sid == 0x107:
                events.append({"off": off, "kind": "sys_query", "sid": sid, "args": call_args, "line": cur_line})
            elif sid == 0xE0 and len(call_args) >= 2:
                events.append({"off": off, "kind": "set_work", "idx": call_args[0], "val": call_args[1], "line": cur_line})
            elif sid == 0xE6 and len(call_args) >= 2:
                events.append({"off": off, "kind": "set_gflag", "idx": call_args[0], "val": call_args[1], "line": cur_line})
            elif sid in (0xE1, 0xE5, 0x139):
                stack.append(("SYS_RET", sid, call_args))
        elif op == 0x1C:
            callee = stack.pop() if stack else "unknown"
            call_args = list(stack)
            stack.clear()
            ev: dict[str, Any] = {
                "off": off,
                "kind": "call",
                "func": callee,
                "args": call_args,
                "line": cur_line,
                "tag": cur_tag,
            }
            if callee in ("_SelectEx", "_Select") and mem_strings:
                ev["choices"] = list(mem_strings)
                mem_strings.clear()
            events.append(ev)
        elif op == 0x140:
            a = stack[-5:] if len(stack) >= 5 else list(stack)
            del stack[-min(5, len(stack)):]
            speaker = a[3] if len(a) >= 5 and isinstance(a[3], str) else None
            text = a[4] if len(a) >= 5 and isinstance(a[4], str) else str(a[-1] if a else "")
            events.append({"off": off, "kind": "say", "speaker": speaker, "text": text, "line": cur_line})
        elif op == 0x19:
            target = stack.pop() if stack else ("OFF", 0)
            cond = stack.pop() if stack else None
            t_off = target[1] if isinstance(target, tuple) else target
            events.append({"off": off, "kind": "jcond", "mode": args[0], "cond": cond, "target": t_off, "line": cur_line})
            stack.clear()
        elif op == 0x18:
            target = stack.pop() if stack else ("OFF", 0)
            label = stack.pop() if stack and isinstance(stack[-1], str) else None
            t_off = target[1] if isinstance(target, tuple) else target
            events.append({"off": off, "kind": "jmp", "label": label, "target": t_off, "line": cur_line})
            stack.clear()
        elif op == 0xF6:
            _arg = stack.pop() if stack else None
            scr = stack.pop() if stack else None
            events.append({"off": off, "kind": "call_script", "script": scr, "line": cur_line})
            stack.clear()
        elif op == 0x1B:
            events.append({"off": off, "kind": "ret", "line": cur_line})
            stack.clear()

    return events


def _cond_to_ir(cond: Any) -> dict[str, Any]:
    if isinstance(cond, tuple) and cond[0] == "CMP":
        _, cmp_op, lhs, rhs = cond
        var_name = "sys_flag_0"
        if isinstance(lhs, tuple) and lhs[0] == "SYS_RET":
            sid = lhs[1]
            cargs = lhs[2] if len(lhs) > 2 else []
            if sid == 0xE5:
                idx = cargs[0] if cargs and isinstance(cargs[0], int) else 0
                var_name = f"sys_flag_{idx}"
            elif sid == 0xE1:
                idx = cargs[0] if cargs and isinstance(cargs[0], int) else 0
                var_name = f"work_{idx}" if idx != 0 else "last_choice"
            else:
                var_name = f"sys_{sid:03x}"
        return {"var": var_name, "op": cmp_op, "value": rhs if isinstance(rhs, int) else 0}
    return {"var": "sys_flag_0", "op": "==", "value": 1}


def _event_to_ir_leaf(
    ev: dict[str, Any],
    pending_voice: list[str | None],
    full_mode: bool = False,
    prefix_map: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    k = ev["kind"]
    if k == "call":
        fn = ev["func"]
        args = ev["args"]
        if fn == "_PlayVoice":
            strs = [a for a in args if isinstance(a, str)]
            if strs:
                pending_voice[0] = strs[0]
            return None
        if fn == "_DrawScene" and args:
            img = str(args[0])
            dur = _clean_int(args[-2], 0) if len(args) >= 2 else 0
            return {"op": "bg", "image": img, "duration_ms": dur}
        if fn == "_DrawBS" and len(args) >= 2:
            idx = 1 if (len(args) >= 3 and isinstance(args[0], int) and isinstance(args[1], int) and isinstance(args[2], str)) else 0
            slot = _clean_int(args[idx], 0)
            body = str(args[idx + 1])
            extra_strs = [a for a in args[idx + 2 :] if isinstance(a, str)]
            face = extra_strs[0] if extra_strs else None
            # args[idx + 7] is horizontal X coordinate (0x10000000 = unchanged/center)
            x = _clean_int(args[idx + 7], 0) if len(args) > idx + 7 else 0
            return {
                "op": "show",
                "slot": slot,
                "character": _infer_char_name(body, prefix_map),
                "body": body,
                "face": face,
                "layers": extra_strs,
                "x": x,
                "visible": True,
            }
        if fn == "_FadeBS" and len(args) >= 2:
            slot = _clean_int(args[0], 0)
            alpha = _clean_int(args[1], 0)
            if alpha == 0:
                return {"op": "show", "slot": slot, "character": None, "body": None, "face": None, "x": 0, "visible": False}
            return None
        if fn == "_PlayBGM" and len(args) >= 2:
            track = str(args[1])
            vol = _clean_int(args[4], 100) if len(args) > 4 else 100
            return {"op": "bgm", "action": "play", "track": track, "volume": vol, "fade_ms": 0}
        if fn == "_FadeBGM" and len(args) >= 3:
            dur = _clean_int(args[1], 0)
            vol = _clean_int(args[2], 0)
            return {"op": "bgm", "action": "stop" if vol == 0 else "fade", "track": None, "volume": vol, "fade_ms": dur}
        if fn in ("_StopBGM", "SoundStopAll"):
            return {"op": "bgm", "action": "stop", "track": None, "volume": 0, "fade_ms": 0}
        if full_mode:
            if fn == "_PlaySE":
                strs = [a for a in args if isinstance(a, str)]
                if strs:
                    return {"op": "se", "track": strs[0]}
            if fn == "_PlayStreamSE":
                strs = [a for a in args if isinstance(a, str)]
                if strs:
                    return {"op": "ambient", "action": "play", "track": strs[0]}
            if fn in ("_FadeStreamSE", "_StopStreamSE"):
                return {"op": "ambient", "action": "stop"}
            if fn == "Bgv":
                strs = [a for a in args if isinstance(a, str)]
                return {"op": "bgv", "action": "play" if strs else "stop", "track": strs[0] if strs else None}
            if fn == "clear_bs":
                return {"op": "clear_bs"}
            if fn in ("_QuakeEx", "StartShakingOfWindowSx", "_ShakeBS"):
                return {"op": "fx", "kind": "shake"}
            if fn == "_MoveRepeatBS" and args:
                return {"op": "fx", "kind": "hop", "slot": _clean_int(args[0], 4)}
            if fn == "_Wait" and args:
                ms = _clean_int(args[0], 0)
                if 0 < ms <= 2000:
                    return {"op": "wait", "ms": ms}
            if fn == "SNS":
                strs = [a for a in args if isinstance(a, str)]
                if strs:
                    return {"op": "sns", "speaker": strs[0], "text": strs[1] if len(strs) > 1 else ""}
        return None
    if k == "say":
        node = {"op": "say", "speaker": ev["speaker"], "text": ev["text"], "voice": pending_voice[0]}
        pending_voice[0] = None
        return node
    if full_mode:
        if k == "set_work" and isinstance(ev.get("idx"), int) and isinstance(ev.get("val"), int):
            return {"op": "set_var", "var": f"work_{ev['idx']}", "value": ev["val"]}
        if k == "set_gflag" and isinstance(ev.get("idx"), int) and isinstance(ev.get("val"), int):
            return {"op": "set_var", "var": f"gflag_{ev['idx']}", "value": ev["val"]}
        if k == "call_script" and isinstance(ev.get("script"), str):
            return {"op": "call_script", "script": ev["script"]}
    return None


def events_to_ir(
    events: list[dict[str, Any]],
    stop_at_off: int | None = None,
    full_mode: bool = False,
    prefix_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Reconstruct structured ADV JSON IR (with nested if/choice) from linear VM events."""
    idx_by_off = {ev["off"]: i for i, ev in enumerate(events)}

    def find_idx_at_or_after(target_off: int) -> int:
        if target_off in idx_by_off:
            return idx_by_off[target_off]
        for i, ev in enumerate(events):
            if ev["off"] >= target_off:
                return i
        return len(events)

    def convert_range(start_idx: int, end_idx: int, pending_voice: list[str | None]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        i = start_idx
        while i < end_idx:
            ev = events[i]
            if stop_at_off is not None and ev["off"] >= stop_at_off:
                break

            if ev["kind"] == "call" and ev["func"] in ("_SelectEx", "_Select") and ev.get("choices"):
                choices = ev["choices"]
                j = i + 1
                branch_targets: list[tuple[str, int]] = []
                while j < end_idx and len(branch_targets) < len(choices):
                    jev = events[j]
                    if jev["kind"] == "jcond":
                        lbl_name = f"OPTION_{len(branch_targets)}"
                        lbl_target = None
                        for k in range(j + 1, min(j + 4, end_idx)):
                            if events[k]["kind"] == "jmp":
                                lbl_name = events[k].get("label") or lbl_name
                                lbl_target = events[k]["target"]
                                break
                        if lbl_target is not None:
                            branch_targets.append((lbl_name, lbl_target))
                        j = find_idx_at_or_after(jev["target"])
                        continue
                    j += 1

                if len(branch_targets) == len(choices):
                    sorted_starts = [t for _, t in branch_targets]
                    merge_off = None
                    for b_idx in range(len(sorted_starts)):
                        b_start_i = find_idx_at_or_after(sorted_starts[b_idx])
                        b_limit_i = find_idx_at_or_after(sorted_starts[b_idx + 1]) if b_idx + 1 < len(sorted_starts) else end_idx
                        for k in range(b_start_i, b_limit_i):
                            if events[k]["kind"] == "jmp" and events[k]["target"] > sorted_starts[-1]:
                                merge_off = events[k]["target"]
                                break
                        if merge_off is not None:
                            break
                    if merge_off is None:
                        merge_off = stop_at_off if stop_at_off is not None else events[-1]["off"] + 4

                    options_ir = []
                    for opt_idx, (opt_text, (lbl, b_start_off)) in enumerate(zip(choices, branch_targets)):
                        b_start_i = find_idx_at_or_after(b_start_off)
                        b_end_off = branch_targets[opt_idx + 1][1] if opt_idx + 1 < len(branch_targets) else merge_off
                        b_end_i = find_idx_at_or_after(b_end_off)
                        body_ir = convert_range(b_start_i, b_end_i, [None])
                        options_ir.append({"text": opt_text, "label": lbl, "body": body_ir})

                    out.append({"op": "choice", "options": options_ir})
                    i = find_idx_at_or_after(merge_off)
                    continue

            if ev["kind"] == "jcond":
                else_off = ev["target"]
                else_i = find_idx_at_or_after(else_off)
                merge_off = else_off
                then_end_i = else_i
                if else_i > i + 1 and events[else_i - 1]["kind"] == "jmp":
                    cand_merge = events[else_i - 1]["target"]
                    if cand_merge >= else_off:
                        merge_off = cand_merge
                        then_end_i = else_i - 1
                merge_i = find_idx_at_or_after(merge_off)
                then_ir = convert_range(i + 1, then_end_i, [None])
                else_ir = convert_range(else_i, merge_i, [None]) if merge_i > else_i else []
                out.append({"op": "if", "cond": _cond_to_ir(ev["cond"]), "then": then_ir, "else": else_ir})
                i = merge_i
                continue

            node = _event_to_ir_leaf(ev, pending_voice, full_mode=full_mode, prefix_map=prefix_map)
            if node is not None:
                out.append(node)
            i += 1
        return out

    return convert_range(0, len(events), [None])


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert a decompressed BGI script to ADV JSON IR.")
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--start-off", type=lambda x: int(x, 0), default=0x20C)
    parser.add_argument("--end-off", type=lambda x: int(x, 0), default=None)
    args = parser.parse_args()

    evs = extract_bgi_events(args.input, start_off=args.start_off, end_off=args.end_off)
    ir = {
        "schema_version": "1.0",
        "script": args.input.name,
        "ops": events_to_ir(evs, full_mode=args.full),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(ir['ops'])} IR ops -> {args.out}")


if __name__ == "__main__":
    main()
