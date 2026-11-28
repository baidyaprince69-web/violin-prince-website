#!/usr/bin/env python3
"""Generate a complete music-video storyboard from a creative brief and measured audio map.

Only timing metadata is sent to the read-only creative provider; the audio file
and character assets remain local to the production workflow.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from copilot_director_provider import (  # noqa: E402
    CopilotDirectorError,
    generate_director_plan,
    write_director_plan,
)


def _read_object(path: str | Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} could not be read as JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain a JSON object.")
    return value


def build_music_video_context(
    brief: dict[str, Any],
    music_map: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a compact prompt context from the actual decoded music map."""
    duration = music_map.get("duration_seconds")
    bpm = music_map.get("bpm")
    confidence = music_map.get("confidence")
    beats = music_map.get("beat_times")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 20 <= float(duration) <= 600:
        raise ValueError("Measured music-map duration must be between 20 and 600 seconds.")
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not 40 <= float(bpm) <= 240:
        raise ValueError("Measured music-map BPM must be between 40 and 240.")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or float(confidence) < 0.28:
        raise ValueError("Measured music-map beat confidence must be at least 0.28.")
    if not isinstance(beats, list) or len(beats) < 2:
        raise ValueError("Measured music map must contain at least two beat times.")

    timing = {
        "duration_seconds": float(duration),
        "bpm": float(bpm),
        "confidence": float(confidence),
        "beat_times": beats,
        "downbeats": music_map.get("downbeats") or [],
        "section_markers": brief.get("section_markers") or [],
    }
    title = str(brief.get("title") or brief.get("song_title") or "").strip()
    theme = str(brief.get("theme") or brief.get("song_theme") or "").strip()
    if not title or not theme:
        raise ValueError("Music-video brief requires title and theme.")
    context = {
        "title": title,
        "topic": theme,
        "creative_brief": str(brief.get("creative_brief") or brief.get("song_meaning") or ""),
        "mood": str(brief.get("mood") or ""),
        "emotional_direction": brief.get("emotional_direction") or [],
        "visual_preferences": brief.get("visual_preferences") or {},
        "audio_timing": timing,
    }
    preferences = brief.get("creator_preferences") or {}
    if not isinstance(preferences, dict):
        raise ValueError("creator_preferences must be a JSON object.")
    return context, preferences


def extract_creator_music_map(base_project: dict[str, Any]) -> dict[str, Any]:
    """Extract only the measured, audio-derived music map from a private base project."""
    scenes = base_project.get("scenes")
    if not isinstance(scenes, list):
        raise ValueError("Base project must contain a scenes array.")

    candidates: list[dict[str, Any]] = []
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        actions = scene.get("character_actions")
        if not isinstance(actions, dict):
            continue
        for action in actions.values():
            if not isinstance(action, dict):
                continue
            sync = action.get("music_sync")
            if isinstance(sync, dict) and sync.get("audio_attached") is True:
                candidates.append(sync)

    if not candidates:
        raise ValueError(
            "Base project has no attached creator-audio music_sync map. "
            "Build it from the actual WAV, not a preview tempo grid."
        )

    first = candidates[0]
    required = ("duration_seconds", "bpm", "confidence", "beat_times", "downbeats", "onsets", "note_events")
    missing = [key for key in required if key not in first]
    if missing:
        raise ValueError("Creator music_sync map is missing: " + ", ".join(missing))
    duration = first.get("duration_seconds")
    note_events = first.get("note_events")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 20 <= float(duration) <= 600:
        raise ValueError("Creator recording duration must be between 20 and 600 seconds.")
    if not isinstance(note_events, list) or len(note_events) < 4:
        raise ValueError("Creator recording must contain at least four measured violin note events.")
    if first.get("event_map_source") != "creator_recording_pitch_analysis":
        raise ValueError(
            "The base project must derive its note events from creator-recording pitch analysis, "
            "not a sampled or preview arrangement."
        )

    # All visible performer shots must use the same source-derived timing map.
    signature = (
        round(float(first["duration_seconds"]), 4),
        round(float(first["bpm"]), 4),
        tuple(round(float(value), 4) for value in first["beat_times"]),
        tuple(round(float(event["time"]), 4) for event in note_events),
    )
    for sync in candidates[1:]:
        other = (
            round(float(sync.get("duration_seconds", -1)), 4),
            round(float(sync.get("bpm", -1)), 4),
            tuple(round(float(value), 4) for value in sync.get("beat_times", [])),
            tuple(round(float(event["time"]), 4) for event in sync.get("note_events", [])),
        )
        if other != signature:
            raise ValueError("Base project contains inconsistent creator-audio maps across performer shots.")

    # Preserve the full source-derived event map for the private project-preparation
    # stage; only build_music_video_context's compact timing fields go to the Director.
    creator_map = dict(first)
    creator_map["audio_source"] = "creator_recorded_violin"
    return creator_map


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", required=True, help="JSON brief with title, theme, mood and creative direction.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--music-map", default="", help="Measured event map generated from the actual audio.")
    source.add_argument("--base-project", default="", help="Private full-body base project built from the creator WAV.")
    parser.add_argument("--output", required=True, help="Destination JSON for the validated Director plan.")
    parser.add_argument("--music-map-output", default="", help="Optional private destination for the extracted full event map.")
    parser.add_argument("--preferences", default="", help="Optional JSON file of creator preferences.")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    try:
        brief = _read_object(args.brief, "Music-video brief")
        if args.base_project:
            base_project = _read_object(args.base_project, "Creator-audio base project")
            music_map = extract_creator_music_map(base_project)
        else:
            music_map = _read_object(args.music_map, "Measured music map")
        context, preferences = build_music_video_context(brief, music_map)
        if args.preferences:
            preferences = _read_object(args.preferences, "Creator preferences")
        plan = generate_director_plan(
            context,
            creator_preferences=preferences,
            production_format="music_video",
            timeout_seconds=args.timeout,
        )
        destination = write_director_plan(plan, args.output)
        music_map_destination = ""
        if args.music_map_output or args.base_project:
            map_path = Path(args.music_map_output).expanduser() if args.music_map_output else Path(args.output).expanduser().with_suffix(".music-map.json")
            map_path.parent.mkdir(parents=True, exist_ok=True)
            map_path.write_text(json.dumps(music_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            music_map_destination = str(map_path.resolve())
        summary = {
            "status": "music_video_director_plan_created",
            "production_format": "music_video",
            "duration_seconds": context["audio_timing"]["duration_seconds"],
            "measured_bpm": context["audio_timing"]["bpm"],
            "measured_beat_count": len(context["audio_timing"]["beat_times"]),
            "measured_note_event_count": len(music_map.get("note_events") or []),
            "shot_count": len(plan["storyboard"]["shots"]),
            "published": False,
            "output": str(destination),
            "music_map_output": music_map_destination,
        }
        print("MUSIC_VIDEO_DIRECTOR_PLAN=" + json.dumps(summary, ensure_ascii=False), flush=True)
        return 0
    except (ValueError, OSError, KeyError, TypeError, CopilotDirectorError) as exc:
        print("Music-video Director stopped safely: " + str(exc)[:1600], file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
