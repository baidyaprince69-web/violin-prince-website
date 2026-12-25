"""Contract tests for validated MIDI-led performance inputs."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from performance_input import (  # noqa: E402
    PerformanceInputError,
    load_midi_performance_sidecar,
    resolve_midi_sidecar_path,
    validate_midi_performance_sidecar,
)


class PerformanceInputTests(unittest.TestCase):
    def test_builtin_arrangement_is_a_valid_24_second_midi_performance(self):
        result = load_midi_performance_sidecar()
        self.assertEqual(result["performance_mode"], "midi_arrangement")
        self.assertEqual(result["source"], "midi:builtin-sampled-violin-arrangement.mid")
        self.assertEqual(result["bpm"], 80)
        self.assertEqual(result["duration_seconds"], 24)
        self.assertEqual(len(result["note_events"]), 24)
        self.assertEqual(result["midi_metadata"]["mapped_first_position_notes"], 18)
        self.assertEqual(result["midi_metadata"]["open_string_notes"], 6)
        self.assertEqual(result["audio_rendering"], "cc0_multisampled_violin")
        self.assertIn("not a creator-recorded", result["performance_claim"])

    def test_sidecar_path_cannot_escape_the_engine_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(PerformanceInputError, "inside autopilot/engine"):
                resolve_midi_sidecar_path(outside)

    def test_rejects_overlapping_notes_instead_of_silently_rewriting_the_score(self):
        valid = load_midi_performance_sidecar()
        payload = copy.deepcopy({
            "schema_version": 1,
            "source": valid["source"],
            "confidence": valid["confidence"],
            "bpm": valid["bpm"],
            "duration_seconds": valid["duration_seconds"],
            "beat_times": valid["beat_times"],
            "downbeats": valid["downbeats"],
            "note_events": valid["note_events"],
            "midi_metadata": valid["midi_metadata"],
        })
        payload["note_events"][1]["time"] = 0.5
        with self.assertRaisesRegex(PerformanceInputError, "monophonic"):
            validate_midi_performance_sidecar(payload)

    def test_rejects_unsupported_fingering_and_missing_note_events(self):
        valid = load_midi_performance_sidecar()
        payload = {
            "schema_version": 1,
            "source": valid["source"],
            "confidence": valid["confidence"],
            "bpm": valid["bpm"],
            "duration_seconds": valid["duration_seconds"],
            "beat_times": valid["beat_times"],
            "downbeats": valid["downbeats"],
            "note_events": valid["note_events"],
            "midi_metadata": dict(valid["midi_metadata"]),
        }
        payload["midi_metadata"]["unsupported_first_position_notes"] = 1
        with self.assertRaisesRegex(PerformanceInputError, "unsupported"):
            validate_midi_performance_sidecar(payload)
        payload["midi_metadata"]["unsupported_first_position_notes"] = 0
        payload["note_events"] = []
        with self.assertRaisesRegex(PerformanceInputError, "at least four"):
            validate_midi_performance_sidecar(payload)

    def test_rejects_beat_grid_that_disagrees_with_declared_tempo(self):
        valid = load_midi_performance_sidecar()
        payload = {
            "schema_version": 1,
            "source": valid["source"],
            "confidence": valid["confidence"],
            "bpm": valid["bpm"],
            "duration_seconds": valid["duration_seconds"],
            "beat_times": list(valid["beat_times"]),
            "downbeats": valid["downbeats"],
            "note_events": valid["note_events"],
            "midi_metadata": dict(valid["midi_metadata"]),
        }
        payload["beat_times"][1] = 0.5
        with self.assertRaisesRegex(PerformanceInputError, "spacing does not match"):
            validate_midi_performance_sidecar(payload)

    def test_rejects_non_numeric_fingering_metadata(self):
        valid = load_midi_performance_sidecar()
        payload = {
            "schema_version": 1,
            "source": valid["source"],
            "confidence": valid["confidence"],
            "bpm": valid["bpm"],
            "duration_seconds": valid["duration_seconds"],
            "beat_times": valid["beat_times"],
            "downbeats": valid["downbeats"],
            "note_events": valid["note_events"],
            "midi_metadata": dict(valid["midi_metadata"]),
        }
        payload["midi_metadata"]["mapped_first_position_notes"] = "many"
        with self.assertRaisesRegex(PerformanceInputError, "counts must be integers"):
            validate_midi_performance_sidecar(payload)


if __name__ == "__main__":
    unittest.main()
