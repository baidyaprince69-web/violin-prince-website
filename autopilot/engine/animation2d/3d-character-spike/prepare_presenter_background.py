#!/usr/bin/env python3
"""Build a full-body, aspect-preserving presenter plate for the isolated 3D cast review."""
from __future__ import annotations
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parents[3]
SOURCE = REPOSITORY / "autopilot/engine/assets/characters/violin-prince-reference/MAIN MAIN.png"
OUTPUT = ROOT / "assets/presenter-review-reference.png"


def main() -> None:
    if not SOURCE.is_file():
        raise SystemExit(f"Approved presenter reference is missing: {SOURCE}")
    source = Image.open(SOURCE).convert("RGB")
    pixels = np.asarray(source, dtype=np.uint8)
    maximum = pixels.max(axis=2).astype(np.int16)
    minimum = pixels.min(axis=2).astype(np.int16)
    chroma = maximum - minimum

    # Remove only near-neutral bright checkerboard pixels connected to the border.
    candidates = ((minimum >= 168) & (chroma <= 38)).astype(np.uint8) * 255
    mask = Image.fromarray(candidates, mode="L").filter(ImageFilter.MaxFilter(3))
    for x in range(source.width):
        if mask.getpixel((x, 0)) == 255:
            ImageDraw.floodfill(mask, (x, 0), 128, thresh=0)
        if mask.getpixel((x, source.height - 1)) == 255:
            ImageDraw.floodfill(mask, (x, source.height - 1), 128, thresh=0)
    for y in range(source.height):
        if mask.getpixel((0, y)) == 255:
            ImageDraw.floodfill(mask, (0, y), 128, thresh=0)
        if mask.getpixel((source.width - 1, y)) == 255:
            ImageDraw.floodfill(mask, (source.width - 1, y), 128, thresh=0)

    background = np.asarray(mask) == 128
    alpha = np.where(background, 0, 255).astype(np.uint8)
    keyed = source.convert("RGBA")
    keyed.putalpha(Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(0.55)))

    # Keep the whole body, violin and bow in a centred portrait crop.
    crop_width = 560
    left = (source.width - crop_width) // 2
    subject = keyed.crop((left, 0, left + crop_width, source.height))
    if subject.getchannel("A").getbbox() is None:
        raise SystemExit("Presenter background removal erased the approved character.")

    width, height = 720, 1280
    y_grid, x_grid = np.mgrid[0:height, 0:width]
    centre_glow = np.exp(-(((x_grid - 360) / 410) ** 2 + ((y_grid - 700) / 900) ** 2))
    warm_floor = np.exp(-(((x_grid - 360) / 300) ** 2 + ((y_grid - 1120) / 180) ** 2))
    stage = np.empty((height, width, 4), dtype=np.uint8)
    stage[:, :, 0] = np.clip(5 + 8 * centre_glow + 4 * warm_floor, 0, 255)
    stage[:, :, 1] = np.clip(12 + 31 * centre_glow + 11 * warm_floor, 0, 255)
    stage[:, :, 2] = np.clip(18 + 39 * centre_glow + 14 * warm_floor, 0, 255)
    stage[:, :, 3] = 255
    canvas = Image.fromarray(stage, mode="RGBA")

    floor = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(floor)
    draw.ellipse((130, 1000, 590, 1210), fill=(13, 74, 77, 24))
    draw.line((36, 1118, 684, 1118), fill=(112, 159, 154, 48), width=2)
    canvas = Image.alpha_composite(canvas, floor)

    # Central full-body presenter; the 3D supporting cast occupies the side lanes.
    presenter_height = 675
    scale = presenter_height / subject.height
    presenter = subject.resize((round(subject.width * scale), presenter_height), Image.Resampling.LANCZOS)
    x = (width - presenter.width) // 2
    y = 300
    canvas.alpha_composite(presenter, (x, y))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(OUTPUT)
    visible_fraction = float(np.count_nonzero(alpha)) / alpha.size
    print(
        f"Created 720x1280 full-body presenter plate; crop x={left}:{left + crop_width}, "
        f"presenter={presenter.width}x{presenter.height} at ({x},{y}), "
        f"source-visible={visible_fraction:.1%}."
    )


if __name__ == "__main__":
    main()
