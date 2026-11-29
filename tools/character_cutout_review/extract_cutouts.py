#!/usr/bin/env python3
"""Extract review-only component crops from the Gemini character-parts sheet.

This script crops existing source pixels only. It does not synthesize, redraw,
or invent occluded anatomy. Outputs are deliberately review-only.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SOURCE_URL = (
    "https://raw.githubusercontent.com/baidyaprince69-web/violin-prince-website/"
    "main/autopilot/engine/assets/characters/violin-prince-reference/"
    "Gemini_Generated_Image_7a01ds7a01ds7a01.png"
)
REFERENCE_SIZE = (1360, 768)
OUT = Path("autopilot/engine/assets/characters/violin-prince-cutout-review")
PARTS_DIR = OUT / "parts"

# Approximate boxes measured from the linked Gemini sheet preview (1360x768).
PARTS = [
    ("head_neck.png", "Head and neck", (620, 16, 760, 202), (0.50, 0.95)),
    ("torso_jacket.png", "Torso and jacket", (548, 136, 794, 454), (0.50, 0.10)),
    ("pelvis.png", "Pelvis", (601, 425, 795, 522), (0.50, 0.12)),
    ("left_upper_sleeve.png", "Upper sleeve - left side of sheet", (254, 158, 356, 289), (0.82, 0.12)),
    ("left_forearm_sleeve.png", "Forearm sleeve - left side of sheet", (246, 284, 313, 419), (0.82, 0.10)),
    ("hand_open_left.png", "Open hand - far left", (254, 390, 323, 480), (0.50, 0.05)),
    ("hand_grip_violin_neck.png", "Hand gripping violin neck", (333, 279, 405, 356), (0.72, 0.50)),
    ("hand_open_midleft.png", "Open hand - middle left", (333, 383, 406, 480), (0.50, 0.05)),
    ("violin_scroll.png", "Violin scroll - left", (367, 188, 449, 260), (0.82, 0.52)),
    ("violin_neck.png", "Violin neck - left", (375, 278, 450, 384), (0.82, 0.54)),
    ("left_leg.png", "Leg - left side of sheet", (378, 399, 550, 766), (0.51, 0.05)),
    ("right_upper_sleeve.png", "Upper sleeve - right side of sheet", (863, 157, 949, 286), (0.16, 0.12)),
    ("right_forearm_sleeve.png", "Forearm sleeve - right side of sheet", (906, 281, 1027, 386), (0.15, 0.15)),
    ("hand_grip_bow.png", "Hand gripping bow", (990, 323, 1073, 409), (0.08, 0.50)),
    ("hand_open_right.png", "Open hand - right", (910, 379, 1018, 478), (0.45, 0.04)),
    ("right_leg.png", "Leg - right side of sheet", (804, 398, 970, 758), (0.48, 0.05)),
    ("violin_body_horizontal.png", "Horizontal violin body piece", (963, 136, 1099, 263), (0.48, 0.50)),
    ("bow_diagonal.png", "Diagonal bow", (1007, 130, 1167, 410), (0.50, 0.08)),
    ("violin_body_vertical.png", "Vertical violin body", (1024, 426, 1159, 662), (0.50, 0.50)),
    ("bow_vertical.png", "Vertical bow", (1181, 282, 1224, 642), (0.50, 0.08)),
]

def fetch_source() -> Image.Image:
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "ViolinPrince-Cutout-Review/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        data = response.read()
    image = Image.open(BytesIO(data))
    image.load()
    if image.format != "PNG":
        raise RuntimeError(f"Expected PNG source, received {image.format}")
    return image

def make_rgba_and_remove_checkerboard(source: Image.Image) -> tuple[Image.Image, dict]:
    rgba = source.convert("RGBA")
    arr = np.asarray(rgba).copy()
    alpha = arr[:, :, 3]
    details = {
        "source_mode": source.mode,
        "source_has_alpha_channel": "A" in source.getbands(),
        "source_alpha_min": int(alpha.min()),
        "source_alpha_max": int(alpha.max()),
        "background_method": "preserved existing alpha",
        "checkerboard_palette": [],
        "removed_background_pixels": 0,
    }

    # Use genuine source alpha when present. Only attempt checkerboard removal
    # when the source is fully opaque.
    if alpha.min() < 250:
        return Image.fromarray(arr, "RGBA"), details

    rgb = arr[:, :, :3].astype(np.int16)
    spread = rgb.max(axis=2) - rgb.min(axis=2)
    luminance = np.rint(rgb.mean(axis=2)).astype(np.uint8)
    neutral = (spread <= 18) & (luminance >= 125)

    hist = np.bincount(
        (np.rint(luminance[neutral] / 4.0) * 4).astype(np.uint8),
        minlength=256,
    )
    candidates = []
    for idx in np.argsort(hist)[::-1]:
        value = int(idx)
        count = int(hist[idx])
        if value < 125 or count < max(40, int(hist.max() * 0.06)):
            continue
        if all(abs(value - old) >= 10 for old in candidates):
            candidates.append(value)
        if len(candidates) == 2:
            break

    if not candidates:
        raise RuntimeError(
            "Could not safely identify the checkerboard palette. "
            "No output was generated rather than risk damaging the character."
        )

    bg_candidate = np.zeros(luminance.shape, dtype=bool)
    for value in candidates:
        bg_candidate |= (
            (np.abs(rgb[:, :, 0] - value) <= 18)
            & (np.abs(rgb[:, :, 1] - value) <= 18)
            & (np.abs(rgb[:, :, 2] - value) <= 18)
            & (spread <= 22)
            & (luminance >= 118)
        )

    count, labels = cv2.connectedComponents(bg_candidate.astype(np.uint8), connectivity=8)
    border_labels = set(np.unique(np.concatenate([
        labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
    ])))
    border_labels.discard(0)
    background = np.isin(labels, list(border_labels))

    fraction = float(background.mean())
    if fraction < 0.18:
        raise RuntimeError(
            f"Checkerboard detection was uncertain (only {fraction:.1%} border-connected). "
            "No output was generated."
        )

    arr[:, :, 3] = np.where(background, 0, 255).astype(np.uint8)
    details.update({
        "background_method": "neutral checkerboard colors connected to image border",
        "checkerboard_palette": candidates,
        "removed_background_pixels": int(background.sum()),
    })
    return Image.fromarray(arr, "RGBA"), details

def scale_box(box, width, height):
    sx = width / REFERENCE_SIZE[0]
    sy = height / REFERENCE_SIZE[1]
    x0, y0, x1, y1 = box
    return (
        max(0, min(width, round(x0 * sx))),
        max(0, min(height, round(y0 * sy))),
        max(0, min(width, round(x1 * sx))),
        max(0, min(height, round(y1 * sy))),
    )

def build_contact_sheet(parts, path):
    cols = 4
    cell_w, cell_h = 300, 250
    rows = (len(parts) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (35, 35, 40))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    except OSError:
        font = ImageFont.load_default()
        small = font

    for i, (filename, label, img, box) in enumerate(parts):
        col, row = i % cols, i // cols
        x, y = col * cell_w, row * cell_h
        tile = 16
        for yy in range(y + 4, y + 205, tile):
            for xx in range(x + 4, x + cell_w - 4, tile):
                tone = 205 if ((xx // tile) + (yy // tile)) % 2 == 0 else 235
                draw.rectangle((xx, yy, xx + tile - 1, yy + tile - 1), fill=(tone, tone, tone))
        thumb = img.copy()
        thumb.thumbnail((cell_w - 28, 182), Image.Resampling.LANCZOS)
        px = x + (cell_w - thumb.width) // 2
        py = y + 10 + (182 - thumb.height) // 2
        sheet.paste(thumb, (px, py), thumb)
        draw.rectangle((x + 4, y + 207, x + cell_w - 4, y + cell_h - 4), fill=(24, 24, 28))
        draw.text((x + 12, y + 212), label, font=font, fill=(245, 245, 245))
        draw.text((x + 12, y + 235), filename, font=small, fill=(190, 190, 195))
    sheet.save(path, "PNG", optimize=True)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)

    source = fetch_source()
    width, height = source.size
    clean, bg_info = make_rgba_and_remove_checkerboard(source)
    clean.save(OUT / "transparent_source_sheet.png", "PNG", optimize=True)

    manifest = {
        "title": "Violin Prince - Gemini source cutout review",
        "status": "REVIEW ONLY - NOT APPROVED FOR PRODUCTION RIGGING",
        "source_url": SOURCE_URL,
        "source_dimensions": {"width": width, "height": height},
        "reference_dimensions_for_boxes": {"width": REFERENCE_SIZE[0], "height": REFERENCE_SIZE[1]},
        "source_processing": bg_info,
        "extraction_method": (
            "Pixel crops from the specified Gemini PNG. No redraw, generative fill, "
            "or invented hidden anatomy. Parts remain approximate source-sheet crops."
        ),
        "warnings": [
            "The source is a parts layout, not an assembled rig pose.",
            "Crop boxes are approximate and require visual review for edge contamination.",
            "Pivot coordinates are estimates for review only, not approved rig controls.",
            "No missing or hidden anatomy was reconstructed.",
        ],
        "parts": [],
    }

    contact_items = []
    for filename, label, ref_box, pivot in PARTS:
        box = scale_box(ref_box, width, height)
        crop = clean.crop(box)
        crop.save(PARTS_DIR / filename, "PNG", optimize=True)
        w, h = crop.size
        manifest["parts"].append({
            "file": f"parts/{filename}",
            "label": label,
            "source_bbox_xyxy": list(box),
            "crop_dimensions": {"width": w, "height": h},
            "estimated_pivot_in_crop": {
                "x": round(pivot[0] * w, 1),
                "y": round(pivot[1] * h, 1),
                "normalized": list(pivot),
            },
            "review_note": "Check crop boundaries and overlap before rig use.",
        })
        contact_items.append((filename, label, crop, box))

    (OUT / "parts_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    build_contact_sheet(contact_items, OUT / "parts_contact_sheet.png")
    readme = """# Violin Prince - Gemini Source Cutout Review

These assets were cropped from the exact Gemini-generated source image linked in
parts_manifest.json. This is an isolated review set on a non-production branch.

- parts/ contains individual transparent PNG crops.
- transparent_source_sheet.png is the source layout with the background removed
  or its original alpha preserved.
- parts_contact_sheet.png is a labelled contact sheet for inspection.
- parts_manifest.json records source boxes and estimated pivots.

No character pixels were redrawn or generatively reconstructed. Crop boundaries
and background removal need human review. This folder is NOT approved for
production rigging and does not replace any existing character assets.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    print(f"Created {len(PARTS)} individual PNG crops from {width}x{height} source.")
    print(f"Background method: {bg_info['background_method']}")
    print(f"Output: {OUT}")

if __name__ == "__main__":
    main()

# Workflow trigger commit: regenerate isolated review crops from the source sheet.
