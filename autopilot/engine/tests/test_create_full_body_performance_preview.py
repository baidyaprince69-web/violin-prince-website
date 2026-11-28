import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image

from create_full_body_performance_preview import build_preview_project


class FullBodyPreviewVisibilityTests(unittest.TestCase):
    def test_performer_is_scheduled_from_the_first_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            output = root / "output"
            bundle.mkdir()
            Image.new("RGBA", (8, 8), (40, 50, 60, 255)).save(bundle / "torso.png")
            character = {
                "id": "violin-prince-test",
                "canvas": {"width": 8, "height": 8},
                "performance": {"instrument_performance": True},
                "layers": [{
                    "id": "torso",
                    "role": "torso",
                    "src": "torso.png",
                    "x": 0,
                    "y": 0,
                    "width": 8,
                    "height": 8,
                }],
                "props": {},
            }
            (bundle / "character.json").write_text(
                json.dumps(character), encoding="utf-8"
            )

            result = build_preview_project(bundle, output)
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
            action = project["scenes"][0]["character_actions"]["violin-prince"]

            self.assertEqual(result["status"], "preview_project_ready")
            self.assertTrue(action["visible"])
            self.assertEqual(action["start_offset"], 0.0)
            self.assertEqual(project["scenes"][0]["start"], 0)

    def test_creator_wav_sets_full_duration_and_drives_note_level_fingering(self):
        sample_rate = 22050
        duration = 5.0
        samples = np.zeros(int(sample_rate * duration), dtype=np.float32)
        for start, end, frequency in (
            (0.12, 0.52, 440.0),
            (0.92, 1.32, 493.883),
            (1.82, 2.22, 587.330),
            (2.72, 3.12, 659.255),
            (3.62, 4.02, 698.456),
        ):
            left = int(start * sample_rate)
            right = int(end * sample_rate)
            time = np.arange(right - left, dtype=np.float32) / sample_rate
            envelope = np.minimum(
                1.0,
                np.minimum(time / 0.06, (end - start - time) / 0.06),
            )
            samples[left:right] = 0.22 * envelope * (
                np.sin(2 * np.pi * frequency * time)
                + 0.20 * np.sin(2 * np.pi * frequency * 2 * time)
            )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            output = root / "output"
            bundle.mkdir()
            Image.new("RGBA", (8, 8), (40, 50, 60, 255)).save(bundle / "torso.png")
            character = {
                "id": "violin-prince-test",
                "canvas": {"width": 8, "height": 8},
                "performance": {"instrument_performance": True},
                "layers": [{
                    "id": "torso",
                    "role": "torso",
                    "src": "torso.png",
                    "x": 0,
                    "y": 0,
                    "width": 8,
                    "height": 8,
                }],
                "props": {},
            }
            (bundle / "character.json").write_text(
                json.dumps(character), encoding="utf-8"
            )
            recording = root / "creator-violin.wav"
            sf.write(recording, samples, sample_rate, subtype="PCM_16")

            result = build_preview_project(
                bundle, output, audio_path=recording, bpm=120.0
            )
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
            sync = project["scenes"][0]["character_actions"]["violin-prince"]["music_sync"]

        self.assertEqual(result["duration_seconds"], duration)
        self.assertEqual(project["duration_seconds"], duration)
        self.assertEqual(project["scenes"][0]["duration"], duration)
        self.assertEqual(sync["event_map_source"], "creator_recording_pitch_analysis")
        self.assertEqual(sync["note_analysis_status"], "passed")
        self.assertGreaterEqual(sync["note_analysis_event_count"], 4)
        self.assertGreaterEqual(len(sync["note_events"]), 4)
        self.assertEqual(sync["onsets"], [event["time"] for event in sync["note_events"]])

    def test_explicit_duration_cannot_exceed_attached_audio(self):
        sample_rate = 22050
        samples = np.zeros(sample_rate * 4, dtype=np.float32)
        for start, frequency in ((0.1, 440.0), (1.0, 493.883), (2.0, 587.330), (3.0, 659.255)):
            left = int(start * sample_rate)
            right = min(len(samples), left + int(0.4 * sample_rate))
            time = np.arange(right - left, dtype=np.float32) / sample_rate
            samples[left:right] = 0.2 * np.sin(2 * np.pi * frequency * time)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            output = root / "output"
            bundle.mkdir()
            Image.new("RGBA", (8, 8), (40, 50, 60, 255)).save(bundle / "torso.png")
            character = {
                "id": "violin-prince-test",
                "canvas": {"width": 8, "height": 8},
                "performance": {"instrument_performance": True},
                "layers": [{
                    "id": "torso", "role": "torso", "src": "torso.png",
                    "x": 0, "y": 0, "width": 8, "height": 8,
                }],
                "props": {},
            }
            (bundle / "character.json").write_text(json.dumps(character), encoding="utf-8")
            recording = root / "short-violin.wav"
            sf.write(recording, samples, sample_rate, subtype="PCM_16")

            with self.assertRaisesRegex(ValueError, "shorter than the requested"):
                build_preview_project(
                    bundle, output, audio_path=recording, bpm=120.0,
                    duration_seconds=5.0,
                )


    def test_instrumental_performance_uses_neutral_face_and_only_an_occasional_blink(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            output = root / "output"
            bundle.mkdir()
            Image.new("RGBA", (8, 8), (40, 50, 60, 255)).save(bundle / "torso.png")
            Image.new("RGBA", (8, 8), (80, 70, 60, 255)).save(bundle / "closed-head.png")
            Image.new("RGBA", (8, 8), (80, 70, 60, 255)).save(bundle / "blink-head.png")
            character = {
                "id": "violin-prince-test",
                "canvas": {"width": 8, "height": 8},
                "performance": {"instrument_performance": True},
                "layers": [{
                    "id": "torso", "role": "torso", "src": "torso.png",
                    "x": 0, "y": 0, "width": 8, "height": 8,
                }],
                "props": {},
                "head_variants": {
                    "speaking_closed": {
                        "src": "closed-head.png",
                        "x": 0, "y": 0, "width": 8, "height": 8,
                    },
                    "blink_closed": {
                        "src": "blink-head.png",
                        "x": 0, "y": 0, "width": 8, "height": 8,
                    },
                },
            }
            (bundle / "character.json").write_text(
                json.dumps(character), encoding="utf-8"
            )

            build_preview_project(bundle, output)
            project = json.loads((output / "project.json").read_text())
            action = project["scenes"][0]["character_actions"]["violin-prince"]

        self.assertEqual(action["expression"], "neutral")
        self.assertEqual(action["head_expression"], "speaking_closed")
        self.assertEqual(
            action["head_expression_sequence"],
            ["speaking_closed", "speaking_closed", "blink_closed", "speaking_closed"],
        )
        self.assertEqual(action["head_expression_cycle_duration_seconds"], 8.0)
        self.assertFalse(
            {"happy", "smile", "sad", "shocked_open", "speaking_open"}
            & set(action["head_expression_sequence"])
        )


    def test_music_map_does_not_shrink_base_project_to_eight_seconds(self):
        import create_full_body_performance_preview as preview_module
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            output = root / "output"
            bundle.mkdir()
            Image.new("RGBA", (8, 8), (40, 50, 60, 255)).save(bundle / "torso.png")
            character = {
                "id": "violin-prince-test",
                "canvas": {"width": 8, "height": 8},
                "performance": {"instrument_performance": True},
                "layers": [{"id": "torso", "role": "torso", "src": "torso.png", "x": 0, "y": 0, "width": 8, "height": 8}],
                "props": {},
            }
            (bundle / "character.json").write_text(json.dumps(character), encoding="utf-8")
            recording = root / "creator-track.wav"
            recording.write_bytes(b"test-placeholder")
            music_map_path = root / "music-map.json"
            music_map = {"audio_source": "sampled_violin_cc0", "duration_seconds": 42.0, "bpm": 96.0, "beat_times": [0.0, 0.625], "downbeats": [0.0], "onsets": [0.1], "note_events": [{"time": 0.1, "note": 60, "velocity": 84, "duration_seconds": 0.3}]}
            music_map_path.write_text(json.dumps(music_map), encoding="utf-8")
            sync_result = {"status": "analysed", "source": "decoded_audio", "audio_attached": True, "bpm": 96.0, "confidence": 0.95, "duration_seconds": 42.0, "beat_times": [0.0, 0.625], "downbeats": [0.0], "onsets": [0.1], "note_events": music_map["note_events"]}
            with patch.object(preview_module, "_read_audio_duration_seconds", return_value=42.0), patch.object(preview_module, "_build_preview_music_sync", return_value=sync_result) as sync_builder:
                summary = build_preview_project(bundle, output, audio_path=recording, music_map_path=music_map_path)
            sync_builder.assert_called_once_with(42.0, bpm=None, audio_path=recording, music_map=music_map)
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["duration_seconds"], 42.0)
        self.assertEqual(project["duration_seconds"], 42.0)
        self.assertEqual(project["scenes"][0]["duration"], 42.0)

    def test_reused_creator_music_map_keeps_creator_recording_provenance(self):
        import create_full_body_performance_preview as preview_module

        note_events = [
            {"time": 0.2, "note": 64, "velocity": 80, "duration_seconds": 0.5},
            {"time": 1.1, "note": 67, "velocity": 76, "duration_seconds": 0.5},
            {"time": 2.0, "note": 69, "velocity": 84, "duration_seconds": 0.5},
            {"time": 3.0, "note": 71, "velocity": 82, "duration_seconds": 0.5},
        ]
        music_map = {
            "duration_seconds": 20.0,
            "bpm": 96.0,
            "confidence": 0.94,
            "beat_times": [0.0, 0.625, 1.25, 19.375],
            "downbeats": [0.0, 2.5, 5.0, 17.5],
            "onsets": [0.35, 1.25, 2.15, 3.15],
            "note_events": note_events,
            "audio_source": "creator_recorded_violin",
            "event_map_source": "creator_recording_pitch_analysis",
            "note_analysis_status": "passed",
            "note_analysis_source": "creator_recording_pitch_analysis",
        }
        analysis = {
            "status": "analysed",
            "source": "decoded_audio",
            "duration_seconds": 20.0,
            "bpm": 96.0,
            "confidence": 0.94,
            "beat_times": music_map["beat_times"],
            "downbeats": music_map["downbeats"],
            "onsets": music_map["onsets"],
            "decode_backend": "test",
        }
        with patch("audio_analysis.analyse_audio_file", return_value=analysis):
            sync = preview_module._build_preview_music_sync(
                20.0,
                audio_path="private-creator-recording.wav",
                music_map=music_map,
            )

        self.assertEqual(sync["source"], "creator_recorded_violin")
        self.assertEqual(sync["event_map_source"], "creator_recording_pitch_analysis")
        self.assertEqual(sync["note_analysis_status"], "passed")
        self.assertEqual(sync["note_events"], note_events)
        self.assertEqual(sync["onsets"], music_map["onsets"])
        self.assertNotEqual(sync["onsets"], [event["time"] for event in sync["note_events"]])


    def test_legacy_cc0_map_uses_its_explicit_sampled_source_fallback(self):
        import create_full_body_performance_preview as preview_module

        note_events = [
            {"time": 0.2, "note": 64, "velocity": 80, "duration_seconds": 0.5},
            {"time": 1.1, "note": 67, "velocity": 76, "duration_seconds": 0.5},
            {"time": 2.0, "note": 69, "velocity": 84, "duration_seconds": 0.5},
            {"time": 3.0, "note": 71, "velocity": 82, "duration_seconds": 0.5},
        ]
        music_map = {
            "audio_source": "sampled_violin_cc0",
            "duration_seconds": 20.0,
            "bpm": 96.0,
            "confidence": 0.94,
            "beat_times": [0.0, 0.625, 1.25, 19.375],
            "downbeats": [0.0, 2.5, 5.0, 17.5],
            "onsets": [event["time"] for event in note_events],
            "note_events": note_events,
        }
        analysis = {
            "status": "analysed",
            "source": "decoded_audio",
            "duration_seconds": 20.0,
            "bpm": 96.0,
            "confidence": 0.94,
            "beat_times": music_map["beat_times"],
            "downbeats": music_map["downbeats"],
            "onsets": music_map["onsets"],
            "decode_backend": "test",
        }
        with patch("audio_analysis.analyse_audio_file", return_value=analysis):
            sync = preview_module._build_preview_music_sync(
                20.0,
                audio_path="cc0-guide.wav",
                music_map=music_map,
            )

        self.assertEqual(sync["source"], "sampled_violin_cc0")
        self.assertEqual(sync["event_map_source"], "sampled_violin_arrangement_note_events")
        self.assertEqual(sync["note_events"], note_events)


if __name__ == "__main__":
    unittest.main()
