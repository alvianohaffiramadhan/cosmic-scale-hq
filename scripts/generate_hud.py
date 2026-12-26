#!/usr/bin/env python3
"""Generate transparent 9:16 HUD, hook badge, and tadabbur overlays using Pillow.

Outputs:
- ``output/hook_badge.png`` (1080x1920 RGBA) — horizontal badge strip
  ``[Antigravity] + [Blender] + [NASA]`` in top safe zone (180 px from top).
  Automatically falls back to minimalist text badges if PNG logos are missing.
- ``output/hud_frames/hud_%04d.png`` (1080x1920 RGBA, 1080 frames @ 24 FPS):
  - Thin scale ruler & Indonesian scale label in bottom safe zone (320 px from bottom).
  - Calm gold-white tadabbur reflection overlay at center screen from
    t=39.5s to t=43.5s (no background box, 0.8s fade-in, 0.5s fade-out).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1080
HEIGHT = 1920
FPS = 24
DURATION_SECONDS = 45
TOTAL_FRAMES = FPS * DURATION_SECONDS  # 1080

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOGOS_DIR = ROOT_DIR / "assets" / "logos"
DEFAULT_OUTPUT_DIR = ROOT_DIR / "output"

# Safe zones (pixels from respective edge)
TOP_SAFE_PX = 180
BOTTOM_SAFE_PX = 320

# Scale timeline (start_s, end_s, Indonesian scale label)
SCALE_SEGMENTS: List[Tuple[float, float, str]] = [
    (0.0, 4.0, "0,02 m — Kelereng Kaca"),
    (4.0, 9.0, "120 m — Gedung Pencakar Langit"),
    (9.0, 15.0, "100 km — Garis Kármán"),
    (15.0, 22.0, "12.742 km — Bumi"),
    (22.0, 29.0, "1,39 Jt km — Matahari"),
    (29.0, 36.0, "12 Miliar km — Tata Surya"),
    (36.0, 40.0, "100.000 ly — Bima Sakti"),
    (40.0, 45.0, "Alam Semesta Teramati"),
]

# Tadabbur overlay timing (seconds)
TADABBUR_START = 39.5
TADABBUR_FADE_IN = 0.8
TADABBUR_END = 43.5
TADABBUR_FADE_OUT = 0.5
TADABBUR_TOP_LINE = "Allahu Akbar  •  QS. Adz-Dzariyat: 47"
TADABBUR_BOTTOM_LINE = "Masalahmu tak pernah terlalu berat bagi-Nya."

LOGO_SPECS: List[Tuple[str, str]] = [
    ("logo_antigravity.png", "Antigravity"),
    ("logo_blender.png", "Blender"),
    ("logo_nasa.png", "NASA"),
]


# ---------------------------------------------------------------------------
# Font utilities
# ---------------------------------------------------------------------------

def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Find a clean sans-serif font on Linux/Kaggle/macOS with safe fallback."""
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-ExtraLight.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> Tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    y_center: int,
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
    shadow: bool = True,
) -> None:
    tw, th = text_size(draw, text, font)
    x = (WIDTH - tw) // 2
    y = y_center - th // 2
    if shadow and fill[3] > 20:
        sh_alpha = int(fill[3] * 0.55)
        draw.text((x, y + 2), text, font=font, fill=(0, 0, 0, sh_alpha))
    draw.text((x, y), text, font=font, fill=fill)


# ---------------------------------------------------------------------------
# Hook badge strip: [Antigravity] + [Blender] + [NASA]
# ---------------------------------------------------------------------------

def render_hook_badge(logos_dir: Path, output_path: Path) -> Path:
    """Create a 1080x1920 RGBA PNG containing the top safe-zone hook badge capsule."""
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    font_badge = load_font(22, bold=False)
    font_plus = load_font(22, bold=False)

    item_height = 44
    gap = 18
    pad_x = 30
    pad_y = 14

    rendered_items: List[Image.Image] = []
    for filename, fallback_text in LOGO_SPECS:
        logo_path = logos_dir / filename
        if logo_path.is_file():
            try:
                with Image.open(logo_path) as raw:
                    im = raw.convert("RGBA")
                    ratio = (item_height - 8) / max(1, im.height)
                    new_w = max(16, int(round(im.width * ratio)))
                    im = im.resize((new_w, item_height - 8), Image.Resampling.LANCZOS)
                    rendered_items.append(im)
                    continue
            except Exception as exc:
                print(f"[generate_hud] [WARN] Could not load {logo_path}: {exc}. Using text badge.")

        # Minimalist clean text badge fallback
        tmp = Image.new("RGBA", (260, item_height), (0, 0, 0, 0))
        td = ImageDraw.Draw(tmp)
        tw, th = text_size(td, fallback_text, font_badge)
        crop_w = tw + 8
        badge = Image.new("RGBA", (crop_w, item_height), (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge)
        bd.text((4, (item_height - th) // 2 - 1), fallback_text, font=font_badge, fill=(242, 240, 234, 238))
        rendered_items.append(badge)

    plus_w, plus_h = text_size(draw, "+", font_plus)
    content_w = sum(im.width for im in rendered_items) + (len(rendered_items) - 1) * (gap * 2 + plus_w)
    capsule_w = content_w + pad_x * 2
    capsule_h = item_height + pad_y * 2

    x0 = (WIDTH - capsule_w) // 2
    y0 = TOP_SAFE_PX - capsule_h // 2
    x1 = x0 + capsule_w
    y1 = y0 + capsule_h

    # Dark translucent capsule rgba(0, 0, 0, 0.32)
    capsule_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    cd = ImageDraw.Draw(capsule_layer)
    cd.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=capsule_h // 2,
        fill=(0, 0, 0, 82),  # 0.32 * 255 ≈ 82
        outline=(255, 255, 255, 38),
        width=1,
    )
    canvas = Image.alpha_composite(canvas, capsule_layer)
    draw = ImageDraw.Draw(canvas)

    cur_x = x0 + pad_x
    center_y = y0 + capsule_h // 2
    for idx, im in enumerate(rendered_items):
        paste_y = center_y - im.height // 2
        canvas.alpha_composite(im, (cur_x, paste_y))
        cur_x += im.width
        if idx < len(rendered_items) - 1:
            cur_x += gap
            draw.text(
                (cur_x, center_y - plus_h // 2 - 1),
                "+",
                font=font_plus,
                fill=(232, 212, 162, 200),
            )
            cur_x += plus_w + gap

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path)
    print(f"[generate_hud] Hook badge saved: {output_path}")
    return output_path


# ---------------------------------------------------------------------------
# Scale HUD bar (bottom safe zone: 320 px from bottom)
# ---------------------------------------------------------------------------

def render_scale_layer(label: str, alpha: float = 1.0) -> Image.Image:
    """Render the thin minimalist scale ruler and label."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    if alpha <= 0.01:
        return img

    draw = ImageDraw.Draw(img)
    a = int(round(255 * max(0.0, min(1.0, alpha))))
    y_base = HEIGHT - BOTTOM_SAFE_PX

    # Thin horizontal ruler with subtle end ticks and center notch
    bar_half_w = 185
    bar_y = y_base - 36
    x_left = WIDTH // 2 - bar_half_w
    x_right = WIDTH // 2 + bar_half_w

    line_color = (238, 234, 224, int(a * 0.62))
    draw.line((x_left, bar_y, x_right, bar_y), fill=line_color, width=2)
    for tx in (x_left, WIDTH // 2, x_right):
        tick_h = 10 if tx == WIDTH // 2 else 7
        draw.line((tx, bar_y - tick_h, tx, bar_y + tick_h), fill=line_color, width=2)

    # Minor subtle ticks
    for offset in (-123, -62, 62, 123):
        tx = WIDTH // 2 + offset
        draw.line((tx, bar_y - 4, tx, bar_y + 4), fill=(238, 234, 224, int(a * 0.32)), width=1)

    # Clean Indonesian scale label
    font_label = load_font(30, bold=False)
    draw_centered_text(draw, y_base + 4, label, font_label, fill=(246, 243, 236, int(a * 0.94)), shadow=True)
    return img


def scale_info_at_time(t: float) -> Tuple[str, float]:
    """Return (label, opacity) for timestamp t in seconds with soft crossfade."""
    for start_s, end_s, label in SCALE_SEGMENTS:
        if start_s <= t < end_s or (end_s == DURATION_SECONDS and t == DURATION_SECONDS):
            fade_in = min(1.0, (t - start_s) / 0.35) if start_s > 0.0 else min(1.0, t / 0.35 + 0.25)
            fade_out = min(1.0, (end_s - t) / 0.35) if end_s < DURATION_SECONDS else 1.0
            return label, max(0.0, min(fade_in, fade_out))
    return SCALE_SEGMENTS[-1][2], 1.0


# ---------------------------------------------------------------------------
# Tadabbur center typography overlay (39.5s - 43.5s, no background box)
# ---------------------------------------------------------------------------

def tadabbur_alpha(t: float) -> float:
    if t < TADABBUR_START or t > TADABBUR_END:
        return 0.0
    if t < TADABBUR_START + TADABBUR_FADE_IN:
        return (t - TADABBUR_START) / TADABBUR_FADE_IN
    if t > TADABBUR_END - TADABBUR_FADE_OUT:
        return max(0.0, (TADABBUR_END - t) / TADABBUR_FADE_OUT)
    return 1.0


def render_tadabbur_layer(alpha: float) -> Image.Image:
    """Render thin gold-white tadabbur reflection centered with no background box."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    if alpha <= 0.01:
        return img

    draw = ImageDraw.Draw(img)
    a = max(0.0, min(1.0, alpha))
    y_center = HEIGHT // 2

    font_top = load_font(28, bold=False)
    font_bottom = load_font(40, bold=False)

    # Subtle hairline divider between the two lines
    line_alpha = int(round(130 * a))
    draw.line(
        (WIDTH // 2 - 48, y_center - 12, WIDTH // 2 + 48, y_center - 12),
        fill=(232, 212, 162, line_alpha),
        width=1,
    )

    # Top line (smaller, warm pale gold)
    draw_centered_text(
        draw,
        y_center - 46,
        TADABBUR_TOP_LINE,
        font_top,
        fill=(232, 212, 162, int(round(238 * a))),
        shadow=True,
    )
    # Bottom line (calm crisp off-white)
    draw_centered_text(
        draw,
        y_center + 34,
        TADABBUR_BOTTOM_LINE,
        font_bottom,
        fill=(248, 245, 238, int(round(250 * a))),
        shadow=True,
    )
    return img


# ---------------------------------------------------------------------------
# Sequence generator
# ---------------------------------------------------------------------------

def generate_hud_sequence(
    output_dir: Path,
    logos_dir: Path,
    preview_only: bool = False,
) -> None:
    hud_dir = output_dir / "hud_frames"
    hud_dir.mkdir(parents=True, exist_ok=True)

    render_hook_badge(logos_dir, output_dir / "hook_badge.png")

    scale_cache: Dict[Tuple[str, int], Image.Image] = {}
    tadabbur_cache: Dict[int, Image.Image] = {}

    if preview_only:
        preview_secs = [2, 6, 11, 18, 25, 33, 40, 44]
        frames = [max(1, min(TOTAL_FRAMES, s * FPS + 1)) for s in preview_secs]
    else:
        frames = list(range(1, TOTAL_FRAMES + 1))

    print(f"[generate_hud] Generating {len(frames)} HUD frame(s) -> {hud_dir}")
    for frame_num in frames:
        t = (frame_num - 1) / FPS
        label, s_alpha = scale_info_at_time(t)
        s_key = (label, int(round(s_alpha * 25)))
        if s_key not in scale_cache:
            scale_cache[s_key] = render_scale_layer(label, s_key[1] / 25.0)

        frame_img = scale_cache[s_key]

        t_alpha = tadabbur_alpha(t)
        if t_alpha > 0.01:
            t_key = int(round(t_alpha * 25))
            if t_key not in tadabbur_cache:
                tadabbur_cache[t_key] = render_tadabbur_layer(t_key / 25.0)
            frame_img = Image.alpha_composite(frame_img, tadabbur_cache[t_key])

        out_path = hud_dir / f"hud_{frame_num:04d}.png"
        frame_img.save(out_path, compress_level=3)

    print(f"[generate_hud] Done. Saved HUD overlays in {hud_dir}")


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate transparent HUD, hook badge, and tadabbur overlays.")
    parser.add_argument(
        "--logos-dir",
        type=Path,
        default=DEFAULT_LOGOS_DIR,
        help="Directory containing optional logo_antigravity.png, logo_blender.png, logo_nasa.png.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Base output directory (default: output/).",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Generate only the 8 preview timestamp HUD frames for quick QC.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    generate_hud_sequence(
        output_dir=args.output_dir,
        logos_dir=args.logos_dir,
        preview_only=args.preview,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
