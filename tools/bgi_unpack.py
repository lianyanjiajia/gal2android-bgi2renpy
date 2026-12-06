"""Inspect and unpack BGI / Ethornell BURIKO ARC20 archives."""

from __future__ import annotations

import argparse
import os
import struct
from pathlib import Path


def inspect_arc(path: Path) -> None:
    data = path.read_bytes()
    magic = data[:12]
    if magic != b"BURIKO ARC20":
        print(f"[SKIP] {path.name}: magic={magic!r}")
        return
    count = struct.unpack_from("<I", data, 12)[0]
    print(f"=== {path.name} (size={len(data)}, count={count}) ===")
    data_base = 16 + count * 128
    for i in range(count):
        off = 16 + i * 128
        entry = data[off : off + 128]
        name = entry[:96].split(b"\x00", 1)[0].decode("cp932", errors="replace")
        offset, size, unk1, unk2 = struct.unpack_from("<4I", entry, 96)
        if i < 15 or i == count - 1:
            abs_off = data_base + offset
            sample = data[abs_off : abs_off + 16]
            print(
                f"  [{i:3d}] {name:28s} off={offset:8d} size={size:8d} "
                f"unk=({unk1},{unk2}) head={sample!r}"
            )


def unpack_arc(path: Path, out_dir: Path) -> list[Path]:
    data = path.read_bytes()
    if data[:12] != b"BURIKO ARC20":
        raise ValueError(f"Unsupported magic in {path}: {data[:12]!r}")
    count = struct.unpack_from("<I", data, 12)[0]
    data_base = 16 + count * 128
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    for i in range(count):
        off = 16 + i * 128
        entry = data[off : off + 128]
        name = entry[:96].split(b"\x00", 1)[0].decode("cp932", errors="replace")
        offset, size = struct.unpack_from("<2I", entry, 96)
        abs_off = data_base + offset
        blob = data[abs_off : abs_off + size]
        target = out_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        extracted.append(target)
    return extracted


def main() -> None:
    default_work = Path(os.environ.get("BGI_WORK_DIR", "."))
    parser = argparse.ArgumentParser(description="Inspect or unpack BGI BURIKO ARC20 archives.")
    parser.add_argument("mode", choices=["inspect", "unpack"], default="inspect", nargs="?")
    parser.add_argument("--raw-dir", type=Path, default=default_work / "raw_arc")
    parser.add_argument("--out-dir", type=Path, default=default_work / "unpacked")
    args = parser.parse_args()

    arcs = sorted(args.raw_dir.glob("*.arc"))
    for arc in arcs:
        if args.mode == "inspect":
            inspect_arc(arc)
        else:
            files = unpack_arc(arc, args.out_dir / arc.stem)
            print(f"Unpacked {arc.name} -> {len(files)} files")


if __name__ == "__main__":
    main()
