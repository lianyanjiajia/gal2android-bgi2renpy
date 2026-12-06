"""Extract and compress all referenced BGI images (WebP) and audio (OGG) for Ren'Py."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from bgi_audio import bgi_audio_to_ogg
from bgi_decompiler import extract_bgi_events


def sanitized_id(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", name).lower()
    if not s or s[0].isdigit():
        s = "id_" + s
    return s


def collect_needed_assets(work_dir: Path, anim_tables: dict[str, Any]) -> dict[str, set[str]]:
    dec_dir = work_dir / "decompressed"
    sets = anim_tables.get("sets", {})

    bgs: set[str] = {"black", "white"}
    bs_bodies: set[str] = set()
    bs_layers: set[str] = set()
    bgms: set[str] = set()
    ses: set[str] = set()
    bgvs: set[str] = set()
    voices: set[str] = set()

    for d in sorted(dec_dir.iterdir()):
        if not d.is_dir() or not d.name.startswith("data01"):
            continue
        for p in sorted(d.iterdir()):
            if not p.is_file():
                continue
            try:
                events = extract_bgi_events(p, start_off=0x20C)
            except Exception:
                continue
            for ev in events:
                if ev["kind"] != "call":
                    continue
                fn = ev["func"]
                args = ev["args"]
                if fn == "_DrawScene" and args:
                    bgs.add(str(args[0]).lower())
                elif fn == "_DrawBS" and len(args) >= 2:
                    idx = 1 if (len(args) >= 3 and isinstance(args[0], int) and isinstance(args[1], int) and isinstance(args[2], str)) else 0
                    body = str(args[idx + 1]).lower()
                    bs_bodies.add(body)
                    for extra in args[idx + 2 :]:
                        if isinstance(extra, str):
                            ex = extra.lower()
                            if ex in sets:
                                bs_layers.update(sets[ex])
                            else:
                                bs_layers.add(ex)
                elif fn == "_PlayBGM" and len(args) >= 2:
                    bgms.add(str(args[1]).lower())
                elif fn in ("_PlaySE", "_PlayStreamSE"):
                    for a in args:
                        if isinstance(a, str):
                            ses.add(a.lower())
                            break
                elif fn == "Bgv":
                    for a in args:
                        if isinstance(a, str):
                            bgvs.add(a.lower())
                            break
                elif fn == "_PlayVoice":
                    for a in args:
                        if isinstance(a, str):
                            voices.add(a.lower())
                            break

    return {
        "bgs": bgs,
        "bs_bodies": bs_bodies,
        "bs_layers": bs_layers,
        "bgms": bgms,
        "ses": ses,
        "bgvs": bgvs,
        "voices": voices,
    }


def _iter_arc_entries(arc_path: Path):
    with arc_path.open("rb") as f:
        hdr = f.read(16)
        if len(hdr) < 16 or hdr[:12] != b"BURIKO ARC20":
            return
        cnt = struct.unpack_from("<I", hdr, 12)[0]
        dir_b = f.read(cnt * 128)
        base_off = 16 + cnt * 128
        for i in range(cnt):
            name = dir_b[i * 128 : i * 128 + 96].split(b"\x00", 1)[0].decode("cp932", errors="replace")
            off, sz = struct.unpack_from("<2I", dir_b, i * 128 + 96)
            yield name, base_off + off, sz


def extract_audio(arch_dir: Path, needed: dict[str, set[str]], out_audio_dir: Path) -> dict[str, int]:
    bgm_dir = out_audio_dir / "bgm"
    se_dir = out_audio_dir / "se"
    bgv_dir = out_audio_dir / "bgv"
    voice_dir = out_audio_dir / "voice"
    for d in (bgm_dir, se_dir, bgv_dir, voice_dir):
        d.mkdir(parents=True, exist_ok=True)

    counts = {"bgm": 0, "se": 0, "bgv": 0, "voice": 0, "skipped": 0}
    arc_list = sorted(arch_dir.glob("data03*.arc")) + sorted(arch_dir.glob("data04*.arc"))
    for arc in arc_list:
        with arc.open("rb") as f:
            hdr = f.read(16)
            if len(hdr) < 16 or hdr[:12] != b"BURIKO ARC20":
                continue
            cnt = struct.unpack_from("<I", hdr, 12)[0]
            dir_b = f.read(cnt * 128)
            base_off = 16 + cnt * 128
            for i in range(cnt):
                name = dir_b[i * 128 : i * 128 + 96].split(b"\x00", 1)[0].decode("cp932", errors="replace")
                key = name.lower()
                target_dir = None
                bucket = None
                if key in needed["bgms"]:
                    target_dir, bucket = bgm_dir, "bgm"
                elif key in needed["ses"]:
                    target_dir, bucket = se_dir, "se"
                elif key in needed["bgvs"]:
                    target_dir, bucket = bgv_dir, "bgv"
                elif key in needed["voices"]:
                    target_dir, bucket = voice_dir, "voice"
                if target_dir is None:
                    continue
                dst = target_dir / f"{key}.ogg"
                if dst.exists() and dst.stat().st_size > 0:
                    counts["skipped"] += 1
                    continue
                off, sz = struct.unpack_from("<2I", dir_b, i * 128 + 96)
                f.seek(base_off + off)
                ogg = bgi_audio_to_ogg(f.read(sz))
                if ogg:
                    dst.write_bytes(ogg)
                    counts[bucket] += 1
    return counts


def _convert_png_to_webp(
    raw_path: Path,
    role: str,
    key: str,
    dst_path: Path,
    anim_defs: dict[str, dict[str, int]],
) -> tuple[str, str, list[int] | None, str | None]:
    try:
        png_path = raw_path.with_suffix(".png")
        if not png_path.exists():
            cand = raw_path.parent / f"{raw_path.name}.png"
            if cand.exists():
                png_path = cand
            elif raw_path.exists() and raw_path.read_bytes()[:4] == b"\x89PNG":
                png_path = raw_path
            else:
                return role, key, None, f"Missing PNG output for {raw_path.name}"

        with Image.open(png_path) as im:
            if role == "bg":
                out_im = ImageOps.fit(im.convert("RGB"), (1280, 720), Image.Resampling.LANCZOS)
                out_im.save(dst_path, format="WEBP", quality=82, method=4)
                size_info = [1280, 720]
            elif role == "body":
                w, h = max(1, im.width // 2), max(1, im.height // 2)
                out_im = im.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
                out_im.save(dst_path, format="WEBP", quality=85, method=4)
                size_info = [w, h]
            else:
                rows = anim_defs.get(key, {}).get("rows", 1)
                if rows <= 1 and im.height >= 1600 and im.height % 3 == 0:
                    rows = 3
                work_im = im.crop((0, 0, im.width, im.height // rows)) if rows > 1 else im
                w, h = max(1, work_im.width // 2), max(1, work_im.height // 2)
                out_im = work_im.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
                out_im.save(dst_path, format="WEBP", quality=85, method=4)
                size_info = [w, h]

        png_path.unlink(missing_ok=True)
        raw_path.unlink(missing_ok=True)
        return role, key, size_info, None
    except Exception as exc:
        return role, key, None, str(exc)


def _convert_batch(
    img_convert: Path,
    batch: list[tuple[Path, str, str, Path]],
    td_path: Path,
    anim_defs: dict[str, dict[str, int]],
) -> list[tuple[str, str, list[int] | None, str | None]]:
    raw_files = [str(raw_p) for raw_p, _, _, _ in batch]
    subprocess.run([str(img_convert), "-t", "png", *raw_files], cwd=str(td_path), capture_output=True)
    return [_convert_png_to_webp(raw_p, role, key, dst, anim_defs) for raw_p, role, key, dst in batch]


def extract_images(
    game_root: Path,
    work_dir: Path,
    img_convert: Path,
    needed: dict[str, set[str]],
    anim_tables: dict[str, Any],
    out_images_dir: Path,
) -> tuple[dict[str, int], dict[str, list[int]]]:
    out_images_dir.mkdir(parents=True, exist_ok=True)
    bs_dir = out_images_dir / "bs"
    bs_dir.mkdir(parents=True, exist_ok=True)

    anim_defs = anim_tables.get("animations", {})
    bs_sizes_path = work_dir / "ir_output/bs_sizes.json"
    bs_sizes: dict[str, list[int]] = {}
    if bs_sizes_path.exists():
        bs_sizes = json.loads(bs_sizes_path.read_text(encoding="utf-8"))

    for name, color in [("black", (0, 0, 0)), ("white", (255, 255, 255))]:
        p = out_images_dir / f"bg {sanitized_id(name)}.webp"
        if not p.exists():
            Image.new("RGB", (1280, 720), color).save(p, format="WEBP", quality=80)

    counts = {"bg": 0, "body": 0, "layer": 0, "skipped": 0, "errors": 0}
    arch_dir = game_root / "Archive"
    arc_list = sorted(arch_dir.glob("data02*.arc"))
    if (game_root / "sysgrp.arc").exists():
        arc_list.append(game_root / "sysgrp.arc")

    for arc in arc_list:
        tasks: list[tuple[str, str, str, int, int, Path]] = []
        for entry_name, abs_off, sz in _iter_arc_entries(arc):
            key = entry_name.lower()
            if key in needed["bgs"] and arc.name not in ("data02300.arc", "data02310.arc"):
                role = "bg"
                dst = out_images_dir / f"bg {sanitized_id(key)}.webp"
            elif key in needed["bs_bodies"]:
                role = "body"
                dst = bs_dir / f"{sanitized_id(key)}.webp"
            elif key in needed["bs_layers"]:
                role = "layer"
                dst = bs_dir / f"{sanitized_id(key)}.webp"
            elif key in needed["bgs"]:
                role = "bg"
                dst = out_images_dir / f"bg {sanitized_id(key)}.webp"
            else:
                continue

            if dst.exists() and dst.stat().st_size > 0:
                if role in ("body", "layer") and sanitized_id(key) not in bs_sizes:
                    with Image.open(dst) as ex_im:
                        bs_sizes[sanitized_id(key)] = [ex_im.width, ex_im.height]
                counts["skipped"] += 1
                continue
            tasks.append((role, key, entry_name, abs_off, sz, dst))

        if not tasks:
            continue

        print(f"Processing {arc.name}: {len(tasks)} images...")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            jobs: list[tuple[Path, str, str, Path]] = []
            with arc.open("rb") as f:
                for idx, (role, key, _entry_name, abs_off, sz, dst) in enumerate(tasks):
                    f.seek(abs_off)
                    raw_file = td_path / f"{idx:05d}_{sanitized_id(key)}"
                    raw_file.write_bytes(f.read(sz))
                    jobs.append((raw_file, role, key, dst))

            chunks = [jobs[k : k + 40] for k in range(0, len(jobs), 40)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                futs = [ex.submit(_convert_batch, img_convert, ch, td_path, anim_defs) for ch in chunks]
                for fut in concurrent.futures.as_completed(futs):
                    for role, key, sz_info, err in fut.result():
                        if err:
                            counts["errors"] += 1
                            if counts["errors"] <= 10:
                                print(f"  [WARN] {key}: {err}")
                        else:
                            counts[role] += 1
                            if role in ("body", "layer") and sz_info:
                                bs_sizes[sanitized_id(key)] = sz_info

    bs_sizes_path.parent.mkdir(parents=True, exist_ok=True)
    bs_sizes_path.write_text(json.dumps(bs_sizes, ensure_ascii=False, indent=2), encoding="utf-8")
    return counts, bs_sizes


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract and compress BGI game assets for Ren'Py.")
    parser.add_argument("--game-dir", type=Path, default=Path(os.environ.get("BGI_GAME_DIR", "./game_src")))
    parser.add_argument("--work-dir", type=Path, default=Path(os.environ.get("BGI_WORK_DIR", ".")))
    parser.add_argument("--image-convert", type=Path, default=Path(os.environ.get("GARBRO_IMAGE_CONVERT", "Image.Convert.exe")))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--audio-only", action="store_true")
    parser.add_argument("--images-only", action="store_true")
    args = parser.parse_args()

    anim_tables = json.loads((args.work_dir / "ir_output/anim_tables.json").read_text(encoding="utf-8"))
    needed = collect_needed_assets(args.work_dir, anim_tables)
    print(
        f"Manifest: bgs={len(needed['bgs'])}, bs_bodies={len(needed['bs_bodies'])}, "
        f"bs_layers={len(needed['bs_layers'])}, bgms={len(needed['bgms'])}, "
        f"ses={len(needed['ses'])}, bgvs={len(needed['bgvs'])}, voices={len(needed['voices'])}"
    )
    if args.dry_run:
        return

    rpy_game = args.work_dir / "renpy_prototype/game"
    if not args.images_only:
        aud_counts = extract_audio(args.game_dir / "Archive", needed, rpy_game / "audio")
        print("Audio extraction:", aud_counts)

    if not args.audio_only:
        img_counts, _ = extract_images(args.game_dir, args.work_dir, args.image_convert, needed, anim_tables, rpy_game / "images")
        print("Image extraction:", img_counts)


if __name__ == "__main__":
    main()
