"""Disassemble BGI BurikoCompiledScriptVer1.00 bytecode into structured instructions."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

OP_INFO = {
    0x00: ("PUSH_INT", 1),
    0x01: ("PUSH_OFF", 1),
    0x02: ("PUSH_MEM", 1),
    0x03: ("PUSH_STR", 1),
    0x04: ("PUSH_VAR4", 1),
    0x05: ("PUSH_VAR5", 1),
    0x06: ("CALL_06", 1),
    0x07: ("OP_07", 1),
    0x08: ("LOAD", 1),
    0x09: ("STORE", 1),
    0x0A: ("STORE_OP", 1),
    0x10: ("PUSH_SP", 0),
    0x11: ("POP_SP", 0),
    0x12: ("PUSH_BP", 0),
    0x13: ("POP_BP", 0),
    0x14: ("OP_14", 0),
    0x15: ("OP_15", 0),
    0x16: ("JMP", 0),
    0x17: ("JCMP_LBL", 1),
    0x18: ("JMP_18", 0),
    0x19: ("JCOND", 1),
    0x1A: ("JNZ_1A", 0),
    0x1B: ("RET", 0),
    0x1C: ("CALL_EXT", 0),
    0x1D: ("CALL_IND", 0),
    0x1E: ("ENTER_1E", 0),
    0x1F: ("END_1F", 0),
    0x20: ("ADD", 0),
    0x21: ("SUB", 0),
    0x22: ("MUL", 0),
    0x23: ("DIV", 0),
    0x24: ("MOD", 0),
    0x25: ("AND", 0),
    0x26: ("OR", 0),
    0x27: ("XOR", 0),
    0x28: ("NOT", 0),
    0x29: ("SHL", 0),
    0x2A: ("SHR", 0),
    0x2B: ("NEG", 0),
    0x30: ("EQ", 0),
    0x31: ("NE", 0),
    0x32: ("LE", 0),
    0x33: ("GE", 0),
    0x34: ("LT", 0),
    0x35: ("GT", 0),
    0x38: ("LAND", 0),
    0x39: ("LOR", 0),
    0x3A: ("LNOT", 0),
    0x3F: ("SYSCALL", 2),
    0x7F: ("LINE", 2),
}


def decode_script(path: Path) -> list[tuple[int, int, str, list]]:
    data = path.read_bytes()
    if not data.startswith(b"BurikoCompiledScriptVer1.00\x00"):
        raise ValueError(f"Not a BurikoCompiledScriptVer1.00 file: {path}")
    cs = 28 + struct.unpack_from("<I", data, 28)[0]

    def read_str(rel: int) -> str:
        abs_off = cs + rel
        end = data.index(b"\x00", abs_off)
        return data[abs_off:end].decode("cp932", errors="replace")

    code_end = len(data) - cs
    pos = 0
    insns: list[tuple[int, int, str, list]] = []
    while pos < code_end:
        op = struct.unpack_from("<I", data, cs + pos)[0]
        if op in OP_INFO:
            name, argc = OP_INFO[op]
            args = [struct.unpack_from("<i" if op == 0 else "<I", data, cs + pos + 4 * (i + 1))[0] for i in range(argc)]
            if op == 3:
                if args[0] < code_end:
                    code_end = min(code_end, args[0])
                insns.append((pos, op, name, [read_str(args[0])]))
            elif op == 0x7F:
                if args[0] < code_end:
                    code_end = min(code_end, args[0])
                insns.append((pos, op, name, [read_str(args[0]), args[1]]))
            else:
                insns.append((pos, op, name, args))
            pos += 4 * (1 + argc)
        elif 0x80 <= op <= 0x3FF:
            insns.append((pos, op, f"SYS_{op:03X}", []))
            pos += 4
        else:
            insns.append((pos, op, f"UNK_{op:08X}", []))
            pos += 4
    return insns


def main() -> None:
    parser = argparse.ArgumentParser(description="Disassemble a decompressed BGI script.")
    parser.add_argument("script", type=Path)
    parser.add_argument("--limit", type=int, default=120)
    args = parser.parse_args()

    insns = decode_script(args.script)
    print(f"Decoded {len(insns)} instructions in {args.script.name}")
    for off, op, name, op_args in insns[: args.limit]:
        if op == 0 and op_args == [0]:
            continue
        print(f"  {off:05x}: {name:12s} {op_args}")


if __name__ == "__main__":
    main()
