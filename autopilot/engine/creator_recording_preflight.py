#!/usr/bin/env python3
"""Offline-only preflight for a creator-recorded violin PCM WAV.

This tool reads the supplied file in place, hashes it, and runs the same
monophonic note-event analysis used by the Real Performance production gate.
It does not copy, modify, upload, or transmit the audio.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path
from typing import Any

from violin_note_analysis import analyse_violin_note_events

MAX_RECORDING_BYTES = 25 * 1024 * 1024
MIN_SAMPLE_RATE = 22050
MIN_DURATION_SECONDS = 24.0
ALLOWED_CHANNELS = (1, 2)
ALLOWED_SAMPLE_WIDTHS = (2, 3, 4)


class RecordingPreflightError(ValueError):
    """Raised when a local recording does not meet the production input contract."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_pcm_wav(path: str | Path) -> dict[str, Any]:
    """Validate the same WAV properties required by the Real Performance runner."""
    source_path = Path(path).expanduser()
    if not source_path.exists() or not source_path.is_file():
        raise RecordingPreflightError(f"Recording file does not exist: {source_path}")
    if source_path.is_symlink():
        raise RecordingPreflightError("Use the original WAV file, not a symbolic link.")
    size_bytes = source_path.stat().st_size
    if size_bytes <= 44:
        raise RecordingPreflightError("The WAV file is empty or too small to contain audio.")
    if size_bytes > MAX_RECORDING_BYTES:
        raise RecordingPreflightError(
            "The recording exceeds the current 25 MB production input limit. "
            "Use a PCM export that stays within the limit; do not convert it to a compressed format."
        )

    try:
        with wave.open(str(source_path), "rb") as audio:
            channels = audio.getnchannels()
            sample_rate = audio.getframerate()
            sample_width = audio.getsampwidth()
            frame_count = audio.getnframes()
            compression = audio.getcomptype()
            duration = frame_count / max(1, sample_rate)
    except (wave.Error, EOFError, OSError) as exc:
        raise RecordingPreflightError(
            "The recording must be an uncompressed PCM WAV file. MP3, AAC, SF2 and SFZ are not recordings."
        ) from exc

    if compression != "NONE":
        raise RecordingPreflightError("The recording must use uncompressed PCM audio.")
    if channels not in ALLOWED_CHANNELS:
        raise RecordingPreflightError("The recording must be mono or stereo.")
    if sample_rate < MIN_SAMPLE_RATE:
        raise RecordingPreflightError("Sample rate must be at least 22,050 Hz.")
    if sample_width not in ALLOWED_SAMPLE_WIDTHS:
        raise RecordingPreflightError("Use 16-bit, 24-bit or 32-bit PCM.")
    if duration < MIN_DURATION_SECONDS:
        raise RecordingPreflightError(
            f"The recording is {duration:.2f} seconds; at least 24 seconds are required."
        )

    return {
        "filename": source_path.name,
        "size_bytes": size_bytes,
        "sha256": sha256_file(source_path),
        "channels": channels,
        "sample_rate": sample_rate,
        "bits_per_sample": sample_width * 8,
        "duration_seconds": round(duration, 3),
        "format": "WAV PCM",
    }


def run_local_preflight(path: str | Path) -> dict[str, Any]:
    """Run WAV validation and the production note-event threshold without network access."""
    details = inspect_pcm_wav(path)
    note_report = analyse_violin_note_events(path)
    event_count = int(note_report.get("note_event_count") or 0)
    note_passed = note_report.get("status") == "passed" and event_count >= 4
    return {
        "schema_version": 1,
        "status": "passed" if note_passed else "blocked_low_confidence",
        "mode": "local_only_no_upload",
        "recording": details,
        "note_analysis": {
            "status": note_report.get("status"),
            "note_event_count": event_count,
            "minimum_required_events": 4,
            "reason": note_report.get("reason"),
            "limitations": note_report.get("limitations", []),
        },
        "privacy": {
            "audio_copied": False,
            "audio_modified": False,
            "audio_uploaded": False,
            "network_requests_made": False,
        },
        "production_boundary": (
            "A local pass confirms WAV format and note-analysis signal quality only. "
            "It does not approve the presenter rig, approve a public production, or send the recording anywhere."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a creator violin WAV locally. This tool makes no network requests."
    )
    parser.add_argument("--input", required=True, help="Path to the original PCM WAV file.")
    parser.add_argument("--json-output", help="Optional path for a metadata-only JSON report.")
    args = parser.parse_args(argv)

    try:
        result = run_local_preflight(args.input)
    except (OSError, RecordingPreflightError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_output:
        target = Path(args.json_output).expanduser()
        if target.resolve() == Path(args.input).expanduser().resolve():
            print("Refusing to overwrite the source recording with a JSON report.", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
