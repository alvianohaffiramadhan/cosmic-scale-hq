#!/usr/bin/env python3
"""Kaggle GPU render runner with auto-resume and preview contact sheet.

Features:
- Ready for Kaggle GPU (2x Tesla T4) using Blender EEVEE Next.
- Auto-resume: skips any frame PNG that already exists and is non-empty.
- Output defaults to ``/kaggle/working/frames/`` (configurable).
- ``--preview`` renders 8 representative key frames (seconds 2, 6, 11, 18,
  25, 33, 40, 44) and stitches them into ``contact_sheet.jpg`` for mobile QC.

Usage inside Blender:
    blender --background --python scripts/render_kaggle.py -- --preview
    blender --background --python scripts/render_kaggle.py -- --output-dir /kaggle/working/frames

Or directly with Python (spawns Blender automatically if bpy is unavailable):
    python3 scripts/render_kaggle.py --preview
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

FPS = 24
TOTAL_FRAMES = 1080  # 45 seconds @ 24 FPS
DEFAULT_OUTPUT_DIR = Path("/kaggle/working/frames")
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BLEND = ROOT_DIR / "output" / "cosmic_scale.blend"
DEFAULT_TEXTURES_DIR = ROOT_DIR / "assets" / "textures"

# Representative QC preview timestamps (seconds) and scale labels
PREVIEW_MOMENTS: List[Tuple[int, str]] = [
    (2, "0,02 m - Kelereng Kaca"),
    (6, "120 m - Pencakar Langit"),
    (11, "100 km - Garis Karman"),
    (18, "12.742 km - Bumi"),
    (25, "1,39 Jt km - Matahari"),
    (33, "12 Miliar km - Tata Surya"),
    (40, "100.000 ly - Bima Sakti"),
    (44, "Alam Semesta Teramati"),
]


def sec_to_frame(seconds: float) -> int:
    return max(1, min(TOTAL_FRAMES, int(round(seconds * FPS)) + 1))


def frame_path(output_dir: Path, frame_num: int) -> Path:
    return output_dir / f"frame_{frame_num:04d}.png"


def is_frame_complete(path: Path, min_bytes: int = 1024) -> bool:
    return path.is_file() and path.stat().st_size >= min_bytes


def build_contact_sheet(
    items: List[Tuple[Path, int, str]],
    output_path: Path,
    cols: int = 4,
    thumb_w: int = 360,
    thumb_h: int = 640,
) -> Optional[Path]:
    """Combine rendered preview key frames into one mobile-friendly contact_sheet.jpg."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("[render_kaggle] [WARN] Pillow not installed; skipping contact_sheet.jpg generation.")
        return None

    if not items:
        return None

    rows = (len(items) + cols - 1) // cols
    pad = 16
    header_h = 48
    label_h = 36
    sheet_w = cols * thumb_w + (cols + 1) * pad
    sheet_h = header_h + rows * (thumb_h + label_h) + (rows + 1) * pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (8, 10, 16))
    draw = ImageDraw.Draw(sheet)

    try:
        font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
        font_label = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    except OSError:
        font_title = ImageFont.load_default()
        font_label = ImageFont.load_default()

    draw.text(
        (pad, 14),
        "COSMIC SCALE HQ  |  QC Preview Contact Sheet (1080x1920 @ 24fps)",
        fill=(232, 212, 162),
        font=font_title,
    )

    for idx, (img_path, sec, label) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (thumb_w + pad)
        y0 = header_h + pad + r * (thumb_h + label_h + pad)

        if img_path.is_file():
            try:
                with Image.open(img_path) as im:
                    thumb = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                sheet.paste(thumb, (x0, y0))
            except Exception as exc:
                draw.rectangle((x0, y0, x0 + thumb_w, y0 + thumb_h), fill=(40, 12, 12))
                draw.text((x0 + 12, y0 + 12), f"Err: {exc}", fill=(255, 160, 160), font=font_label)
        else:
            draw.rectangle((x0, y0, x0 + thumb_w, y0 + thumb_h), fill=(24, 26, 36))
            draw.text((x0 + 12, y0 + 12), "Missing frame", fill=(180, 180, 200), font=font_label)

        draw.rectangle((x0, y0, x0 + thumb_w, y0 + thumb_h), outline=(65, 72, 92), width=1)
        draw.text((x0 + 6, y0 + thumb_h + 8), f"t={sec:02d}s  {label}", fill=(225, 228, 236), font=font_label)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92, optimize=True)
    print(f"[render_kaggle] Contact sheet saved: {output_path}")
    return output_path


def run_blender_render(args: argparse.Namespace) -> int:
    """Execute rendering inside Blender's Python runtime."""
    import bpy

    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load existing .blend or generate scene on the fly
    blend_path: Path = args.blend_file
    if not args.rebuild and blend_path.is_file():
        print(f"[render_kaggle] Loading scene: {blend_path}")
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    else:
        print("[render_kaggle] Building scene via scripts/generate_scene.py ...")
        scripts_dir = str(ROOT_DIR / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import generate_scene  # type: ignore

        generate_scene.build_scene(
            textures_dir=args.textures_dir,
            output_blend=blend_path,
            samples=args.samples,
        )

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    if args.samples and hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = args.samples

    if args.preview:
        targets = [(sec_to_frame(sec), sec, label) for sec, label in PREVIEW_MOMENTS]
        print(f"[render_kaggle] PREVIEW mode: rendering {len(targets)} key frames -> {output_dir}")
    else:
        start = max(1, args.start_frame)
        end = min(TOTAL_FRAMES, args.end_frame)
        targets = [(f, (f - 1) / FPS, "") for f in range(start, end + 1)]
        print(f"[render_kaggle] FULL mode: frames {start}..{end} ({len(targets)} total) -> {output_dir}")

    rendered = 0
    skipped = 0
    t_start = time.time()
    contact_items: List[Tuple[Path, int, str]] = []

    for idx, (frame_num, sec, label) in enumerate(targets, start=1):
        out_file = frame_path(output_dir, frame_num)
        contact_items.append((out_file, int(round(sec)), label))

        if not args.force and is_frame_complete(out_file):
            skipped += 1
            print(f"  [{idx}/{len(targets)}] SKIP frame {frame_num:04d} (t={sec:.1f}s) — already exists")
            continue

        f_t0 = time.time()
        scene.frame_set(frame_num)
        scene.render.filepath = str(out_file)
        bpy.ops.render.render(write_still=True)
        dt = time.time() - f_t0
        rendered += 1
        print(f"  [{idx}/{len(targets)}] DONE frame {frame_num:04d} (t={sec:.1f}s) in {dt:.2f}s -> {out_file.name}")

    total_dt = time.time() - t_start
    print(f"[render_kaggle] Finished: {rendered} rendered, {skipped} skipped, elapsed {total_dt:.1f}s")

    if args.preview:
        sheet_path = args.contact_sheet or (output_dir.parent / "contact_sheet.jpg")
        build_contact_sheet(contact_items, sheet_path)

    return 0


def parse_args(argv: List[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    elif "bpy" in sys.modules:
        argv = []
    else:
        argv = argv[1:]

    parser = argparse.ArgumentParser(description="Render Cosmic Scale HQ frames on Kaggle GPU with auto-resume.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output folder for PNG frames (default: /kaggle/working/frames/).",
    )
    parser.add_argument(
        "--blend-file",
        type=Path,
        default=DEFAULT_BLEND,
        help="Path to cosmic_scale.blend (generated automatically if missing).",
    )
    parser.add_argument(
        "--textures-dir",
        type=Path,
        default=DEFAULT_TEXTURES_DIR,
        help="Path to downloaded NASA/Solar System Scope textures.",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Render only 8 key frames (s=2,6,11,18,25,33,40,44) and create contact_sheet.jpg.",
    )
    parser.add_argument(
        "--contact-sheet",
        type=Path,
        default=None,
        help="Custom output path for contact_sheet.jpg in --preview mode.",
    )
    parser.add_argument(
        "--start-frame",
        type=int,
        default=1,
        help="First frame index for full render (default: 1).",
    )
    parser.add_argument(
        "--end-frame",
        type=int,
        default=TOTAL_FRAMES,
        help=f"Last frame index for full render (default: {TOTAL_FRAMES}).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=32,
        help="EEVEE Next sample count (default: 32).",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Force rebuilding the .blend scene before rendering.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-render frames even if PNG files already exist (disables auto-resume).",
    )
    parser.add_argument(
        "--blender-bin",
        type=str,
        default=os.environ.get("BLENDER_BIN", "blender"),
        help="Blender executable name or path (default: blender).",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args(sys.argv)

    # If executed inside Blender, render directly
    if "bpy" in sys.modules:
        return run_blender_render(args)

    # Otherwise, delegate to Blender subprocess (convenient 1-line CLI usage)
    blender = shutil.which(args.blender_bin)
    if blender is None:
        print(
            f"[render_kaggle] ERROR: Blender binary '{args.blender_bin}' not found in PATH.\n"
            "Install Blender 4.2+ (or set BLENDER_BIN=/path/to/blender) and retry."
        )
        return 1

    pass_args = sys.argv[1:]
    cmd = [blender, "--background", "--python", str(Path(__file__).resolve()), "--"] + pass_args
    print(f"[render_kaggle] Launching: {' '.join(cmd)}")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
