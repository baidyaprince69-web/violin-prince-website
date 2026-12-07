#!/usr/bin/env python3
"""Prepare a complete, audio-synchronised music-video project with depth-aware direction.

This prepares Motion/HyperFrames inputs only. It never renders, schedules, uploads
or publishes. The approved character manifest is copied unchanged from the rig
bundle through the base project into the Director project.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import shutil
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from create_full_body_performance_preview import build_preview_project  # noqa: E402
from create_master_director_video_project import (  # noqa: E402
    DirectorVideoProjectError,
    create_master_director_video_project,
)


class MusicVideoProjectError(RuntimeError):
    """The audio, Director plan or preserved rig could not form a safe project."""


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MusicVideoProjectError(f"{label} could not be read: {exc}") from exc
    if not isinstance(value, dict):
        raise MusicVideoProjectError(f"{label} must be a JSON object.")
    return value


def _manifest_digest(characters: list[dict[str, Any]]) -> str:
    payload = json.dumps(characters, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def prepare_music_video_project(
    rig_bundle_dir: str | Path,
    audio_path: str | Path,
    director_plan_path: str | Path,
    output_dir: str | Path,
    *,
    music_map_path: str | Path | None = None,
    bpm: float | None = None,
) -> dict[str, Any]:
    """Build the real track-length performance base and compile story depth planes."""
    bundle = Path(rig_bundle_dir).resolve(strict=True)
    audio = Path(audio_path).resolve(strict=True)
    plan_path = Path(director_plan_path).resolve(strict=True)
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    base_dir = output / "base-performance"
    director_dir = output / "master-director"
    base_dir.mkdir(parents=True, exist_ok=True)
    director_dir.mkdir(parents=True, exist_ok=True)

    try:
        base_summary = build_preview_project(
            bundle,
            base_dir,
            audio_path=audio,
            bpm=bpm,
            music_map_path=music_map_path,
        )
        base_path = base_dir / "project.json"
        if not base_path.is_file():
            raise MusicVideoProjectError("Full-body audio project builder did not save project.json.")
        base_on_disk = _read_json(base_path, "Audio-aligned base project")
        if not isinstance(base_summary, dict) or base_summary.get("duration_seconds") is None:
            raise MusicVideoProjectError("Full-body audio builder did not return a valid duration summary.")

        base_characters = base_on_disk.get("characters")
        if not isinstance(base_characters, list) or len(base_characters) != 1:
            raise MusicVideoProjectError("Exactly one approved Violin Prince rig must be present.")
        original_digest = _manifest_digest(base_characters)

        result = create_master_director_video_project(
            base_path,
            plan_path,
            director_dir / "project.json",
        )
        compiled = _read_json(director_dir / "project.json", "Compiled music-video Director project")
        if compiled.get("characters") != base_characters:
            raise MusicVideoProjectError("The Director handoff changed the approved character rig manifest.")
        if _manifest_digest(compiled["characters"]) != original_digest:
            raise MusicVideoProjectError("Character rig manifest checksum changed during compilation.")

        source_assets = base_dir / "assets"
        destination_assets = director_dir / "assets"
        if source_assets.is_dir():
            shutil.copytree(source_assets, destination_assets, dirs_exist_ok=True)

        diagnostics = compiled.get("diagnostics") or {}
        report = {
            "status": "music_video_project_prepared",
            "production_format": "music_video",
            "duration_seconds": float(compiled["duration_seconds"]),
            "shot_count": len(compiled.get("scenes") or []),
            "music_sync_source": diagnostics.get("source_audio_timing_source"),
            "music_sync_cue_count": diagnostics.get("music_sync_cue_count", 0),
            "story_depth_plane_object_count": diagnostics.get("story_depth_plane_object_count", 0),
            "story_depth_plane_counts": diagnostics.get("story_depth_plane_counts", {}),
            "camera_linked_environment_depth": diagnostics.get("camera_linked_environment_depth") is True,
            "character_rig_manifest_sha256": original_digest,
            "character_rig_manifest_preserved": diagnostics.get("character_rig_manifest_preserved") is True,
            "rendered": False,
            "published": False,
            "scheduled": False,
            "publishing_enabled": False,
            "base_project": str(base_path),
            "director_project": str(director_dir / "project.json"),
        }
        if not report["camera_linked_environment_depth"] or not report["character_rig_manifest_preserved"]:
            raise MusicVideoProjectError("Depth integration or frozen rig preservation did not pass.")
        report_path = output / "music-video-project-report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("MUSIC_VIDEO_PROJECT=" + json.dumps(report, ensure_ascii=False), flush=True)
        return report
    except (ValueError, OSError, KeyError, TypeError, DirectorVideoProjectError) as exc:
        raise MusicVideoProjectError(str(exc)) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rig-bundle", required=True, help="Approved, source-aligned full-body rig bundle.")
    parser.add_argument("--audio", required=True, help="The complete creator WAV recording.")
    parser.add_argument("--director-plan", required=True, help="Validated music-video Director JSON plan.")
    parser.add_argument("--music-map", default="", help="Optional measured beat/note event map matching the WAV.")
    parser.add_argument("--bpm", type=float, default=None, help="Optional verified BPM when no map is supplied.")
    parser.add_argument("--output-dir", required=True, help="Destination for preview-only project files.")
    args = parser.parse_args()
    try:
        prepare_music_video_project(
            args.rig_bundle,
            args.audio,
            args.director_plan,
            args.output_dir,
            music_map_path=args.music_map or None,
            bpm=args.bpm,
        )
        return 0
    except (MusicVideoProjectError, ValueError) as exc:
        print("Music-video preparation stopped safely: " + str(exc)[:1600], file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
