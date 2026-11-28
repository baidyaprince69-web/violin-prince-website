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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", required=True, help="JSON brief with title, theme, mood and creative direction.")
    parser.add_argument("--music-map", required=True, help="Measured beat map generated from the actual audio.")
    parser.add_argument("--output", required=True, help="Destination JSON for the validated Director plan.")
    parser.add_argument("--preferences", default="", help="Optional JSON file of creator preferences.")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    try:
        brief = _read_object(args.brief, "Music-video brief")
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
        summary = {
            "status": "music_video_director_plan_created",
            "production_format": "music_video",
            "duration_seconds": context["audio_timing"]["duration_seconds"],
            "measured_bpm": context["audio_timing"]["bpm"],
            "measured_beat_count": len(context["audio_timing"]["beat_times"]),
            "shot_count": len(plan["storyboard"]["shots"]),
            "published": False,
            "output": str(destination),
        }
        print("MUSIC_VIDEO_DIRECTOR_PLAN=" + json.dumps(summary, ensure_ascii=False), flush=True)
        return 0
    except (ValueError, CopilotDirectorError) as exc:
        print("Music-video Director stopped safely: " + str(exc)[:1600], file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
