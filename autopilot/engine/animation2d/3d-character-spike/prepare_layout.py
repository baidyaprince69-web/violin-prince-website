#!/usr/bin/env python3
"""Generate presenter-safe layouts for the fixture or one/two review candidates."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PurePosixPath

ENGINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ENGINE))

from visual_asset_placer import smart_place_visual_assets  # noqa: E402
from character_picker import CharacterPickerError, select_character  # noqa: E402

SPIKE_ROOT = Path(__file__).resolve().parent
LIBRARY_PATH = SPIKE_ROOT / "character-library.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-id", help="Render one registered review candidate twice.")
    parser.add_argument("--left-candidate-id", help="Review candidate for left safe zone.")
    parser.add_argument("--right-candidate-id", help="Review candidate for right safe zone.")
    parser.add_argument("--candidate-role", help="Select one review candidate by role and render it twice.")
    parser.add_argument("--left-role", help="Select the left review candidate by role.")
    parser.add_argument("--right-role", help="Select the right review candidate by role.")
    parser.add_argument("--required-tag", action="append", default=[], help="Require this exact semantic tag (repeatable).")
    parser.add_argument("--presenter-image", help="Optional local presenter still under assets/.")
    args = parser.parse_args()

    id_mode = bool(args.candidate_id or args.left_candidate_id or args.right_candidate_id)
    role_mode = bool(args.candidate_role or args.left_role or args.right_role)
    if id_mode and role_mode:
        raise SystemExit("Use candidate IDs or role-based selection, not both.")
    if args.required_tag and not role_mode:
        raise SystemExit("--required-tag can only be used with role-based review selection.")
    if args.candidate_id and (args.left_candidate_id or args.right_candidate_id):
        raise SystemExit("Use --candidate-id or the left/right ID pair, not both.")
    if bool(args.left_candidate_id) != bool(args.right_candidate_id):
        raise SystemExit("Both left and right candidate ids are required together.")
    if args.candidate_role and (args.left_role or args.right_role):
        raise SystemExit("Use --candidate-role or the left/right role pair, not both.")
    if bool(args.left_role) != bool(args.right_role):
        raise SystemExit("Both --left-role and --right-role are required together.")

    library = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
    fixtures = library.get("preview_fixture_ids")
    if not isinstance(fixtures, list) or len(fixtures) != 1:
        raise SystemExit("The 3D fixture layout expects exactly one technical model.")
    fixture_id = fixtures[0]
    characters = {entry.get("id"): entry for entry in library.get("characters", []) if isinstance(entry, dict)}
    if fixture_id not in characters:
        raise SystemExit("The preview fixture id is missing from the Character Library manifest.")
    review_ids = library.get("review_candidate_ids")
    if not isinstance(review_ids, list):
        raise SystemExit("The Character Library has no review-candidate inventory.")

    if args.candidate_id:
        requested_ids = [args.candidate_id, args.candidate_id]
        review_mode = True
    elif args.left_candidate_id and args.right_candidate_id:
        requested_ids = [args.left_candidate_id, args.right_candidate_id]
        review_mode = True
    elif args.candidate_role:
        try:
            picked = select_character(library, role=args.candidate_role, purpose="review", required_tags=args.required_tag)
        except CharacterPickerError as exc:
            raise SystemExit(str(exc)) from exc
        if picked["character"] is None:
            raise SystemExit(f"No review-only character matches role {args.candidate_role!r}.")
        requested_ids = [picked["character"]["id"], picked["character"]["id"]]
        review_mode = True
    elif args.left_role and args.right_role:
        requested_ids = []
        for role in (args.left_role, args.right_role):
            try:
                picked = select_character(library, role=role, purpose="review", required_tags=args.required_tag)
            except CharacterPickerError as exc:
                raise SystemExit(str(exc)) from exc
            if picked["character"] is None:
                raise SystemExit(f"No review-only character matches role {role!r}.")
            requested_ids.append(picked["character"]["id"])
        review_mode = True
    else:
        if args.required_tag:
            raise SystemExit("--required-tag can only be used with role-based review selection.")
        requested_ids = [fixture_id, fixture_id]
        review_mode = False

    for character_id in requested_ids:
        if character_id not in characters:
            raise SystemExit("A requested character id is not registered in the Character Library.")
        if review_mode and character_id not in review_ids:
            raise SystemExit("A requested character is not registered as a review-only candidate.")

    presenter_background = None
    if args.presenter_image:
        image_path = PurePosixPath(args.presenter_image)
        if image_path.is_absolute() or ".." in image_path.parts or not args.presenter_image.startswith("assets/"):
            raise SystemExit("The presenter reference must be a safe relative path under assets/.")
        if not (SPIKE_ROOT / Path(*image_path.parts)).is_file():
            raise SystemExit("The requested presenter reference image does not exist.")
        presenter_background = image_path.as_posix()

    placed = smart_place_visual_assets(
        [
            {"asset_id": "character3d.listener", "render_type": "character3d",
             "width_fraction": 0.20, "height_fraction": 0.48},
            {"asset_id": "character3d.explainer", "render_type": "character3d",
             "width_fraction": 0.20, "height_fraction": 0.48},
        ],
        presenter_visible=True,
        canvas_width=720,
        canvas_height=1280,
    )
    if placed["unplaced"] or len(placed["placements"]) != 2:
        raise SystemExit("The presenter-safe smart placer must fit both 3D actor placements: " + json.dumps(placed, sort_keys=True))

    actors = []
    for index, placement in enumerate(placed["placements"]):
        character_id = requested_ids[index]
        character = characters[character_id]
        # General-purpose supporting characters use the same neutral/listening
        # and explanatory behaviors. A musician is not forced into a performance
        # animation; bowing is reserved for an explicitly authored performance shot.
        gesture = "listening" if index == 0 else "explaining"
        actors.append({
            "id": placement["asset_id"],
            "character_id": character_id,
            "x": placement["x"],
            "y": placement["y"],
            "width_fraction": placement["width_fraction"],
            "height_fraction": placement["height_fraction"],
            "depth_plane": placement["depth_plane"],
            "gesture": gesture,
            "phase": round(index * 0.17, 4),
        })

    payload = {
        "schema_version": 1,
        "canvas": {"width": 720, "height": 1280},
        "presenter_reserved": placed["diagnostics"]["presenter_reserved"],
        "placer_version": placed["placer_version"],
        "review_candidate": review_mode,
        "presenter_background": presenter_background,
        "actors": actors,
        "diagnostics": placed["diagnostics"],
    }
    out = SPIKE_ROOT / "layout.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    mode = "review-candidate" if review_mode else "technical-fixture"
    print(f"Generated {len(actors)} presenter-safe {mode} placements: {out}")


if __name__ == "__main__":
    main()
