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
    parser.add_argument("--performance-demo", action="store_true", help="Explicitly place one musician in the review-only violin playing pose.")
    parser.add_argument("--performance-events", help="Optional JSON beat/pitch event map under assets/performance-events/.")
    parser.add_argument("--performance-events-file", help="Optional external JSON beat/pitch map staged inside the output scene directory.")
    parser.add_argument("--presenter-image", help="Optional local presenter still under assets/.")
    parser.add_argument("--purpose", choices=("review", "production"), default="review",
                        help="Select review candidates or already-reviewed production characters.")
    parser.add_argument("--output-layout", help="Optional explicit path for the generated layout JSON.")
    args = parser.parse_args()

    id_mode = bool(args.candidate_id or args.left_candidate_id or args.right_candidate_id)
    role_mode = bool(args.candidate_role or args.left_role or args.right_role)
    if id_mode and role_mode:
        raise SystemExit("Use candidate IDs or role-based selection, not both.")
    if args.required_tag and not role_mode:
        raise SystemExit("--required-tag can only be used with role-based review selection.")
    if args.performance_demo and not (id_mode or role_mode):
        raise SystemExit("--performance-demo is only available for explicitly selected review candidates.")
    if (args.performance_events or args.performance_events_file) and not args.performance_demo:
        raise SystemExit("Performance event files require the explicit --performance-demo flag.")
    if args.performance_events and args.performance_events_file:
        raise SystemExit("Use --performance-events or --performance-events-file, not both.")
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
        if args.purpose != "review":
            raise SystemExit("--candidate-id is available only for explicit review candidates.")
        requested_ids = [args.candidate_id, args.candidate_id]
        review_mode = True
    elif args.left_candidate_id and args.right_candidate_id:
        if args.purpose != "review":
            raise SystemExit("Candidate IDs are available only for review layouts; use role selection for production.")
        requested_ids = [args.left_candidate_id, args.right_candidate_id]
        review_mode = True
    elif args.candidate_role:
        try:
            picked = select_character(library, role=args.candidate_role, purpose=args.purpose, required_tags=args.required_tag)
        except CharacterPickerError as exc:
            raise SystemExit(str(exc)) from exc
        if picked["character"] is None:
            qualifier = "production-approved" if args.purpose == "production" else "review-only"
            raise SystemExit(f"No {qualifier} character matches role {args.candidate_role!r}.")
        requested_ids = [picked["character"]["id"], picked["character"]["id"]]
        review_mode = args.purpose == "review"
    elif args.left_role and args.right_role:
        requested_ids = []
        for role in (args.left_role, args.right_role):
            try:
                picked = select_character(library, role=role, purpose=args.purpose, required_tags=args.required_tag)
            except CharacterPickerError as exc:
                raise SystemExit(str(exc)) from exc
            if picked["character"] is None:
                qualifier = "production-approved" if args.purpose == "production" else "review-only"
                raise SystemExit(f"No {qualifier} character matches role {role!r}.")
            requested_ids.append(picked["character"]["id"])
        review_mode = args.purpose == "review"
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

    performance_timeline = None
    if args.performance_events or args.performance_events_file:
        if args.performance_events_file:
            source_path = Path(args.performance_events_file).expanduser().resolve(strict=True)
            output_path = Path(args.output_layout).expanduser().resolve() if args.output_layout else SPIKE_ROOT / "layout.json"
            if not source_path.is_relative_to(output_path.parent.resolve()):
                raise SystemExit("External performance events must be staged inside the output scene directory.")
            if source_path.stat().st_size > 4 * 1024 * 1024:
                raise SystemExit("External performance event JSON exceeds the 4 MiB review limit.")
            event_source_label = source_path.name
        else:
            event_path = PurePosixPath(args.performance_events)
            if event_path.is_absolute() or ".." in event_path.parts or not args.performance_events.startswith("assets/performance-events/"):
                raise SystemExit("Performance events must use a safe local path under assets/performance-events/.")
            event_root = (SPIKE_ROOT / "assets" / "performance-events").resolve()
            source_path = (SPIKE_ROOT / Path(*event_path.parts)).resolve()
            if not source_path.is_relative_to(event_root):
                raise SystemExit("Performance events cannot resolve outside assets/performance-events/.")
            if not source_path.is_file():
                raise SystemExit("The requested performance event map does not exist.")
            event_source_label = event_path.as_posix()
        if not source_path.is_file():
            raise SystemExit("The requested performance event map does not exist.")
        try:
            source_events = json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit("The performance event map is not valid JSON: " + str(exc)) from exc
        if not isinstance(source_events, dict) or source_events.get("schema_version") != 1:
            raise SystemExit("The performance event map must use schema_version 1.")
        try:
            event_duration = float(source_events.get("duration_seconds", 4))
            confidence = float(source_events.get("confidence", 0))
            bpm = float(source_events.get("bpm", 0))
        except (TypeError, ValueError) as exc:
            raise SystemExit("The performance event timing fields must be numeric.") from exc
        if not 0.08 <= event_duration <= 600:
            raise SystemExit("The performance event duration must be between 0.08 and 600 seconds.")
        if not 0.28 <= confidence <= 1:
            raise SystemExit("Violin performance event confidence must be between 0.28 and 1.")
        if not 40 <= bpm <= 240:
            raise SystemExit("Performance event BPM must be between 40 and 240.")
        def clean_event_times(values, label):
            if not isinstance(values, list):
                raise SystemExit("Performance " + label + " must be a list.")
            cleaned = []
            for value in values:
                try:
                    number = float(value)
                except (TypeError, ValueError) as exc:
                    raise SystemExit("Performance " + label + " contain a non-numeric time.") from exc
                if not 0 <= number <= event_duration:
                    raise SystemExit("Performance " + label + " contain a time outside the event duration.")
                cleaned.append(round(number, 4))
            return sorted(set(cleaned))
        beats = clean_event_times(source_events.get("beat_times", []), "beat_times")
        downbeats = clean_event_times(source_events.get("downbeats", []), "downbeats")
        if len(beats) < 2:
            raise SystemExit("Performance events need at least two measured beat times.")
        source_notes = source_events.get("note_events", [])
        if not isinstance(source_notes, list) or len(source_notes) > 1000:
            raise SystemExit("Performance note_events must be a list containing at most 1000 events.")
        note_events = []
        for index, event in enumerate(source_notes):
            if not isinstance(event, dict):
                raise SystemExit(f"Performance note event {index} must be an object.")
            try:
                note_time = float(event.get("time"))
                note_value = float(event.get("note"))
                velocity_value = float(event.get("velocity", 76))
                note_duration = float(event.get("duration_seconds", event.get("durationSeconds", 0.2)))
            except (TypeError, ValueError) as exc:
                raise SystemExit(f"Performance note event {index} has invalid numeric fields.") from exc
            if (not note_value.is_integer() or not velocity_value.is_integer() or
                    not 0 <= note_time < event_duration or not 0 <= note_value <= 127 or
                    not 1 <= velocity_value <= 127 or not 0 < note_duration <= 8):
                raise SystemExit(f"Performance note event {index} is outside supported time, integer MIDI/velocity or duration bounds.")
            note_events.append({
                "time": round(note_time, 4),
                "note": int(note_value),
                "velocity": int(velocity_value),
                "duration_seconds": min(8, note_duration),
            })
        note_events.sort(key=lambda item: item["time"])
        event_map_source = str(source_events.get("event_map_source") or "")
        registered_review_fixtures = {
            "assets/performance-events/builtin-sampled-violin-arrangement.json":
                "builtin_review_midi_fixture",
            "assets/performance-events/first-position-demo.json":
                "authored_fingering_review_fixture",
        }
        if event_map_source == "creator_recording_pitch_analysis":
            if event_source_label != "creator-recording.events.json":
                raise SystemExit("Creator-recording event data must use its staged creator-recording filename.")
        elif event_map_source == "builtin_midi_arrangement":
            if (event_source_label != "builtin-midi-arrangement.events.json" or
                    source_events.get("source") != "midi:builtin-sampled-violin-arrangement.mid"):
                raise SystemExit("Built-in MIDI performance events must come from the registered Violin Prince MIDI arrangement.")
        else:
            fixture_source = registered_review_fixtures.get(event_source_label)
            if fixture_source is None:
                raise SystemExit(
                    "Performance notes must come from creator-recording pitch analysis, "
                    "the registered built-in MIDI arrangement, or an exact review-only fixture."
                )
            event_map_source = fixture_source
        minimum_note_events = 2 if event_map_source == "builtin_midi_arrangement" else 4
        if len(note_events) < minimum_note_events:
            raise SystemExit(
                "A violin performance review needs at least " + str(minimum_note_events) + " valid note events for this source."
            )
        performance_timeline = {
            "schema_version": 1,
            "source": str(source_events.get("source") or event_source_label),
            "event_map_source": event_map_source,
            "confidence": confidence,
            "bpm": bpm,
            "duration_seconds": event_duration,
            "beat_times": beats,
            "downbeats": downbeats,
            "note_events": note_events,
        }

    actors = []
    performance_demo_assigned = False
    for index, placement in enumerate(placed["placements"]):
        character_id = requested_ids[index]
        character = characters[character_id]
        # General-purpose supporting characters use the same neutral/listening
        # and explanatory behaviors. A musician is not forced into a performance
        # animation; bowing is reserved for an explicitly authored performance shot.
        gesture = "listening" if index == 0 else "explaining"
        if args.performance_demo and not performance_demo_assigned and character.get("performance_profile") == "violin_performance_preview_v1":
            gesture = "bowing"
            performance_demo_assigned = True
        actor_payload = {
            "id": placement["asset_id"],
            "character_id": character_id,
            "x": placement["x"],
            "y": placement["y"],
            "width_fraction": placement["width_fraction"],
            "height_fraction": placement["height_fraction"],
            "depth_plane": placement["depth_plane"],
            "gesture": gesture,
            "phase": round(index * 0.17, 4),
        }
        if gesture == "bowing" and performance_timeline is not None:
            actor_payload["performance_timeline"] = performance_timeline
        actors.append(actor_payload)

    if args.performance_demo and not performance_demo_assigned:
        raise SystemExit("--performance-demo needs the Ara studio violinist review candidate in one of the selected roles.")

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
    out = Path(args.output_layout).expanduser().resolve() if args.output_layout else SPIKE_ROOT / "layout.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    mode = "review-candidate" if review_mode else "technical-fixture"
    demo_note = " with an explicit violin playing demo" if args.performance_demo else ""
    if performance_timeline is not None:
        demo_note += f" ({len(performance_timeline['note_events'])} MIDI pitch events, beat-synchronized)"
    print(f"Generated {len(actors)} presenter-safe {mode} placements{demo_note}: {out}")


if __name__ == "__main__":
    main()
