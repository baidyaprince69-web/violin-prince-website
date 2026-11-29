#!/usr/bin/env python3
"""Calculate review-only character joint pivot candidates from the cutout manifest.

The tool maps source-space pivot hints through the same crop, alpha trim,
rotation and fit geometry recorded by the static assembly report. It does not
modify the performance character profile.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = Path(
    "autopilot/engine/assets/characters/violin-prince-cutout-review/parts_manifest.json"
)
DEFAULT_ASSEMBLY_REPORT = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "assembly-preview/assembly-report.json"
)
DEFAULT_KNEE_MANIFEST = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "knee-derived/knee-derived-manifest.json"
)
DEFAULT_CHARACTER_SPEC = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "performance-character-spec.json"
)
DEFAULT_OUTPUT = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "pivot-calibration-report.json"
)

MANUAL_ROOT_NODES = {
    "torso_jacket": "Keep the waist/root-body pivot manually defined; the source crop's top-center hint is not a body balance pivot."
}


def _crop_image(image: Image.Image, crop_box: list[int] | None) -> tuple[Image.Image, tuple[int, int]]:
    crop = image.convert("RGBA")
    source_offset = (0, 0)
    if crop_box is not None:
        left, top, right, bottom = map(int, crop_box)
        if left < 0 or top < 0 or right <= left or bottom <= top or right > crop.width or bottom > crop.height:
            raise ValueError(f"Invalid source crop box {crop_box} for image size {crop.size}")
        crop = crop.crop((left, top, right, bottom))
        source_offset = (left, top)
    alpha_box = crop.getchannel("A").getbbox()
    if alpha_box:
        alpha_left, alpha_top, alpha_right, alpha_bottom = alpha_box
        crop = crop.crop(alpha_box)
        source_offset = (
            source_offset[0] + alpha_left,
            source_offset[1] + alpha_top,
        )
    return crop, source_offset


def rotate_point_expanded(
    point: tuple[float, float],
    source_size: tuple[int, int],
    output_size: tuple[int, int],
    degrees: float,
) -> tuple[float, float]:
    """Map a source point through Pillow's centered expanded rotation geometry."""
    x, y = point
    source_width, source_height = source_size
    output_width, output_height = output_size
    radians = math.radians(float(degrees))
    cosine = math.cos(radians)
    sine = math.sin(radians)
    source_cx = source_width / 2.0
    source_cy = source_height / 2.0
    output_cx = output_width / 2.0
    output_cy = output_height / 2.0
    dx = x - source_cx
    dy = y - source_cy
    mapped_x = output_cx + cosine * dx + sine * dy
    mapped_y = output_cy - sine * dx + cosine * dy
    return mapped_x, mapped_y


def map_pivot_to_canvas(
    *,
    source_image: Image.Image,
    source_pivot: dict[str, float],
    target_box: list[int],
    actual_box: list[int],
    rotation_degrees: float = 0.0,
    stretch: bool = False,
    source_crop_box: list[int] | None = None,
) -> dict[str, Any]:
    crop, source_offset = _crop_image(source_image, source_crop_box)
    pivot_x = float(source_pivot["x"]) - source_offset[0]
    pivot_y = float(source_pivot["y"]) - source_offset[1]
    original_size = crop.size

    if abs(float(rotation_degrees)) > 1e-8:
        rotated = crop.rotate(
            float(rotation_degrees),
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
        rotated_point = rotate_point_expanded(
            (pivot_x, pivot_y),
            original_size,
            rotated.size,
            rotation_degrees,
        )
        crop = rotated
    else:
        rotated_point = (pivot_x, pivot_y)

    target_width, target_height = int(target_box[2]), int(target_box[3])
    actual_x, actual_y, actual_width, actual_height = map(int, actual_box)
    if stretch:
        scale_x = target_width / max(1, crop.width)
        scale_y = target_height / max(1, crop.height)
    else:
        scale_x = actual_width / max(1, crop.width)
        scale_y = actual_height / max(1, crop.height)

    canvas_point = {
        "x": actual_x + rotated_point[0] * scale_x,
        "y": actual_y + rotated_point[1] * scale_y,
    }
    return {
        "canvas_pivot": canvas_point,
        "source_alpha_crop_offset": list(source_offset),
        "post_alpha_crop_size": list(original_size),
        "post_rotation_size": list(crop.size),
        "actual_placed_box": list(actual_box),
        "scale_xy": [scale_x, scale_y],
        "rotation_degrees": float(rotation_degrees),
        "source_crop_box": source_crop_box,
        "stretched_to_target_box": bool(stretch),
    }


def calculate(
    *,
    manifest_path: Path,
    assembly_report_path: Path,
    knee_manifest_path: Path,
    character_spec_path: Path,
    cutout_root: Path,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assembly = json.loads(assembly_report_path.read_text(encoding="utf-8"))
    knee = json.loads(knee_manifest_path.read_text(encoding="utf-8"))
    character = json.loads(character_spec_path.read_text(encoding="utf-8"))

    part_by_name = {
        Path(item["file"]).name: item for item in manifest.get("parts", [])
    }
    assembly_by_id = {
        item["id"]: item for item in assembly.get("layers", [])
    }
    layout_by_id = {
        item["id"]: item
        for item in json.loads(
            (
                REPO_ROOT
                / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/assembly-layout.json"
            ).read_text(encoding="utf-8")
        ).get("placements", [])
    }
    current_pivots = {
        item["id"]: item["pivot"]
        for item in character.get("performance_hierarchy", {}).get("nodes", [])
    }
    source_root = cutout_root.resolve(strict=True)

    suggestions = []
    for node in character.get("performance_hierarchy", {}).get("nodes", []):
        node_id = node["id"]
        if node_id in MANUAL_ROOT_NODES:
            suggestions.append({
                "id": node_id,
                "parent": node.get("parent"),
                "current_pivot": current_pivots.get(node_id),
                "suggested_pivot": None,
                "source_hint": None,
                "status": "KEEP_MANUAL",
                "reason": MANUAL_ROOT_NODES[node_id],
            })
            continue

        if node_id in {"left_thigh", "left_shin", "right_thigh", "right_shin"}:
            knee_part = next((p for p in knee.get("parts", []) if p["id"] == node_id), None)
            if knee_part is None:
                suggestions.append({
                    "id": node_id,
                    "current_pivot": current_pivots.get(node_id),
                    "suggested_pivot": None,
                    "status": "MISSING_KNEE_MANIFEST",
                })
            else:
                x, y = map(float, knee_part["pivot_canvas_xy"])
                suggestions.append({
                    "id": node_id,
                    "parent": knee_part.get("parent"),
                    "current_pivot": current_pivots.get(node_id),
                    "suggested_pivot": {"x": x, "y": y},
                    "source_hint": knee_part.get("joint"),
                    "status": "KNEE_MANIFEST_ESTIMATE",
                })
            continue

        layout_item = layout_by_id.get(node_id)
        assembly_item = assembly_by_id.get(node_id)
        profile_layer = next(
            (layer for layer in character.get("layers", []) if layer["id"] == node_id),
            None,
        )
        if not layout_item or not assembly_item or not profile_layer:
            suggestions.append({
                "id": node_id,
                "current_pivot": current_pivots.get(node_id),
                "suggested_pivot": None,
                "status": "NO_STATIC_ASSEMBLY_LAYER",
            })
            continue

        file_name = str(layout_item["file"])
        part = part_by_name.get(Path(file_name).name)
        if part is None:
            suggestions.append({
                "id": node_id,
                "current_pivot": current_pivots.get(node_id),
                "suggested_pivot": None,
                "status": "NO_SOURCE_PIVOT_HINT",
            })
            continue

        part_path = (source_root / file_name).resolve(strict=True)
        if source_root not in part_path.parents:
            raise ValueError(f"Part source escapes cutout root: {part_path}")
        pivot_hint = part.get("estimated_pivot_in_crop")
        if not isinstance(pivot_hint, dict) or "x" not in pivot_hint or "y" not in pivot_hint:
            suggestions.append({
                "id": node_id,
                "current_pivot": current_pivots.get(node_id),
                "suggested_pivot": None,
                "status": "NO_SOURCE_PIVOT_HINT",
            })
            continue

        with Image.open(part_path) as opened:
            mapped = map_pivot_to_canvas(
                source_image=opened,
                source_pivot=pivot_hint,
                target_box=assembly_item["target_box"],
                actual_box=assembly_item["actual_composited_box"],
                rotation_degrees=assembly_item.get("rotation_degrees", 0),
                stretch=assembly_item.get("stretched_to_target_box", False),
                source_crop_box=assembly_item.get("source_crop_box"),
            )
        current = current_pivots.get(node_id)
        suggested = mapped["canvas_pivot"]
        delta = None
        if current:
            delta = {
                "x": suggested["x"] - float(current["x"]),
                "y": suggested["y"] - float(current["y"]),
            }
        suggestions.append({
            "id": node_id,
            "parent": node.get("parent"),
            "current_pivot": current,
            "suggested_pivot": suggested,
            "source_hint": pivot_hint,
            "source_part": file_name,
            "transform": mapped,
            "delta_from_current": delta,
            "status": "MANIFEST_ESTIMATE_REVIEW_REQUIRED",
        })

    return {
        "schema_version": 1,
        "status": "PIVOT_CALIBRATION_REVIEW_ONLY",
        "production_approved": False,
        "profile_modified": False,
        "source_dimensions": manifest.get("source_dimensions"),
        "pivot_coordinate_space": "assembly-preview canvas pixels",
        "method": "Map manifest pivot hints through source crop, alpha bounding box, same expanded rotation, actual fit scaling and compositing offset used by the static assembly.",
        "limitations": [
            "Manifest pivots are estimates, not artist-verified joint annotations.",
            "The torso root pivot remains manually defined because the crop top-center estimate is not a suitable body-balance pivot.",
            "Prop grip contact points may differ from wrist pivots; use visual review before updating the profile.",
            "No production asset or profile is modified by this report.",
        ],
        "suggestions": suggestions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--assembly-report", default=str(DEFAULT_ASSEMBLY_REPORT))
    parser.add_argument("--knee-manifest", default=str(DEFAULT_KNEE_MANIFEST))
    parser.add_argument("--character-spec", default=str(DEFAULT_CHARACTER_SPEC))
    parser.add_argument("--cutout-root", default="autopilot/engine/assets/characters/violin-prince-cutout-review/parts")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    result = calculate(
        manifest_path=REPO_ROOT / args.manifest,
        assembly_report_path=REPO_ROOT / args.assembly_report,
        knee_manifest_path=REPO_ROOT / args.knee_manifest,
        character_spec_path=REPO_ROOT / args.character_spec,
        cutout_root=REPO_ROOT / args.cutout_root,
    )
    output = REPO_ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "suggestion_count": len(result["suggestions"]),
        "profile_modified": False,
        "output": args.output,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
