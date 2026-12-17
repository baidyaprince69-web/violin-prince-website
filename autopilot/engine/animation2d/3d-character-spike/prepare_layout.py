#!/usr/bin/env python3
"""Generate presenter-safe layouts for the technical fixture or a review candidate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ENGINE))

from visual_asset_placer import smart_place_visual_assets  # noqa: E402

SPIKE_ROOT = Path(__file__).resolve().parent
LIBRARY_PATH = SPIKE_ROOT / "character-library.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candidate-id",
        help="Render one registered review candidate twice, using its listening and explaining clip mappings.",
    )
    args = parser.parse_args()

    library = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
    fixture_ids = library.get("preview_fixture_ids")
    if not isinstance(fixture_ids, list) or len(fixture_ids) != 1:
        raise SystemExit("The 3D fixture layout expects exactly one registered technical model.")
    fixture_id = fixture_ids[0]
    character_ids = {
        entry.get("id")
        for entry in library.get("characters", [])
        if isinstance(entry, dict)
    }
    if fixture_id not in character_ids:
        raise SystemExit("The preview fixture id is missing from the Character Library manifest.")

    if args.candidate_id:
        review_candidate_ids = library.get("review_candidate_ids")
        if not isinstance(review_candidate_ids, list) or args.candidate_id not in review_candidate_ids:
            raise SystemExit("The requested character is not registered as a review-only candidate.")
        character_id = args.candidate_id
        review_mode = True
    else:
        character_id = fixture_id
        review_mode = False

    result = smart_place_visual_assets(
        [
            {
                "asset_id": "character3d.listener",
                "render_type": "character3d",
                "width_fraction": 0.20,
                "height_fraction": 0.38,
            },
            {
                "asset_id": "character3d.explainer",
                "render_type": "character3d",
                "width_fraction": 0.20,
                "height_fraction": 0.38,
            },
        ],
        presenter_visible=True,
        canvas_width=720,
        canvas_height=1280,
    )
    if result["unplaced"] or len(result["placements"]) != 2:
        raise SystemExit(
            "The presenter-safe smart placer must fit both 3D character placements: "
            + json.dumps(result, sort_keys=True)
        )

    gesture_by_id = {
        "character3d.listener": ("listening", 0.0),
        "character3d.explainer": ("explaining", 1.05),
    }
    actors = []
    for placement in result["placements"]:
        gesture, phase = gesture_by_id[placement["asset_id"]]
        actors.append({
            "id": placement["asset_id"],
            "character_id": character_id,
            "x": placement["x"],
            "y": placement["y"],
            "width_fraction": placement["width_fraction"],
            "height_fraction": placement["height_fraction"],
            "depth_plane": placement["depth_plane"],
            "gesture": gesture,
            "phase": phase,
        })

    payload = {
        "schema_version": 1,
        "canvas": {"width": 720, "height": 1280},
        "presenter_reserved": result["diagnostics"]["presenter_reserved"],
        "placer_version": result["placer_version"],
        "review_candidate": review_mode,
        "actors": actors,
        "diagnostics": result["diagnostics"],
    }
    destination = SPIKE_ROOT / "layout.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    label = "review-candidate" if review_mode else "technical-fixture"
    print(f"Generated {len(actors)} presenter-safe {label} placements: {destination}")


if __name__ == "__main__":
    main()
