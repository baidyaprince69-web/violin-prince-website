"""Deterministic collision-aware placement for catalogued scene assets."""
from __future__ import annotations

from typing import Any

PLACER_VERSION = "1.0.0"
CANVAS_WIDTH = 720
CANVAS_HEIGHT = 1280


class VisualAssetPlacementError(ValueError):
    """Raised when the placement request is malformed."""


def _overlaps(left: dict[str, float], right: dict[str, float], padding: float = 0.012) -> bool:
    return not (
        left["right"] + padding <= right["left"]
        or right["right"] + padding <= left["left"]
        or left["bottom"] + padding <= right["top"]
        or right["bottom"] + padding <= left["top"]
    )


def _box(x: float, y: float, width: float, height: float) -> dict[str, float]:
    return {"left": x, "top": y, "right": x + width, "bottom": y + height}


def smart_place_visual_assets(
    items: list[dict[str, Any]],
    *,
    presenter_visible: bool = False,
    graphic_layout: bool = False,
    existing_objects: list[dict[str, Any]] | None = None,
    canvas_width: int = CANVAS_WIDTH,
    canvas_height: int = CANVAS_HEIGHT,
) -> dict[str, Any]:
    """Place selected assets into open screen regions without covering the presenter.

    Coordinates returned for image items are normalized top-left coordinates.
    Coordinates returned for vector items are normalized centre coordinates.
    Existing authored stagecraft objects are treated as occupied screen space.
    """
    if not isinstance(items, list) or len(items) > 12:
        raise VisualAssetPlacementError("Placement accepts an array of at most 12 visual assets.")
    if not isinstance(canvas_width, int) or not isinstance(canvas_height, int) or canvas_width <= 0 or canvas_height <= 0:
        raise VisualAssetPlacementError("Placement canvas dimensions must be positive integers.")
    existing_objects = existing_objects or []
    occupied: list[dict[str, float]] = []
    reserved: list[dict[str, float]] = []

    if presenter_visible:
        # The full-body/upper-body presenter is kept in the central safe region.
        reserved.append(
            _box(.47, .06, .50, .88) if graphic_layout
            else _box(.235, .07, .53, .86)
        )
    if graphic_layout:
        reserved.append(_box(.025, .19, .43, .61))

    for item in existing_objects:
        if not isinstance(item, dict):
            continue
        try:
            x, y = float(item.get("x", .5)), float(item.get("y", .5))
            size = max(8.0, min(260.0, float(item.get("size", 28))))
        except (TypeError, ValueError):
            continue
        radius_x, radius_y = size / canvas_width, size / canvas_height
        occupied.append(_box(x - radius_x, y - radius_y, radius_x * 2, radius_y * 2))

    # Each row is spaced far enough apart for the largest supported transparent cutouts.
    image_slots = (
        [(x, y) for y in (.10, .32, .54, .76) for x in (.018, .79)]
        if presenter_visible and not graphic_layout else
        [(x, y) for y in (.025, .865) for x in (.04, .72)]
        if graphic_layout else
        [(x, y) for y in (.12, .42, .72) for x in (.08, .38, .68)]
    )
    vector_slots = (
        [(x, y) for y in (.15, .35, .55, .75, .91) for x in (.105, .895)]
        if presenter_visible and not graphic_layout else
        [(x, y) for y in (.08, .92) for x in (.12, .88)]
        if graphic_layout else
        [(x, y) for y in (.20, .50, .80) for x in (.20, .50, .80)]
    )
    # Full-body 3D assets need a portrait bounding box rather than the
    # square radius used for vector props. Keep supporting actors outside
    # the presenter reservation and provide a slightly larger empty-shot slot.
    character3d_slots = (
        [(0.12, 0.62), (0.88, 0.62)]
        if presenter_visible and not graphic_layout else
        [(0.30, 0.62), (0.70, 0.62)]
    )

    placements: list[dict[str, Any]] = []
    unplaced: list[dict[str, str]] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or not str(item.get("asset_id") or "").strip():
            raise VisualAssetPlacementError(f"Placement item {index + 1} needs an asset_id.")
        render_type = str(item.get("render_type") or "vector").casefold()
        if render_type not in {"image", "vector", "character3d"}:
            raise VisualAssetPlacementError(f"Unsupported placement render_type: {render_type}.")
        try:
            requested_size = float(item.get("size", 68 if render_type == "image" else 32))
        except (TypeError, ValueError) as exc:
            raise VisualAssetPlacementError("Placement size must be numeric.") from exc
        size = max(18.0 if render_type == "vector" else 42.0, min(110.0 if render_type == "image" else 72.0, requested_size))
        if render_type == "image":
            candidates = image_slots
        elif render_type == "character3d":
            candidates = character3d_slots
        else:
            candidates = vector_slots
        selected = None
        for slot_index, (slot_x, slot_y) in enumerate(candidates):
            if render_type == "image":
                width = min(2 * size / canvas_width, .30)
                height = min(2 * size / canvas_height, .24)
                candidate_box = _box(slot_x, slot_y, width, height)
                if candidate_box["right"] > .985 or candidate_box["bottom"] > .985:
                    continue
                payload = {"x": round(slot_x, 4), "y": round(slot_y, 4), "size": round(size, 2)}
            elif render_type == "character3d":
                try:
                    width_fraction = float(item.get(
                        "width_fraction",
                        .22 if presenter_visible else .30
                    ))
                    height_fraction = float(item.get(
                        "height_fraction",
                        .38 if presenter_visible else .50
                    ))
                except (TypeError, ValueError) as exc:
                    raise VisualAssetPlacementError(
                        "3D character width_fraction and height_fraction must be numeric."
                    ) from exc
                if not (.08 <= width_fraction <= .34 and .24 <= height_fraction <= .58):
                    raise VisualAssetPlacementError(
                        "3D character bounds must use width .08–.34 and height .24–.58 of the canvas."
                    )
                candidate_box = _box(
                    slot_x - width_fraction / 2,
                    slot_y - height_fraction / 2,
                    width_fraction,
                    height_fraction,
                )
                if (
                    candidate_box["left"] < .015 or candidate_box["right"] > .985
                    or candidate_box["top"] < .02 or candidate_box["bottom"] > .98
                ):
                    continue
                payload = {
                    "x": round(slot_x, 4),
                    "y": round(slot_y, 4),
                    "width_fraction": round(width_fraction, 4),
                    "height_fraction": round(height_fraction, 4),
                }
            else:
                radius_x, radius_y = size / canvas_width, size / canvas_height
                candidate_box = _box(slot_x - radius_x, slot_y - radius_y, radius_x * 2, radius_y * 2)
                if candidate_box["left"] < .015 or candidate_box["right"] > .985 or candidate_box["top"] < .02 or candidate_box["bottom"] > .98:
                    continue
                payload = {"x": round(slot_x, 4), "y": round(slot_y, 4), "size": round(size, 2)}
            if any(_overlaps(candidate_box, box) for box in reserved):
                continue
            if any(_overlaps(candidate_box, box) for box in occupied):
                continue
            selected = (payload, candidate_box, slot_index)
            break
        if selected is None:
            unplaced.append({
                "asset_id": str(item["asset_id"]),
                "reason": "No collision-free screen region remains after presenter, graphics and existing-object reservations.",
            })
            continue
        payload, candidate_box, slot_index = selected
        occupied.append(candidate_box)
        placements.append({
            "asset_id": str(item["asset_id"]),
            "render_type": render_type,
            **payload,
            "depth_plane": str(item.get("depth_plane") or ("midground" if presenter_visible else "midground")),
            "slot_index": slot_index,
        })

    return {
        "placer_version": PLACER_VERSION,
        "placements": placements,
        "unplaced": unplaced,
        "diagnostics": {
            "presenter_reserved": presenter_visible,
            "graphics_reserved": graphic_layout,
            "existing_object_count": len(existing_objects),
            "placed_count": len(placements),
            "unplaced_count": len(unplaced),
            "collision_free": True,
        },
    }
