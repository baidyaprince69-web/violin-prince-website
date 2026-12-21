"""Offline validation tests for the authenticated private Qwen3 bridge."""
import hashlib
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from io import BytesIO
from pathlib import Path

import numpy as np
import soundfile as sf

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from private_voice_client import (
    PrivateVoiceBridgeError,
    generate_private_voiceover,
    validate_private_narration,
    _download_private_transfer_file,
    _request_private_transfer_cleanup,
)

SCRIPT = (
    "Could your room change your violin mix? "
    "Modern audio interfaces feature RoomTune monitor correction. "
    "It measures your room's acoustics and adjusts monitor response. "
    "Onboard DSP also runs input EQ, compression and reverb with no latency."
)


def fixture_payload(duration=22.5):
    script = re.sub(r"\s+", " ", SCRIPT).strip()
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", script) if part.strip()]
    words = []
    for sentence_index, sentence in enumerate(sentences):
        for word in re.findall(r"[\w’'-]+", sentence):
            words.append((word, sentence_index))

    wav_buffer = BytesIO()
    sf.write(wav_buffer, np.zeros(round(24_000 * duration), dtype=np.float32), 24_000, format="WAV", subtype="PCM_16")
    wav_bytes = wav_buffer.getvalue()

    word_cues = []
    for index, (word, sentence_index) in enumerate(words):
        start = 0.4 + index * ((duration - 1.0) / max(1, len(words)))
        word_cues.append({
            "text": word,
            "start": round(start, 4),
            "end": round(start + 0.065, 4),
            "sentence_index": sentence_index,
        })

    subtitle_cues = []
    for sentence_index, sentence in enumerate(sentences):
        sentence_words = [cue for cue in word_cues if cue["sentence_index"] == sentence_index]
        subtitle_cues.append({
            "text": sentence,
            "start": sentence_words[0]["start"],
            "end": sentence_words[-1]["end"],
            "sentence_index": sentence_index,
        })

    metadata = {
        "schema_version": 1,
        "request_id": "123456789",
        "model": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "generation": {
            "max_new_tokens": 288,
            "repetition_penalty": 1.1,
            "do_sample": True,
            "temperature": 0.9,
            "seed": 43,
            "attempt": 1,
        },
        "script_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "audio": {
            "sha256": hashlib.sha256(wav_bytes).hexdigest(),
            "size_bytes": len(wav_bytes),
            "sample_rate": 24_000,
            "channels": 1,
            "duration_seconds": round(duration, 4),
        },
        "audio_postprocessing": "none",
        "duration_target_seconds": {"minimum": 20.0, "maximum": 24.0},
        "word_sync_status": "verified_exact_transcript",
        "word_timing_method": "faster-whisper-cross-attention-dtw",
        "aligner": {
            "name": "faster-whisper",
            "version": "1.2.1",
            "model": "small.en",
            "hotwords": [],
            "transcript_match": "exact",
        },
        "word_cues": word_cues,
        "subtitle_cues": subtitle_cues,
    }
    return wav_bytes, metadata



class FakeResponse:
    def __init__(self, content=b"", status_code=200):
        self.content = content
        self.status_code = status_code
        self.ok = 200 <= status_code < 400


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.last_request = None

    def get(self, url, **kwargs):
        self.last_request = (url, kwargs)
        return self.response


class FakeCleanupSession:
    def __init__(self, branch_statuses=(404,), fallback_status=404):
        self.branch_statuses = list(branch_statuses)
        self.fallback_status = fallback_status
        self.requests = []
        self.get_requests = []

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        return FakeResponse(status_code=204)

    def get(self, url, **kwargs):
        self.get_requests.append((url, kwargs))
        status = self.branch_statuses.pop(0) if self.branch_statuses else self.fallback_status
        return FakeResponse(status_code=status)


class PrivateTransferCleanupTests(unittest.TestCase):
    def test_dispatches_private_cleanup_workflow_and_verifies_exact_branch_absence(self):
        session = FakeCleanupSession(branch_statuses=(200, 404))
        with patch("private_voice_client.time.sleep"):
            result = _request_private_transfer_cleanup(
                session, "test-token", "123456789"
            )

        self.assertEqual(result, {
            "branch": "private-qwen3-transfer-123456789",
            "deleted": True,
        })
        self.assertEqual(len(session.requests), 1)
        method, url, options = session.requests[0]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/actions/workflows/private-qwen3-cleanup.yml/dispatches"))
        self.assertEqual(options["headers"]["Authorization"], "Bearer test-token")
        self.assertEqual(options["json"], {
            "ref": "main",
            "inputs": {"request_id": "123456789"},
        })
        self.assertEqual(len(session.get_requests), 2)
        verify_url, verify_options = session.get_requests[-1]
        self.assertTrue(verify_url.endswith("/branches/private-qwen3-transfer-123456789"))
        self.assertEqual(verify_options["headers"]["Authorization"], "Bearer test-token")

    def test_accepts_a_branch_already_absent_without_dispatching_cleanup(self):
        session = FakeCleanupSession(branch_statuses=(404,))
        result = _request_private_transfer_cleanup(
            session, "test-token", "123456789"
        )
        self.assertTrue(result["deleted"])
        self.assertEqual(session.requests, [])

    def test_fails_closed_when_private_cleanup_does_not_remove_branch(self):
        session = FakeCleanupSession(branch_statuses=(200, 200), fallback_status=200)
        with patch("private_voice_client.time.sleep"), patch(
            "private_voice_client.time.monotonic", side_effect=(0, 0, 2)
        ):
            with self.assertRaisesRegex(
                PrivateVoiceBridgeError, "did not remove this request"
            ):
                _request_private_transfer_cleanup(
                    session, "test-token", "123456789", timeout_seconds=1
                )

    def test_rejects_non_numeric_request_ids_before_any_api_call(self):
        session = FakeCleanupSession()
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "numeric request ID"):
            _request_private_transfer_cleanup(
                session, "test-token", "../other-branch"
            )
        self.assertEqual(session.requests, [])
        self.assertEqual(session.get_requests, [])


class PrivateTransferFileTests(unittest.TestCase):
    def test_downloads_only_approved_files_from_the_private_branch(self):
        payload = b"RIFF-private-audio"
        session = FakeSession(FakeResponse(payload))
        result = _download_private_transfer_file(
            session, "test-token", "123456789",
            "private-qwen3-transfer-123456789", "narration.wav",
        )
        self.assertEqual(result, payload)
        url, options = session.last_request
        self.assertTrue(url.endswith("/contents/bridge-transfer/123456789/narration.wav"))
        self.assertEqual(options["params"]["ref"], "private-qwen3-transfer-123456789")
        self.assertEqual(options["headers"]["Accept"], "application/vnd.github.raw+json")
        self.assertTrue(options["allow_redirects"])

    def test_rejects_unapproved_transfer_filenames(self):
        session = FakeSession(FakeResponse(b""))
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "not permitted"):
            _download_private_transfer_file(
                session, "test-token", "123456789",
                "private-qwen3-transfer-123456789", "voice-reference.wav",
            )
        self.assertIsNone(session.last_request)

    def test_reports_missing_private_contents_permission(self):
        session = FakeSession(FakeResponse(status_code=403))
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "Contents: read"):
            _download_private_transfer_file(
                session, "test-token", "123456789",
                "private-qwen3-transfer-123456789", "narration.json",
            )

    def test_rejects_empty_transfer_files(self):
        session = FakeSession(FakeResponse(b""))
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "empty or too large"):
            _download_private_transfer_file(
                session, "test-token", "123456789",
                "private-qwen3-transfer-123456789", "narration.json",
            )


class PrivateVoiceValidationTests(unittest.TestCase):
    def test_accepts_exact_transcript_and_complete_word_timings(self):
        wav_bytes, metadata = fixture_payload()
        info = validate_private_narration(
            SCRIPT, wav_bytes, metadata,
            expected_hotwords=[],
        )
        self.assertEqual(info["word_sync_status"], "verified_exact_transcript")
        self.assertEqual(info["script_sha256"], hashlib.sha256(SCRIPT.encode("utf-8")).hexdigest())
        self.assertEqual(info["word_timing_count"], 35)
        self.assertEqual(info["engine"], "Qwen3-TTS")
        self.assertEqual(len(info["subtitle_cues"]), 4)

    def test_rejects_scripts_outside_the_35_word_calibration(self):
        wav_bytes, metadata = fixture_payload()
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "exactly 35 words"):
            validate_private_narration(SCRIPT.replace("with no latency.", "with latency."), wav_bytes, metadata)
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "exactly 35 words"):
            validate_private_narration(SCRIPT.replace("with no latency.", "with no latency every single session today."), wav_bytes, metadata)

    def test_rejects_asr_hotword_metadata_that_differs_from_the_request(self):
        wav_bytes, metadata = fixture_payload()
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "hotword hints do not match"):
            validate_private_narration(
                SCRIPT, wav_bytes, metadata,
                expected_hotwords=["different"],
            )

    def test_rejects_unreviewed_or_mismatched_generation_seed(self):
        for seed, attempt in ((999, 1), (44, 1), (43, 4)):
            with self.subTest(seed=seed, attempt=attempt):
                wav_bytes, metadata = fixture_payload()
                metadata["generation"]["seed"] = seed
                metadata["generation"]["attempt"] = attempt
                with self.assertRaisesRegex(PrivateVoiceBridgeError, "generation safeguards"):
                    validate_private_narration(
                        SCRIPT, wav_bytes, metadata,
                        expected_hotwords=[],
                    )

    def test_rejects_unreviewed_qwen_generation_safeguards(self):
        wav_bytes, metadata = fixture_payload()
        metadata["generation"]["max_new_tokens"] = 512
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "generation safeguards"):
            validate_private_narration(
                SCRIPT, wav_bytes, metadata,
                expected_hotwords=[],
            )

    def test_accepts_the_full_20_to_24_second_range_including_21_84(self):
        for duration in (20.0, 21.84, 22.5, 24.0):
            with self.subTest(duration=duration):
                wav_bytes, metadata = fixture_payload(duration=duration)
                info = validate_private_narration(
                    SCRIPT, wav_bytes, metadata, expected_hotwords=[]
                )
                self.assertAlmostEqual(info["duration_seconds"], duration, places=2)

    def test_rejects_audio_outside_the_20_to_24_second_range(self):
        for duration in (19.9, 24.1):
            with self.subTest(duration=duration):
                wav_bytes, metadata = fixture_payload(duration=duration)
                with self.assertRaisesRegex(PrivateVoiceBridgeError, "20.0 and 24.0 seconds"):
                    validate_private_narration(SCRIPT, wav_bytes, metadata)

    def test_rejects_a_worker_duration_window_that_disagrees_with_the_bridge(self):
        wav_bytes, metadata = fixture_payload()
        metadata["duration_target_seconds"] = {"minimum": 22.0, "maximum": 23.0}
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "windows do not match"):
            validate_private_narration(SCRIPT, wav_bytes, metadata, expected_hotwords=[])

    def test_rejects_a_metadata_script_hash_mismatch(self):
        wav_bytes, metadata = fixture_payload()
        metadata["script_sha256"] = "0" * 64
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "does not match"):
            validate_private_narration(SCRIPT, wav_bytes, metadata)

    def test_rejects_changed_audio_bytes(self):
        wav_bytes, metadata = fixture_payload()
        corrupted = wav_bytes[:-2] + bytes([wav_bytes[-2] ^ 0xFF, wav_bytes[-1]])
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "checksum"):
            validate_private_narration(SCRIPT, corrupted, metadata)

    def test_rejects_word_sequence_that_does_not_match_the_script(self):
        wav_bytes, metadata = fixture_payload()
        metadata["word_cues"][0]["text"] = "Different"
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "do not match"):
            validate_private_narration(SCRIPT, wav_bytes, metadata)

    def test_rejects_non_monotonic_or_out_of_range_word_timing(self):
        wav_bytes, metadata = fixture_payload()
        metadata["word_cues"][4]["start"] = metadata["word_cues"][3]["start"] - 0.1
        metadata["word_cues"][4]["end"] = metadata["word_cues"][3]["start"] - 0.02
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "timing validation"):
            validate_private_narration(SCRIPT, wav_bytes, metadata)

    def test_rejects_unverified_transcript_alignment(self):
        wav_bytes, metadata = fixture_payload()
        metadata["aligner"]["transcript_match"] = "approximate"
        with self.assertRaisesRegex(PrivateVoiceBridgeError, "transcript verification"):
            validate_private_narration(SCRIPT, wav_bytes, metadata)

    def test_fails_closed_when_private_repository_token_is_missing(self):
        previous = os.environ.pop("PRIVATE_VOICE_REPO_TOKEN", None)
        try:
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaisesRegex(PrivateVoiceBridgeError, "PRIVATE_VOICE_REPO_TOKEN"):
                    generate_private_voiceover(SCRIPT, Path(folder) / "narration.wav", request_id="123")
        finally:
            if previous is not None:
                os.environ["PRIVATE_VOICE_REPO_TOKEN"] = previous



class PublicNarrationTargetContractTests(unittest.TestCase):
    def test_active_autopilot_instructions_match_the_private_worker_duration_window(self):
        run_source = (ENGINE / "run.py").read_text(encoding="utf-8")
        daily_plan_source = (ENGINE / "run_daily_plan.py").read_text(encoding="utf-8")
        bridge_doc = (ENGINE / "PRIVATE_VOICE_BRIDGE.md").read_text(encoding="utf-8")
        bridge_workflow = (
            ENGINE.parents[1] / ".github" / "workflows" / "private-qwen3-bridge-test.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("20–24-second", run_source)
        self.assertIn("20–24-second", daily_plan_source)
        self.assertIn("20–24-second", bridge_doc)
        self.assertIn("20–24-second", bridge_workflow)

        # The old narrow target is historical evidence only, not an active gate.
        for source in (run_source, daily_plan_source, bridge_doc, bridge_workflow):
            self.assertNotIn("22–23-second", source)
            self.assertNotIn("22.0–23.0-second", source)


if __name__ == "__main__":
    unittest.main()
