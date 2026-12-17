#!/usr/bin/env python3
"""Validate a presenter-safe supporting-character composite without performance-only gates."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image


def validate_composite(
    *,
    layout: dict[str, Any],
    expected_character_ids: list[str],
    presenter_image: str,
    presenter_image_path: Path,
    snapshots_dir: Path,
) -> dict[str, Any]:
    """Check scene identity, safe placements, presenter layer and frame captures."""
    if layout.get("schema_version") != 1 or layout.get("canvas") != {"width": 720, "height": 1280}:
        raise ValueError("The composite must use the 720x1280 version-1 layout contract.")
    if layout.get("review_candidate") is not True or layout.get("presenter_reserved") is not True:
        raise ValueError("The composite must be a review-only layout with the presenter safe zone reserved.")
    if layout.get("presenter_background") != presenter_image:
        raise ValueError("The composite does not reference the requested presenter image layer.")
    if not presenter_image_path.is_file() or presenter_image_path.stat().st_size <= 0:
        raise ValueError("The supplied Violin Prince presenter review image is missing or empty.")

    actors = layout.get("actors")
    if not isinstance(actors, list) or len(actors) != len(expected_character_ids):
        raise ValueError("The composite actor count does not match the expected supporting characters.")
    actual_ids = [actor.get("character_id") if isinstance(actor, dict) else None for actor in actors]
    if actual_ids != expected_character_ids:
        raise ValueError(f"Unexpected composite characters: {actual_ids!r}.")

    boxes: list[tuple[float, float, float, float]] = []
    for actor in actors:
        gesture = actor.get("gesture")
        if gesture not in {"listening", "explaining"}:
            raise ValueError("General supporting-character composites must use listening/explaining behaviors.")
        values = [actor.get(key) for key in ("x", "y", "width_fraction", "height_fraction")]
        if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in values):
            raise ValueError("An actor placement contains non-finite coordinates.")
        x, y, width, height = (float(value) for value in values)
        if width <= 0 or height <= 0:
            raise ValueError("An actor placement has a non-positive footprint.")
        left, right = x - width / 2, x + width / 2
        top, bottom = y - height / 2, y + height / 2
        if left < 0.015 or right > 0.985 or top < 0.02 or bottom > 0.98:
            raise ValueError("An actor placement extends outside the portrait safe bounds.")
        if not (right <= 0.235 or left >= 0.765):
            raise ValueError("A supporting character overlaps the reserved central presenter area.")
        boxes.append((left, right, top, bottom))

    for index, first in enumerate(boxes):
        for second in boxes[index + 1:]:
            if first[0] < second[1] and second[0] < first[1] and first[2] < second[3] and second[2] < first[3]:
                raise ValueError("Supporting-character placement boxes overlap.")

    frames = sorted(snapshots_dir.glob("frame-*.png"))
    if len(frames) < 6:
        raise ValueError(f"Expected at least six composite frames; found {len(frames)}.")
    valid_frames = []
    for frame_path in frames:
        try:
            with Image.open(frame_path) as image:
                image.verify()
            with Image.open(frame_path) as image:
                if image.size != (720, 1280):
                    raise ValueError(f"Composite frame {frame_path.name} is not 720x1280.")
                if image.convert("RGBA").getchannel("A").getbbox() is None:
                    raise ValueError(f"Composite frame {frame_path.name} is fully transparent.")
        except OSError as exc:
            raise ValueError(f"Composite frame {frame_path.name} is not a readable PNG.") from exc
        valid_frames.append(frame_path.name)

    return {
        "status": "passed",
        "presenter_image": presenter_image,
        "character_ids": actual_ids,
        "gestures": [actor["gesture"] for actor in actors],
        "frame_count": len(valid_frames),
        "frames": valid_frames,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots-dir", type=Path, required=True)
    parser.add_argument("--layout", type=Path, default=Path("layout.json"))
    parser.add_argument("--presenter-image", required=True)
    parser.add_argument("--expected-character", action="append", required=True)
    args = parser.parse_args()

    layout = json.loads(args.layout.read_text(encoding="utf-8"))
    try:
        result = validate_composite(
            layout=layout,
            expected_character_ids=args.expected_character,
            presenter_image=args.presenter_image,
            presenter_image_path=Path(args.presenter_image),
            snapshots_dir=args.snapshots_dir,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print("Presenter-safe general-character composite passed: " + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
