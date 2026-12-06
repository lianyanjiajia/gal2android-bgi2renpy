"""Extract BGI `bw  ` audio files into standard .ogg files."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path


def bgi_audio_to_ogg(data: bytes) -> bytes | None:
    if len(data) < 0x44:
        return None
    hdr_size = struct.unpack_from("<I", data, 0)[0]
    if data[4:8] != b"bw  ":
        return None
    if hdr_size >= len(data) or data[hdr_size : hdr_size + 4] != b"OggS":
        return None
    return data[hdr_size:]


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert unpacked BGI bw audio files to .ogg.")
    parser.add_argument("in_dir", type=Path)
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    cnt = 0
    for f in sorted(args.in_dir.iterdir()):
        if f.is_file():
            ogg = bgi_audio_to_ogg(f.read_bytes())
            if ogg:
                (args.out_dir / f"{f.name.lower()}.ogg").write_bytes(ogg)
                cnt += 1
    print(f"Extracted {cnt} .ogg files to {args.out_dir}")


if __name__ == "__main__":
    main()
