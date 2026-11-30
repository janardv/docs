#!/usr/bin/env python3
"""Place an Oculon app screenshot on a branded background for the docs.

House style (agreed 2026-11-25, updated 2026-11-30):
- Canvas: 5226 x 3252, same size as the backgrounds in images/img-bg/.
- The app window is pinned to ONE corner of the canvas (tl, tr, bl, or br),
  with 236 px of background on its left/right side and 288 px on its
  top/bottom side. It runs off the other two edges, so exactly one corner
  of the app window is visible. Never show two window corners.
- Zoom is chosen so the focus area (the highlighted region, open menu, or
  popup the page is about) is fully visible with a 150 px margin, as large
  as possible, capped at 2.0x. Pass the focus box in source-image pixels
  (before chrome crop).
- Pick the corner nearest the focus area. With --corner auto the script
  picks the corner that allows the largest zoom.
- No drop shadow.
- Source prep (always applied before framing):
  1. Crop a dark/black top chrome strip when present (macOS/browser capture
     artifact). Do not leave a black bar on the window edge.
  2. Ensure the window has rounded, transparent corners matching house
     captures (~19 px radius at 4536 px width). Square-cornered captures
     get a supersampled rounded-rect alpha mask applied after scale.
     Sources that already have transparent corners are left alone.

Backgrounds rotate in order bg-1 -> bg-5. Pass --bg explicitly, or --index N
(0-based image number in the series) to pick bg (N % 5) + 1.

Usage:
    python3 frame_screenshot.py SRC.png OUT.png --bg-dir BG_DIR (--bg FILE | --index N) \\
        --focus X0 Y0 X1 Y1 [--corner auto|tl|tr|bl|br] [--scale S]
"""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

CANVAS = (5226, 3252)
PAD_X, PAD_Y = 236, 288
MARGIN = 150
MAX_SCALE = 2.0
BG_FILES = ["bg - 1.png", "bg -2.png", "bg -3.png", "bg -4.png", "bg -5.png"]
# Reference: house captures use ~19 px radius at 4536 px width.
# After scale, aim for ~28–32 px on the canvas so the visible window
# corner matches sibling framed screenshots (comments, boards, spaces-2).
REF_WIDTH = 4536
REF_RADIUS = 19
MIN_WIN_RADIUS = 32
# Mean luminance below this counts as the dark top chrome strip.
DARK_TOP_LUMA = 90


def fit_scale(corner, focus, size):
    """Largest scale that keeps the focus box visible for this corner."""
    W, H = CANVAS
    sw, sh = size
    x0, y0, x1, y1 = focus
    avail_w = W - PAD_X - MARGIN
    avail_h = H - PAD_Y - MARGIN
    need_w = x1 if corner[1] == "l" else sw - x0
    need_h = y1 if corner[0] == "t" else sh - y0
    s = min(avail_w / max(need_w, 1), avail_h / max(need_h, 1), MAX_SCALE)
    # Window must overflow the two far edges so only one corner shows.
    s_min = max((W - PAD_X) / sw, (H - PAD_Y) / sh) + 0.01
    return s, s_min


def position(corner, s, size):
    W, H = CANVAS
    sw, sh = size
    x = PAD_X if corner[1] == "l" else W - PAD_X - round(sw * s)
    y = PAD_Y if corner[0] == "t" else H - PAD_Y - round(sh * s)
    return x, y


def crop_dark_top(src: Image.Image) -> tuple[Image.Image, int]:
    """Remove consecutive dark top rows (black/gray capture chrome)."""
    px = src.load()
    w, h = src.size
    cut = 0
    limit = min(h // 5, 80)
    for y in range(limit):
        total = 0
        count = 0
        step = max(1, w // 64)
        for x in range(0, w, step):
            r, g, b, a = px[x, y]
            if a < 16:
                continue
            total += (r + g + b) / 3
            count += 1
        if count == 0:
            cut = y + 1
            continue
        if total / count < DARK_TOP_LUMA:
            cut = y + 1
        else:
            break
    if cut <= 0:
        return src, 0
    return src.crop((0, cut, w, h)), cut


def has_transparent_corners(src: Image.Image) -> bool:
    """True when the TL corner is already transparent (pre-rounded capture)."""
    w, h = src.size
    px = src.load()
    samples = [(0, 0), (1, 0), (0, 1), (2, 2)]
    return all(px[min(x, w - 1), min(y, h - 1)][3] < 16 for x, y in samples)


def corner_radius_for(size: tuple[int, int]) -> int:
    """Match house captures: ~19 px at 4536 px width."""
    w, _h = size
    return max(12, round(w * (REF_RADIUS / REF_WIDTH)))


def rounded_alpha_mask(size: tuple[int, int], radius: int, supersample: int = 8) -> Image.Image:
    """Antialiased rounded-rect mask (L mode, 0..255)."""
    w, h = size
    if radius <= 0:
        return Image.new("L", (w, h), 255)
    sw, sh = w * supersample, h * supersample
    big = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, sw - 1, sh - 1),
        radius=max(1, radius * supersample),
        fill=255,
    )
    mask = big.resize((w, h), Image.LANCZOS)
    # Soften the edge so framed corners match smooth house captures.
    return mask.filter(ImageFilter.GaussianBlur(radius=0.8))


def apply_rounded_corners(im: Image.Image, radius: int) -> Image.Image:
    """Round corners on an RGBA image; multiply into existing alpha."""
    if radius <= 0:
        return im
    out = im.convert("RGBA")
    mask = rounded_alpha_mask(out.size, radius)
    _r, _g, _b, a = out.split()
    out.putalpha(ImageChops.multiply(a, mask))
    return out


def prepare_source(src: Image.Image) -> tuple[Image.Image, int, bool]:
    """Crop dark top chrome. Returns (image, crop_top, needs_rounding)."""
    cropped, cut = crop_dark_top(src)
    needs_rounding = not has_transparent_corners(cropped)
    return cropped, cut, needs_rounding


def main():
    p = argparse.ArgumentParser()
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("--bg-dir", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--bg", help="background file name inside --bg-dir")
    g.add_argument("--index", type=int, help="0-based position in the series; picks bg (index %% 5) + 1")
    p.add_argument("--focus", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                   help="focus box in original source pixels; defaults to the top-left 45%%")
    p.add_argument("--corner", default="auto", choices=["auto", "tl", "tr", "bl", "br"])
    p.add_argument("--scale", type=float, help="override the computed zoom")
    p.add_argument("--no-prepare", action="store_true",
                   help="skip dark-top crop and corner rounding")
    a = p.parse_args()

    src = Image.open(a.src).convert("RGBA")
    orig_h = src.size[1]
    cut = 0
    needs_rounding = False
    if not a.no_prepare:
        src, cut, needs_rounding = prepare_source(src)
    size = src.size

    if a.focus:
        x0, y0, x1, y1 = a.focus
        focus = (x0, max(0, y0 - cut), x1, max(1, y1 - cut))
        focus = (
            max(0, min(focus[0], size[0] - 1)),
            max(0, min(focus[1], size[1] - 1)),
            max(1, min(focus[2], size[0])),
            max(1, min(focus[3], size[1])),
        )
    else:
        focus = (0, 0, int(size[0] * 0.45), int(size[1] * 0.45))

    corners = ["tl", "tr", "bl", "br"] if a.corner == "auto" else [a.corner]
    best = max(corners, key=lambda c: fit_scale(c, focus, size)[0])
    s, s_min = fit_scale(best, focus, size)
    if a.scale:
        s = a.scale
    if s < s_min:
        print(f"warning: scale {s:.3f} < {s_min:.3f}; raising it so only one corner shows "
              f"(focus box may be clipped)")
        s = s_min

    bg_name = a.bg if a.bg else BG_FILES[a.index % len(BG_FILES)]
    bg = Image.open(Path(a.bg_dir) / bg_name).convert("RGBA")
    if bg.size != CANVAS:
        bg = bg.resize(CANVAS, Image.LANCZOS)

    win = src.resize((round(size[0] * s), round(size[1] * s)), Image.LANCZOS)
    radius_src = corner_radius_for(size) if needs_rounding else 0
    radius_win = 0
    if needs_rounding and radius_src > 0:
        radius_win = max(MIN_WIN_RADIUS, round(radius_src * s))
        win = apply_rounded_corners(win, radius_win)

    x, y = position(best, s, size)
    canvas = bg.copy()
    cx0, cy0 = max(0, -x), max(0, -y)
    cx1 = min(win.width, CANVAS[0] - x)
    cy1 = min(win.height, CANVAS[1] - y)
    canvas.alpha_composite(win.crop((cx0, cy0, cx1, cy1)), (max(x, 0), max(y, 0)))
    canvas.convert("RGB").save(a.out, optimize=True)
    print(
        f"{a.out}  bg={bg_name}  corner={best}  scale={s:.3f}  "
        f"crop_top={cut}/{orig_h}  radius_src={radius_src}  radius_win={radius_win}"
    )


if __name__ == "__main__":
    main()
