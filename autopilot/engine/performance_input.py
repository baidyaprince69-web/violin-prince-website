"""Validated performance inputs for scheduled Violin Prince production.

MIDI arrangements and creator-recorded audio are deliberately distinct sources.
A MIDI arrangement may drive the fingering/bow timeline and a CC0 sampled
violin rendering, but it must never be labelled as a creator recording.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


ENGINE_DIR = Path(__file__).resolve().parent
DEFAULT_MIDI_SIDECAR = Path(
    "animation2d/3d-character-spike/assets/performance-events/"
    "builtin-sampled-violin-arrangement.json"
)


class PerformanceInputError(ValueError):
    """Raised when a performance input is missing, ambiguous, or invalid."""


def resolve_midi_sidecar_path(
    path: str | Path | None = None,
    *,
    engine_dir: str | Path | None = None,
) -> tuple[Path, str]:
    """Resolve an engine-relative sidecar without permitting path escape."""
    root = Path(engine_dir or ENGINE_DIR).resolve()
    supplied = Path(path) if path is not None and str(path).strip() else DEFAULT_MIDI_SIDECAR
    if supplied.is_absolute():
        candidate = supplied.resolve()
    else:
        candidate = (root / supplied).resolve()
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise PerformanceInputError(
            "MIDI performance sidecar must remain inside autopilot/engine."
        ) from exc
    if not candidate.is_file():
        raise PerformanceInputError(
            "MIDI performance sidecar does not exist: " + relative.as_posix()
        )
    return candidate, relative.as_posix()


def validate_midi_performance_sidecar(
    payload: Any,
    *,
    sidecar_path: str = "",
) -> dict[str, Any]:
    """Validate an imported monophonic violin event map before rendering."""
    if not isinstance(payload, dict):
        raise PerformanceInputError("MIDI performance sidecar must be a JSON object.")
    if payload.get("schema_version") != 1:
        raise PerformanceInputError("Unsupported MIDI performance sidecar schema.")
    source = str(payload.get("source") or "").strip()
    if not source.startswith("midi:") or source == "midi:":
        raise PerformanceInputError("MIDI sidecar must retain its original MIDI filename provenance.")

    try:
        bpm = float(payload.get("bpm"))
        duration = float(payload.get("duration_seconds"))
        confidence = float(payload.get("confidence"))
    except (TypeError, ValueError) as exc:
        raise PerformanceInputError("MIDI sidecar tempo, duration, and confidence must be numeric.") from exc
    if not math.isfinite(bpm) or not 40 <= bpm <= 240:
        raise PerformanceInputError("MIDI arrangement tempo must be between 40 and 240 BPM.")
    if not math.isfinite(duration) or not 20 <= duration <= 60:
        raise PerformanceInputError("MIDI arrangement duration must be between 20 and 60 seconds.")
    if not math.isfinite(confidence) or not 0.9 <= confidence <= 1.0:
        raise PerformanceInputError("MIDI arrangement confidence must be between 0.90 and 1.00.")

    raw_events = payload.get("note_events")
    if not isinstance(raw_events, list) or len(raw_events) < 4:
        raise PerformanceInputError("MIDI arrangement must contain at least four note events.")

    events: list[dict[str, Any]] = []
    previous_start = -1.0
    previous_end = -1.0
    for index, raw in enumerate(raw_events):
        if not isinstance(raw, dict):
            raise PerformanceInputError(f"MIDI note event {index + 1} must be an object.")
        try:
            start = float(raw.get("time"))
            length = float(raw.get("duration_seconds"))
            note = int(raw.get("note"))
            velocity = int(raw.get("velocity"))
        except (TypeError, ValueError) as exc:
            raise PerformanceInputError(f"MIDI note event {index + 1} has invalid numeric fields.") from exc
        if (
            not math.isfinite(start) or not math.isfinite(length)
            or start < 0 or length <= 0 or start + length > duration + 0.02
            or not 0 <= note <= 127 or not 1 <= velocity <= 127
        ):
            raise PerformanceInputError(f"MIDI note event {index + 1} is outside the valid timeline or MIDI range.")
        if start < previous_start:
            raise PerformanceInputError("MIDI note events must be sorted by onset time.")
        if previous_end >= 0 and start < previous_end - 0.015:
            raise PerformanceInputError("MIDI performance input must be monophonic; overlapping notes were found.")
        previous_start = start
        previous_end = start + length
        events.append({
            "time": round(start, 4),
            "note": note,
            "velocity": velocity,
            "duration_seconds": round(length, 4),
        })

    def clean_timeline(name: str, *, required: bool) -> list[float]:
        values = payload.get(name)
        if not isinstance(values, list) or (required and len(values) < 2):
            raise PerformanceInputError(f"MIDI sidecar {name} must contain at least two timestamps.")
        cleaned: list[float] = []
        for value in values:
            try:
                timestamp = float(value)
            except (TypeError, ValueError) as exc:
                raise PerformanceInputError(f"MIDI sidecar {name} contains a non-numeric timestamp.") from exc
            if not math.isfinite(timestamp) or timestamp < 0 or timestamp > duration + 0.02:
                raise PerformanceInputError(f"MIDI sidecar {name} contains an out-of-range timestamp.")
            if cleaned and timestamp <= cleaned[-1]:
                raise PerformanceInputError(f"MIDI sidecar {name} must be strictly increasing.")
            cleaned.append(round(timestamp, 4))
        return cleaned

    beat_times = clean_timeline("beat_times", required=True)
    downbeats = clean_timeline("downbeats", required=False)
    if abs(beat_times[0]) > 0.001 or abs(beat_times[-1] - duration) > 0.02:
        raise PerformanceInputError("MIDI beat grid must start at zero and reach the arrangement end.")
    expected_beat_seconds = 60.0 / bpm
    if any(
        abs((right - left) - expected_beat_seconds) > 0.02
        for left, right in zip(beat_times, beat_times[1:])
    ):
        raise PerformanceInputError("MIDI beat grid spacing does not match the declared tempo.")

    metadata = payload.get("midi_metadata")
    if not isinstance(metadata, dict):
        raise PerformanceInputError("MIDI sidecar is missing track and fingering metadata.")
    try:
        unsupported = int(metadata.get("unsupported_first_position_notes", 0) or 0)
        mapped = int(metadata.get("mapped_first_position_notes", 0) or 0)
        open_strings = int(metadata.get("open_string_notes", 0) or 0)
    except (TypeError, ValueError) as exc:
        raise PerformanceInputError("MIDI fingering metadata counts must be integers.") from exc
    if min(unsupported, mapped, open_strings) < 0:
        raise PerformanceInputError("MIDI fingering metadata counts cannot be negative.")
    if unsupported != 0:
        raise PerformanceInputError("MIDI arrangement contains notes unsupported by the approved first-position rig.")
    if mapped + open_strings < 4:
        raise PerformanceInputError("MIDI arrangement does not contain enough mapped violin notes.")

    return {
        "schema_version": 1,
        "performance_mode": "midi_arrangement",
        "source_type": "midi_arrangement",
        "source": source,
        "sidecar_path": str(sidecar_path),
        "bpm": bpm,
        "duration_seconds": duration,
        "confidence": confidence,
        "beat_times": beat_times,
        "downbeats": downbeats,
        "note_events": events,
        "midi_metadata": dict(metadata),
        "audio_rendering": "cc0_multisampled_violin",
        "performance_claim": (
            "MIDI-led violin arrangement with CC0 multisampled audio; "
            "not a creator-recorded violin take."
        ),
    }


def load_midi_performance_sidecar(
    path: str | Path | None = None,
    *,
    engine_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load and validate the requested MIDI arrangement from the engine tree."""
    resolved, relative = resolve_midi_sidecar_path(path, engine_dir=engine_dir)
    try:
        payload = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PerformanceInputError("MIDI performance sidecar could not be read as UTF-8 JSON.") from exc
    return validate_midi_performance_sidecar(payload, sidecar_path=relative)
