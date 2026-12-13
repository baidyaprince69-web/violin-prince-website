from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np
import soundfile as sf

from creator_recording_preflight import (
    RecordingPreflightError,
    inspect_pcm_wav,
    run_local_preflight,
)


def _write_four_note_take(path: Path, *, seconds: float = 25.0, sample_rate: int = 22050) -> Path:
    samples = np.zeros(int(sample_rate * seconds), dtype=np.float32)
    for start, end, frequency in (
        (0.10, 5.50, 440.0),
        (6.00, 11.50, 493.883),
        (12.00, 17.50, 587.330),
        (18.00, 23.50, 659.255),
    ):
        left, right = int(start * sample_rate), int(end * sample_rate)
        time = np.arange(right - left, dtype=np.float32) / sample_rate
        envelope = np.minimum(1.0, np.minimum(time / 0.08, (end - start - time) / 0.08))
        samples[left:right] = 0.22 * envelope * (
            np.sin(2 * np.pi * frequency * time)
            + 0.20 * np.sin(2 * np.pi * frequency * 2 * time)
        )
    sf.write(path, samples, sample_rate, subtype="PCM_16")
    return path


class CreatorRecordingPreflightTests(unittest.TestCase):
    def test_valid_take_passes_format_and_note_event_gates_without_copying_audio(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = _write_four_note_take(Path(temporary) / "local-violin.wav")
            before = path.read_bytes()
            report = run_local_preflight(path)
            after = path.read_bytes()

        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["mode"], "local_only_no_upload")
        self.assertEqual(report["recording"]["format"], "WAV PCM")
        self.assertGreaterEqual(report["note_analysis"]["note_event_count"], 4)
        self.assertEqual(report["recording"]["sha256"], __import__("hashlib").sha256(before).hexdigest())
        self.assertEqual(before, after)
        self.assertFalse(report["privacy"]["audio_copied"])
        self.assertFalse(report["privacy"]["audio_uploaded"])
        self.assertFalse(report["privacy"]["network_requests_made"])

    def test_short_take_is_rejected_before_pitch_analysis(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "short.wav"
            sf.write(path, np.ones(22050, dtype=np.float32) * 0.1, 22050, subtype="PCM_16")
            with self.assertRaisesRegex(RecordingPreflightError, "at least 24 seconds"):
                inspect_pcm_wav(path)

    def test_compressed_audio_is_not_accepted_as_creator_pcm(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "not-a-wav.wav"
            path.write_bytes(b"ID3" + b"\x00" * 1000)
            with self.assertRaisesRegex(RecordingPreflightError, "uncompressed PCM WAV"):
                inspect_pcm_wav(path)

    def test_non_pcm_wave_compression_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "unsupported.wav"
            with wave.open(str(path), "wb") as target:
                target.setnchannels(1)
                target.setsampwidth(2)
                target.setframerate(22050)
                target.setcomptype("ULAW", "u-law")
                target.writeframes(b"\x00" * (22050 * 24 * 2))
            with self.assertRaisesRegex(RecordingPreflightError, "uncompressed PCM"):
                inspect_pcm_wav(path)

    def test_silent_take_is_blocked_without_inventing_note_events(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "silence.wav"
            sf.write(path, np.zeros(22050 * 24, dtype=np.float32), 22050, subtype="PCM_16")
            report = run_local_preflight(path)
        self.assertEqual(report["status"], "blocked_low_confidence")
        self.assertEqual(report["note_analysis"]["note_event_count"], 0)

    def test_stereo_24_bit_pcm_is_accepted_by_format_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "stereo-24bit.wav"
            samples = np.zeros((22050 * 24, 2), dtype=np.float32)
            sf.write(path, samples, 22050, subtype="PCM_24")
            details = inspect_pcm_wav(path)
        self.assertEqual(details["channels"], 2)
        self.assertEqual(details["bits_per_sample"], 24)

    def test_missing_recording_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(RecordingPreflightError, "does not exist"):
                inspect_pcm_wav(Path(temporary) / "missing.wav")


if __name__ == "__main__":
    unittest.main()
