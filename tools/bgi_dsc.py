"""Decompress BGI DSC FORMAT 1.00 files (Borland LCG + Canonical Huffman + LZ77)."""

from __future__ import annotations

import argparse
import os
import struct
from pathlib import Path


def _dsc_decrypt_table(raw_table: bytes, key: int) -> list[int]:
    k = key
    lengths = []
    for b in raw_table:
        v0 = 20021 * (k & 0xFFFF)
        v1 = 20021 * (k >> 16)
        v = (v0 >> 16) + 346 * (k & 0xFFFF) + v1
        k = (((v & 0xFFFF) << 16) + (v0 & 0xFFFF) + 1) & 0xFFFFFFFF
        rk = (k >> 16) & 0xFF
        lengths.append((b - rk) & 0xFF)
    return lengths


class _BitReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.bitbuf = 0
        self.bitcnt = 0

    def read_bits(self, n: int) -> int:
        while self.bitcnt < n:
            b = self.data[self.pos] if self.pos < len(self.data) else 0
            self.pos += 1
            self.bitbuf = (self.bitbuf << 8) | b
            self.bitcnt += 8
        self.bitcnt -= n
        val = (self.bitbuf >> self.bitcnt) & ((1 << n) - 1)
        self.bitbuf &= (1 << self.bitcnt) - 1
        return val

    def read_bit(self) -> int:
        if self.bitcnt == 0:
            b = self.data[self.pos] if self.pos < len(self.data) else 0
            self.pos += 1
            self.bitbuf = b
            self.bitcnt = 8
        self.bitcnt -= 1
        val = (self.bitbuf >> self.bitcnt) & 1
        self.bitbuf &= (1 << self.bitcnt) - 1
        return val


def _build_huffman_tree(lengths: list[int]) -> list[dict[str, int | bool]]:
    nodes: list[dict[str, int | bool]] = [{"is_leaf": False, "left": -1, "right": -1, "sym": -1}]
    by_len: dict[int, list[int]] = {}
    max_len = 0
    for sym, length in enumerate(lengths):
        if length > 0:
            by_len.setdefault(length, []).append(sym)
            if length > max_len:
                max_len = length

    level_nodes = [0]
    for depth in range(1, max_len + 1):
        syms = by_len.get(depth, [])
        children: list[int] = []
        for idx in level_nodes:
            left_idx = len(nodes)
            nodes.append({"is_leaf": False, "left": -1, "right": -1, "sym": -1})
            right_idx = len(nodes)
            nodes.append({"is_leaf": False, "left": -1, "right": -1, "sym": -1})
            nodes[idx]["left"] = left_idx
            nodes[idx]["right"] = right_idx
            children.extend([left_idx, right_idx])
        for sym in syms:
            leaf_idx = children.pop(0)
            nodes[leaf_idx]["is_leaf"] = True
            nodes[leaf_idx]["sym"] = sym
        level_nodes = children
    return nodes


def decompress_dsc(data: bytes) -> bytes:
    if data[:16] != b"DSC FORMAT 1.00\x00":
        return data
    key, dec_size, token_count, _ = struct.unpack_from("<4I", data, 16)
    lengths = _dsc_decrypt_table(data[32:544], key)
    tree = _build_huffman_tree(lengths)
    br = _BitReader(data[544:])
    out = bytearray()

    for _ in range(token_count):
        node = 0
        while not tree[node]["is_leaf"]:
            bit = br.read_bit()
            node = int(tree[node]["right"] if bit else tree[node]["left"])
        sym = int(tree[node]["sym"])
        if sym < 256:
            out.append(sym)
        else:
            length = (sym & 0xFF) + 2
            offset = br.read_bits(12) + 2
            start = len(out) - offset
            for j in range(length):
                out.append(out[start + j])

    if len(out) != dec_size:
        raise ValueError(f"Size mismatch: got {len(out)}, expected {dec_size}")
    return bytes(out)


def main() -> None:
    default_work = Path(os.environ.get("BGI_WORK_DIR", "."))
    parser = argparse.ArgumentParser(description="Batch decompress BGI DSC FORMAT 1.00 files.")
    parser.add_argument("--in-dir", type=Path, default=default_work / "unpacked")
    parser.add_argument("--out-dir", type=Path, default=default_work / "decompressed")
    args = parser.parse_args()

    cnt = 0
    for p in sorted(args.in_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(args.in_dir)
        out_p = args.out_dir / rel
        out_p.parent.mkdir(parents=True, exist_ok=True)
        try:
            out_p.write_bytes(decompress_dsc(p.read_bytes()))
            cnt += 1
        except Exception as exc:
            print(f"[WARN] {rel}: {exc}")
    print(f"Decompressed {cnt} files into {args.out_dir}")


if __name__ == "__main__":
    main()
