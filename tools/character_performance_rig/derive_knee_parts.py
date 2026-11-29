#!/usr/bin/env python3
"""Derive overlapping knee segments from approved full-leg cutouts.

Only existing source pixels are resized and cropped. The original approved leg
PNGs are never edited. The two segment layers overlap at the knee so a small
rotation can hide the cut seam without inventing hidden anatomy.
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CUTOUT_ROOT = Path(
    "autopilot/engine/assets/characters/violin-prince-cutout-review/parts"
)
DEFAULT_ASSEMBLY_REPORT = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "assembly-preview/assembly-report.json"
)
DEFAULT_OUTPUT = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/knee-derived"
)
SPLIT_FRACTION = 0.50
OVERLAP_PIXELS = 30
DERIVATION_REVISION = 2


class KneeDerivationError(RuntimeError):
    pass



def isolate_largest_alpha_component(image: Image.Image) -> tuple[Image.Image, int]:
    """Keep only the main 8-connected visible component; return removed pixels."""
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    width, height = rgba.size
    values = alpha.tobytes()
    total = width * height
    visited = bytearray(total)
    best_component: list[int] = []
    offsets = (-1, 0, 1)

    for start, opacity in enumerate(values):
        if opacity == 0 or visited[start]:
            continue
        queue = deque([start])
        visited[start] = 1
        component = []
        while queue:
            index = queue.popleft()
            component.append(index)
            x = index % width
            y = index // width
            for dy in offsets:
                for dx in offsets:
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if nx < 0 or nx >= width or ny < 0 or ny >= height:
                        continue
                    neighbor = ny * width + nx
                    if values[neighbor] == 0 or visited[neighbor]:
                        continue
                    visited[neighbor] = 1
                    queue.append(neighbor)
        if len(component) > len(best_component):
            best_component = component

    visible_count = sum(1 for value in values if value > 0)
    removed_count = visible_count - len(best_component)
    cleaned_alpha = Image.new("L", (width, height), 0)
    alpha_pixels = cleaned_alpha.load()
    for index in best_component:
        alpha_pixels[index % width, index // width] = values[index]
    rgba.putalpha(cleaned_alpha)
    return rgba, removed_count


def derive(
    *,
    cutout_root: Path,
    assembly_report_path: Path,
    output_dir: Path,
    split_fraction: float = SPLIT_FRACTION,
    overlap_pixels: int = OVERLAP_PIXELS,
) -> dict[str, Any]:
    if not 0.35 <= float(split_fraction) <= 0.70:
        raise KneeDerivationError("Knee split fraction must be between 0.35 and 0.70.")
    if not 8 <= int(overlap_pixels) <= 64:
        raise KneeDerivationError("Knee overlap must be between 8 and 64 pixels.")
    report = json.loads(assembly_report_path.read_text(encoding="utf-8"))
    layer_records = {item["id"]: item for item in report.get("layers", [])}
    cutout_root = cutout_root.resolve(strict=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    records = []
    for side, source_name in (("left", "left_leg.png"), ("right", "right_leg.png")):
        layer_id = f"{side}_leg"
        if layer_id not in layer_records:
            raise KneeDerivationError(f"Assembly report has no {layer_id} layer.")
        x, y, target_width, target_height = map(
            int, layer_records[layer_id]["actual_composited_box"]
        )
        source_path = (cutout_root / source_name).resolve(strict=True)
        if cutout_root not in source_path.parents:
            raise KneeDerivationError(f"Unsafe source leg path: {source_name}")
        with Image.open(source_path) as opened:
            original_source = opened.convert("RGBA")
        if original_source.getchannel("A").getbbox() is None:
            raise KneeDerivationError(f"Source leg is fully transparent: {source_name}")
        source, removed_component_pixels = isolate_largest_alpha_component(original_source)
        if source.getchannel("A").getbbox() is None:
            raise KneeDerivationError(f"No primary leg component remains: {source_name}")

        # Match the exact static assembly dimensions before splitting so the
        # thigh+shin composite occupies the same canvas box as the full leg.
        fitted = source.resize(
            (target_width, target_height),
            Image.Resampling.LANCZOS,
        )
        split_y = int(round(target_height * split_fraction))
        half_overlap = int(overlap_pixels) // 2
        upper_end = min(target_height, split_y + half_overlap)
        lower_start = max(0, split_y - half_overlap)

        thigh = fitted.crop((0, 0, target_width, upper_end))
        shin = fitted.crop((0, lower_start, target_width, target_height))
        thigh_name = f"{side}_thigh.png"
        shin_name = f"{side}_shin.png"
        thigh.save(output_dir / thigh_name, "PNG", optimize=True)
        shin.save(output_dir / shin_name, "PNG", optimize=True)

        records.extend([
            {
                "id": thigh_name.removesuffix(".png"),
                "file": thigh_name,
                "source_leg": source_name,
                "discarded_disconnected_pixels": removed_component_pixels,
                "source_canvas_box": [x, y, target_width, thigh.height],
                "source_crop_box_in_fitted_leg": [0, 0, target_width, upper_end],
                "parent": "pelvis",
                "pivot_canvas_xy": [x + target_width / 2, y + 24],
                "joint": f"{side}_hip",
                "overlap_pixels": int(overlap_pixels),
            },
            {
                "id": shin_name.removesuffix(".png"),
                "file": shin_name,
                "source_leg": source_name,
                "discarded_disconnected_pixels": removed_component_pixels,
                "source_canvas_box": [x, y + lower_start, target_width, shin.height],
                "source_crop_box_in_fitted_leg": [0, lower_start, target_width, target_height],
                "parent": f"{side}_thigh",
                "pivot_canvas_xy": [x + target_width / 2, y + split_y],
                "joint": f"{side}_knee",
                "overlap_pixels": int(overlap_pixels),
            },
        ])

    manifest = {
        "status": "REVIEW_ONLY_DERIVED_FROM_APPROVED_LEG_PIXELS",
        "derivation_revision": DERIVATION_REVISION,
        "production_approved": False,
        "source_cutouts_unchanged": True,
        "method": "Remove disconnected alpha components while retaining the largest connected leg silhouette, uniformly resize the approved leg PNG to its assembly box, then crop upper/lower segments with a 30px shared pixel overlap at the estimated knee line.",
        "split_fraction": float(split_fraction),
        "overlap_pixels": int(overlap_pixels),
        "parts": records,
        "limitations": [
            "Knee split line and hip/knee pivots are provisional visual estimates.",
            "No missing or hidden anatomy was reconstructed.",
            "This supports small knee articulation tests only; deep bending may expose the original cutout boundary.",
            "Original left_leg.png and right_leg.png remain unchanged.",
        ],
    }
    (output_dir / "knee-derived-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutout-root", default=str(DEFAULT_CUTOUT_ROOT))
    parser.add_argument("--assembly-report", default=str(DEFAULT_ASSEMBLY_REPORT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--split-fraction", type=float, default=SPLIT_FRACTION)
    parser.add_argument("--overlap-pixels", type=int, default=OVERLAP_PIXELS)
    args = parser.parse_args()
    result = derive(
        cutout_root=REPO_ROOT / args.cutout_root,
        assembly_report_path=REPO_ROOT / args.assembly_report,
        output_dir=REPO_ROOT / args.output,
        split_fraction=args.split_fraction,
        overlap_pixels=args.overlap_pixels,
    )
    print(json.dumps({
        "status": result["status"],
        "derived_part_count": len(result["parts"]),
        "overlap_pixels": result["overlap_pixels"],
        "output": args.output,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
