#!/usr/bin/env python3
"""Create a review-only clean full-body plate from the intact playing-pose source."""
from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / "autopilot/engine/assets/characters/violin-prince-reference/MAIN MAIN.png"
DEFAULT_OUTPUT = ROOT / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/source-base-review"


def _border_connected_neutral_background(rgb: np.ndarray, min_luma: int = 155, max_spread: int = 24) -> np.ndarray:
    """Flood-fill only bright, near-neutral pixels connected to the image border.

    This removes checkerboard pixels baked into a reference image while retaining
    enclosed neutral details (eye highlights, buttons) and saturated character art.
    It never uses semantic skin/clothing segmentation.
    """
    values = rgb.astype(np.int16)
    luma = values.mean(axis=2)
    spread = values.max(axis=2) - values.min(axis=2)
    candidate = (luma >= min_luma) & (spread <= max_spread)
    height, width = candidate.shape
    background = np.zeros((height, width), dtype=bool)
    queue: deque[int] = deque()

    # Add candidate pixels on all four borders. The flattened index keeps the
    # queue compact and avoids allocating one tuple per pixel.
    border_indices = set()
    border_indices.update(range(width))
    border_indices.update((height - 1) * width + x for x in range(width))
    border_indices.update(y * width for y in range(height))
    border_indices.update(y * width + width - 1 for y in range(height))
    for index in border_indices:
        y, x = divmod(index, width)
        if candidate[y, x]:
            background[y, x] = True
            queue.append(index)

    while queue:
        index = queue.popleft()
        y, x = divmod(index, width)
        if x > 0 and candidate[y, x - 1] and not background[y, x - 1]:
            background[y, x - 1] = True
            queue.append(index - 1)
        if x + 1 < width and candidate[y, x + 1] and not background[y, x + 1]:
            background[y, x + 1] = True
            queue.append(index + 1)
        if y > 0 and candidate[y - 1, x] and not background[y - 1, x]:
            background[y - 1, x] = True
            queue.append(index - width)
        if y + 1 < height and candidate[y + 1, x] and not background[y + 1, x]:
            background[y + 1, x] = True
            queue.append(index + width)
    return background


def extract_character(source: Image.Image) -> tuple[Image.Image, dict]:
    rgba = source.convert("RGBA")
    array = np.asarray(rgba, dtype=np.uint8)
    alpha = array[:, :, 3]
    alpha_has_transparency = bool(np.any(alpha < 255))

    if alpha_has_transparency:
        # The source already carries real alpha: preserve it exactly.
        result = rgba.copy()
        detected_background = np.zeros(alpha.shape, dtype=bool)
        method = "preserved_existing_alpha"
    else:
        detected_background = _border_connected_neutral_background(array[:, :, :3])
        out_alpha = np.where(detected_background, 0, 255).astype(np.uint8)
        result_array = array.copy()
        result_array[:, :, 3] = out_alpha
        result = Image.fromarray(result_array, mode="RGBA")
        method = "border_connected_neutral_checkerboard_removal"

    before = int(np.count_nonzero(alpha))
    after = int(np.count_nonzero(np.asarray(result)[:, :, 3]))
    total = int(alpha.size)
    removed = int(np.count_nonzero(detected_background))
    coverage = after / total if total else 0.0
    removed_fraction = removed / total if total else 0.0

    # Conservative status: produce evidence, but do not claim a clean plate
    # if the mask consumed nearly everything or almost nothing.
    plausible = 0.06 <= coverage <= 0.82
    status = "review_candidate" if plausible else "manual_background_review_required"
    report = {
        "status": status,
        "production_approved": False,
        "source_alpha_present": alpha_has_transparency,
        "method": method,
        "source_dimensions": {"width": rgba.width, "height": rgba.height},
        "pixels": {
            "total": total,
            "source_nontransparent": before,
            "detected_border_background": removed,
            "output_nontransparent": after,
            "output_foreground_coverage": round(coverage, 6),
            "removed_background_fraction": round(removed_fraction, 6)
        },
        "policy": [
            "The original source file is never modified.",
            "No character pixels are generated or redrawn.",
            "Only bright near-neutral pixels connected to the image border are removed when the source lacks true alpha.",
            "Enclosed neutral details are retained because they are not connected to the border.",
            "This is a full-body visual base, not an articulated rig."
        ],
        "limitations": [
            "Inspect hair, violin strings, bow edges and dark suit outline at 200 percent.",
            "Any checkerboard pixels enclosed by the character silhouette are deliberately retained rather than risking removal of character details.",
            "Do not animate body fragments independently from this plate."
        ]
    }
    return result, report


def _font(size: int):
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def build(source_path: Path, output_dir: Path) -> dict:
    if not source_path.is_file():
        raise FileNotFoundError(f"Source character image not found: {source_path}")
    source = Image.open(source_path).convert("RGBA")
    plate, report = extract_character(source)

    output_dir.mkdir(parents=True, exist_ok=True)
    plate_path = output_dir / "primary_full_body_plate.png"
    plate.save(plate_path, "PNG", optimize=True)

    # Diagnostic composite against two solid backgrounds, not baked into plate.
    scale = min(900 / plate.width, 900 / plate.height, 1.0)
    view_size = (max(1, round(plate.width * scale)), max(1, round(plate.height * scale)))
    preview_plate = plate.resize(view_size, Image.Resampling.LANCZOS)
    panel_w, panel_h = view_size
    gap, header, footer = 32, 52, 32
    board = Image.new("RGB", (panel_w * 2 + gap * 3, panel_h + header + footer), (23, 27, 34))
    draw = ImageDraw.Draw(board)
    draw.text((gap, 15), "DARK BACKGROUND", font=_font(20), fill=(245, 245, 245))
    draw.text((panel_w + gap * 2, 15), "LIGHT BACKGROUND", font=_font(20), fill=(245, 245, 245))
    dark = Image.new("RGBA", view_size, (28, 31, 38, 255))
    light = Image.new("RGBA", view_size, (238, 238, 238, 255))
    dark.alpha_composite(preview_plate)
    light.alpha_composite(preview_plate)
    board.paste(dark.convert("RGB"), (gap, header))
    board.paste(light.convert("RGB"), (panel_w + gap * 2, header))
    draw.text((gap, header + panel_h + 8), "Source pixels preserved; background handled separately", font=_font(14), fill=(220, 220, 220))
    board.save(output_dir / "primary_full_body_plate_preview.png", "PNG", optimize=True)

    source_thumb = source.resize(view_size, Image.Resampling.LANCZOS).convert("RGB")
    comparison = Image.new("RGB", (panel_w * 2 + gap * 3, panel_h + header + footer), (23, 27, 34))
    cd = ImageDraw.Draw(comparison)
    cd.text((gap, 15), "ORIGINAL SOURCE", font=_font(20), fill=(245, 245, 245))
    cd.text((panel_w + gap * 2, 15), "EXTRACTED FULL-BODY PLATE", font=_font(20), fill=(245, 245, 245))
    comparison.paste(source_thumb, (gap, header))
    comparison.paste(light.convert("RGB"), (panel_w + gap * 2, header))
    comparison.save(output_dir / "source_vs_extracted_comparison.png", "PNG", optimize=True)

    report["source_file"] = str(source_path.relative_to(ROOT))
    report["outputs"] = [
        "primary_full_body_plate.png",
        "primary_full_body_plate_preview.png",
        "source_vs_extracted_comparison.png"
    ]
    report["output_dimensions"] = {"width": plate.width, "height": plate.height}
    (output_dir / "source-base-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    report = build(Path(args.source).resolve(), Path(args.output_dir).resolve())
    print(json.dumps({
        "status": report["status"],
        "production_approved": report["production_approved"],
        "source_alpha_present": report["source_alpha_present"],
        "dimensions": report["output_dimensions"],
        "pixels": report["pixels"]
    }, indent=2))
    return 0 if report["status"] == "review_candidate" else 2


if __name__ == "__main__":
    raise SystemExit(main())
