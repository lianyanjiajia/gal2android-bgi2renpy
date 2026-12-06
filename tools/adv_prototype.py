"""Local ADV JSON IR runtime (CLI + headless verifier + standalone HTML5 prototype)."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _strip_ruby(text: str) -> str:
    return re.sub(r"<R([^>]+)>(.*?)</R>", r"\2(\1)", text)


@dataclass
class AdvRuntime:
    flags: dict[str, int] = field(default_factory=lambda: {"sys_flag_0": 1})
    choices_queue: list[int] = field(default_factory=list)
    interactive: bool = False

    current_bg: str | None = None
    current_bgm: str | None = None
    slots: dict[int, dict[str, Any]] = field(default_factory=dict)
    dialogue_log: list[dict[str, Any]] = field(default_factory=list)
    events_executed: int = 0
    branches_taken: list[str] = field(default_factory=list)

    def _eval_cond(self, cond: dict[str, Any]) -> bool:
        lhs = self.flags.get(cond["var"], 0)
        rhs = cond["value"]
        op = cond["op"]
        if op == "==":
            return lhs == rhs
        if op == "!=":
            return lhs != rhs
        if op == "<":
            return lhs < rhs
        if op == "<=":
            return lhs <= rhs
        if op == ">":
            return lhs > rhs
        if op == ">=":
            return lhs >= rhs
        raise ValueError(f"Unsupported condition op: {op}")

    def run(self, ir: dict[str, Any]) -> None:
        self._exec_block(ir["ops"])

    def _exec_block(self, ops: list[dict[str, Any]]) -> None:
        for node in ops:
            self.events_executed += 1
            op = node["op"]
            if op == "bg":
                self.current_bg = node["image"]
            elif op == "bgm":
                self.current_bgm = node.get("track") if node.get("action") == "play" else None
            elif op == "show":
                slot = node["slot"]
                if node.get("visible", True):
                    self.slots[slot] = {
                        "character": node.get("character"),
                        "body": node.get("body"),
                        "face": node.get("face"),
                        "x": node.get("x", 0),
                    }
                else:
                    self.slots.pop(slot, None)
            elif op == "say":
                entry = {
                    "speaker": node.get("speaker"),
                    "text": _strip_ruby(node["text"]),
                    "voice": node.get("voice"),
                    "bg": self.current_bg,
                    "bgm": self.current_bgm,
                }
                self.dialogue_log.append(entry)
                if self.interactive:
                    spk = entry["speaker"] or "Narration"
                    print(f"{spk}: {entry['text']}")
                    input()
            elif op == "if":
                taken = self._eval_cond(node["cond"])
                self.branches_taken.append(f"if:{node['cond']['var']}={taken}")
                self._exec_block(node["then"] if taken else node["else"])
            elif op == "choice":
                options = node["options"]
                if self.interactive:
                    for idx, opt in enumerate(options):
                        print(f"  [{idx}] {opt['text']}")
                    sel = int(input("Select index: ").strip() or "0")
                else:
                    sel = self.choices_queue.pop(0) if self.choices_queue else 0
                chosen = options[sel]
                self.branches_taken.append(f"choice:{chosen['text']}")
                self._exec_block(chosen["body"])


def build_html_prototype(ir_path: Path, out_html: Path) -> None:
    ir_text = ir_path.read_text(encoding="utf-8")
    html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>BGI -> JSON IR Prototype</title>
<style>
  body {{ margin: 0; font-family: sans-serif; background: #10131a; color: #f2f4f8; display: flex; flex-direction: column; height: 100vh; }}
  header {{ padding: 8px 16px; background: #191f2b; display: flex; gap: 16px; align-items: center; font-size: 13px; }}
  #stage {{ position: relative; flex: 1; display: flex; align-items: center; justify-content: center; }}
  #dialog-box {{ position: absolute; bottom: 16px; width: min(920px, 94vw); background: rgba(12, 16, 24, 0.92); border: 1px solid #445370; border-radius: 10px; padding: 16px 20px; cursor: pointer; }}
  #choices {{ position: absolute; inset: 0; background: rgba(0,0,0,0.62); display: none; flex-direction: column; gap: 12px; align-items: center; justify-content: center; }}
</style>
</head>
<body>
<header><strong>BGI -&gt; JSON IR Prototype</strong><span id="bgm-label"></span><button onclick="restart()">Restart</button></header>
<div id="stage">
  <div id="choices"></div>
  <div id="dialog-box" onclick="nextStep()"><div id="speaker"></div><div id="text">Click to start</div></div>
</div>
<script>
const IR = {ir_text};
let frames = [];
function nextStep() {{
  while (frames.length > 0) {{
    const top = frames[frames.length - 1];
    if (top.idx >= top.ops.length) {{ frames.pop(); continue; }}
    const node = top.ops[top.idx++];
    if (node.op === 'say') {{
      document.getElementById('speaker').textContent = node.speaker || '';
      document.getElementById('text').textContent = node.text;
      return;
    }} else if (node.op === 'choice') {{
      const box = document.getElementById('choices');
      box.innerHTML = '';
      node.options.forEach(o => {{
        const b = document.createElement('button');
        b.textContent = o.text;
        b.onclick = () => {{ box.style.display = 'none'; frames.push({{ops: o.body, idx: 0}}); nextStep(); }};
        box.appendChild(b);
      }});
      box.style.display = 'flex';
      return;
    }}
  }}
}}
function restart() {{ frames = [{{ops: IR.ops, idx: 0}}]; nextStep(); }}
restart();
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run or export an ADV JSON IR script.")
    parser.add_argument("ir", type=Path)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--flag0", type=int, default=1)
    parser.add_argument("--choice", type=int, default=0)
    parser.add_argument("--build-html", type=Path, default=None)
    args = parser.parse_args()

    ir = json.loads(args.ir.read_text(encoding="utf-8"))
    if args.build_html:
        build_html_prototype(args.ir, args.build_html)
        print(f"Built HTML prototype: {args.build_html}")

    rt = AdvRuntime(flags={"sys_flag_0": args.flag0}, choices_queue=[args.choice], interactive=args.interactive)
    rt.run(ir)
    print(f"Trace complete: executed={rt.events_executed}, dialogue_lines={len(rt.dialogue_log)}")


if __name__ == "__main__":
    main()
