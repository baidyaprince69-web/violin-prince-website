#!/usr/bin/env python3
"""Render a review-only overlay of full-body character joint pivots."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ASSEMBLY = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "assembly-preview/assembled_full_body_checkerboard.png"
)
DEFAULT_SPEC = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "performance-character-spec.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "pivot-review"
)

LABELS = {
    "torso_jacket": "BODY ROOT",
    "head_neck": "NECK",
    "pelvis": "WAIST",
    "left_thigh": "L HIP",
    "left_shin": "L KNEE",
    "right_thigh": "R HIP",
    "right_shin": "R KNEE",
    "bow_upper_arm": "BOW SHOULDER",
    "bow_forearm": "BOW ELBOW",
    "bow_grip": "BOW WRIST",
    "bow": "BOW CONTACT",
    "violin_upper_arm": "VIOLIN SHOULDER",
    "violin_forearm": "VIOLIN ELBOW",
    "violin_grip": "VIOLIN HAND",
    "violin_body": "VIOLIN CONTACT",
}

LABEL_OFFSETS = {
    "torso_jacket": (-92, -34),
    "head_neck": (14, -30),
    "pelvis": (18, 23),
    "left_thigh": (-70, -22),
    "left_shin": (-72, -16),
    "right_thigh": (12, -22),
    "right_shin": (12, -15),
    "bow_upper_arm": (-102, -24),
    "bow_forearm": (-92, 5),
    "bow_grip": (-90, 28),
    "bow": (15, 20),
    "violin_upper_arm": (17, -24),
    "violin_forearm": (17, 8),
    "violin_grip": (18, -30),
    "violin_body": (18, -30),
}

GROUP_COLORS = {
    "body": (244, 190, 100, 255),
    "legs": (142, 210, 130, 255),
    "bow": (244, 146, 90, 255),
    "violin": (90, 200, 218, 255),
}

GROUPS = {
    "torso_jacket": "body",
    "head_neck": "body",
    "pelvis": "body",
    "left_thigh": "legs",
    "left_shin": "legs",
    "right_thigh": "legs",
    "right_shin": "legs",
    "bow_upper_arm": "bow",
    "bow_forearm": "bow",
    "bow_grip": "bow",
    "bow": "bow",
    "violin_upper_arm": "violin",
    "violin_forearm": "violin",
    "violin_grip": "violin",
    "violin_body": "violin",
}


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold else
        ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def build_pivot_registry(spec: dict[str, Any], canvas_size: tuple[int, int]) -> dict[str, Any]:
    width, height = canvas_size
    nodes = []
    for node in spec.get("performance_hierarchy", {}).get("nodes", []):
        node_id = str(node["id"])
        pivot = node.get("pivot") or {}
        x, y = float(pivot["x"]), float(pivot["y"])
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(
                f"Pivot for {node_id} is outside the assembly canvas: ({x}, {y})"
            )
        nodes.append({
            "id": node_id,
            "label": LABELS.get(node_id, node_id.upper()),
            "parent": node.get("parent"),
            "pivot": {"x": x, "y": y},
            "group": GROUPS.get(node_id, "body"),
            "color_rgba": list(GROUP_COLORS[GROUPS.get(node_id, "body")]),
        })
    return {
        "schema_version": 1,
        "status": "PIVOT_VISUAL_REVIEW_ONLY",
        "production_approved": False,
        "character_id": spec.get("id"),
        "canvas": {"width": width, "height": height},
        "node_count": len(nodes),
        "coordinate_space": "assembled_full_body_checkerboard.png pixels",
        "notes": [
            "Markers show each node's local rotation pivot in the assembled base pose.",
            "A child prop can use a different pivot from its parent hand to represent a separate grip contact.",
            "Coincident points are expected where two layers share a physical attachment.",
            "Overlay and registry do not modify the character cutouts or production profile.",
        ],
        "nodes": nodes,
    }


def group_pivot_markers(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group coincident hierarchy pivots so one marker gets one readable label."""
    buckets: dict[tuple[float, float], list[dict[str, Any]]] = {}
    for node in nodes:
        pivot = node["pivot"]
        key = (round(float(pivot["x"]), 3), round(float(pivot["y"]), 3))
        buckets.setdefault(key, []).append(node)

    groups = []
    for (x, y), members in buckets.items():
        ids = [item["id"] for item in members]
        if set(ids) == {"violin_grip", "violin_body"}:
            label = "VIOLIN HAND / CONTACT"
        elif len(members) > 1:
            label = " / ".join(item["label"] for item in members)
        else:
            label = members[0]["label"]
        groups.append({
            "pivot": {"x": x, "y": y},
            "label": label,
            "ids": ids,
            "group": members[0]["group"],
            "color_rgba": members[0]["color_rgba"],
            "primary_id": members[0]["id"],
        })
    return groups



def render_overlay(
    assembly_image: Image.Image,
    registry: dict[str, Any],
) -> Image.Image:
    canvas = assembly_image.convert("RGBA").copy()
    draw = ImageDraw.Draw(canvas)
    width, height = canvas.size
    title_font = load_font(max(14, round(width / 88)), bold=True)
    label_font = load_font(max(11, round(width / 105)), bold=True)
    legend_font = load_font(max(10, round(width / 118)), bold=False)

    header_height = max(35, round(height * 0.075))
    draw.rectangle((0, 0, width, header_height), fill=(8, 14, 24, 220))
    draw.text(
        (18, 8),
        "VIOLIN PRINCE  •  JOINT PIVOT REVIEW  •  NOT PRODUCTION APPROVED",
        font=title_font,
        fill=(246, 239, 222, 255),
    )

    legend_y = header_height + 8
    legend_x = 18
    legend_items = [
        ("BODY", "body"),
        ("LEGS", "legs"),
        ("BOW ARM / GRIP", "bow"),
        ("VIOLIN ARM / GRIP", "violin"),
    ]
    for title, group in legend_items:
        color = GROUP_COLORS[group]
        draw.ellipse((legend_x, legend_y, legend_x + 12, legend_y + 12), fill=color, outline=(15, 20, 30, 255), width=2)
        draw.text((legend_x + 18, legend_y - 1), title, font=legend_font, fill=(250, 246, 236, 255), stroke_width=2, stroke_fill=(10, 15, 24, 255))
        legend_x += int(draw.textlength(title, font=legend_font)) + 42

    for marker in group_pivot_markers(registry["nodes"]):
        x = int(round(marker["pivot"]["x"]))
        y = int(round(marker["pivot"]["y"]))
        color = tuple(marker["color_rgba"])
        radius = max(8, round(width / 95))
        draw.ellipse(
            (x - radius - 3, y - radius - 3, x + radius + 3, y + radius + 3),
            outline=(10, 13, 22, 255),
            width=4,
        )
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            outline=color,
            width=4,
            fill=(12, 18, 29, 130),
        )
        draw.line((x - radius - 7, y, x + radius + 7, y), fill=(250, 250, 244, 255), width=2)
        draw.line((x, y - radius - 7, x, y + radius + 7), fill=(250, 250, 244, 255), width=2)

        label = marker["label"]
        offset_id = marker["primary_id"]
        dx, dy = LABEL_OFFSETS.get(offset_id, (14, -20))
        label_width = int(draw.textlength(label, font=label_font))
        label_x = max(4, min(width - label_width - 8, x + dx))
        label_y = max(header_height + 24, min(height - 26, y + dy))
        draw.text(
            (label_x, label_y),
            label,
            font=label_font,
            fill=color,
            stroke_width=3,
            stroke_fill=(8, 12, 20, 255),
        )

    return canvas


def generate(assembly_path: Path, spec_path: Path, output_dir: Path) -> dict[str, Any]:
    with Image.open(assembly_path) as opened:
        assembly = opened.convert("RGBA")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    registry = build_pivot_registry(spec, assembly.size)
    overlay = render_overlay(assembly, registry)

    output_dir.mkdir(parents=True, exist_ok=True)
    overlay_path = output_dir / "pivot-review-overlay.png"
    registry_path = output_dir / "pivot-review-registry.json"
    overlay.save(overlay_path, "PNG", optimize=True)
    registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    return {
        "status": registry["status"],
        "node_count": registry["node_count"],
        "canvas": registry["canvas"],
        "overlay": str(overlay_path),
        "registry": str(registry_path),
        "production_approved": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assembly-image", type=Path, default=REPO_ROOT / DEFAULT_ASSEMBLY)
    parser.add_argument("--character-spec", type=Path, default=REPO_ROOT / DEFAULT_SPEC)
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    report = generate(args.assembly_image, args.character_spec, args.output_dir)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
