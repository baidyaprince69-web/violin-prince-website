"""Regression tests for precise final narration word-count correction."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as pipeline  # noqa: E402


VALID_SENTENCES = [
    "Can vibrato gently shift a violin's pitch?",
    "A rocking fingertip moves along the string's length slightly.",
    "That movement creates tiny pitch changes around each sustained note.",
    "The result adds warmth and expression to held tones.",
]
OVERCOUNTED_SENTENCES = [
    VALID_SENTENCES[0],
    "A rocking fingertip moves directly along the string's length slightly.",
    VALID_SENTENCES[2],
    VALID_SENTENCES[3],
]


class FinalNarrationCountRepairTests(unittest.TestCase):
    def _plan(self):
        return {
            "topic": "How violin vibrato changes pitch",
            "title": "How violin vibrato works",
            "narration_sentences": [],
        }

    def _evidence(self):
        return [{
            "title": "How violin vibrato works",
            "publisher_domain": "music.example",
            "evidence_text": (
                "A rocking fingertip changes the vibrating string length and pitch. "
                "This creates small pitch variations around a sustained note."
            ),
        }]

    def test_third_pass_receives_sentence_counts_and_repairs_exactly(self):
        self.assertEqual(
            [pipeline.narration_word_count(item) for item in VALID_SENTENCES],
            [7, 9, 10, 9],
        )
        self.assertEqual(
            [pipeline.narration_word_count(item) for item in OVERCOUNTED_SENTENCES],
            [7, 10, 10, 9],
        )
        bad_response = {"response": {"narration_sentences": OVERCOUNTED_SENTENCES}}
        good_response = {"response": {"narration_sentences": VALID_SENTENCES}}

        with tempfile.TemporaryDirectory() as folder:
            previous_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "ai",
                    side_effect=[bad_response, bad_response, good_response],
                ) as mocked_ai:
                    result = pipeline.compose_narration(
                        self._plan(),
                        self._evidence(),
                        evidence_sources=self._evidence(),
                    )

                self.assertEqual(mocked_ai.call_count, 3)
                self.assertEqual(result, " ".join(VALID_SENTENCES))
                self.assertEqual(pipeline.narration_validation_error(result), "")
                diagnostics = mocked_ai.call_args_list[2].args[1]["messages"][1]["content"]
                self.assertIn(
                    "Sentence 2: currently 10; target 9; remove 1 word(s).",
                    diagnostics,
                )
                self.assertIn(
                    "Sentence 1: currently 7; target 7; no change 0 word(s).",
                    diagnostics,
                )
                debug = (Path(folder) / "creative_plan_debug.json").read_text(encoding="utf-8")
                self.assertIn('"final_count_retry_attempted": true', debug)
                self.assertIn('"status": "repaired"', debug)
            finally:
                pipeline.WORK = previous_work

    def test_structured_word_arrays_repair_counts_after_free_text_passes_fail(self):
        structured = {
            "sentence_1_words": VALID_SENTENCES[0].split(),
            "sentence_2_words": VALID_SENTENCES[1].split(),
            "sentence_3_words": VALID_SENTENCES[2].split(),
            "sentence_4_words": VALID_SENTENCES[3].split(),
        }
        bad_response = {"response": {"narration_sentences": OVERCOUNTED_SENTENCES}}
        structured_response = {"response": structured}

        with tempfile.TemporaryDirectory() as folder:
            previous_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "ai",
                    side_effect=[
                        bad_response,
                        bad_response,
                        bad_response,
                        {"response": {
                            "sentence_1_words": VALID_SENTENCES[0].split(),
                            "sentence_2_words": VALID_SENTENCES[1].split(),
                            "sentence_3_words": VALID_SENTENCES[2].split(),
                            "sentence_4_words": VALID_SENTENCES[3].split()[:-1],
                        }},
                        structured_response,
                    ],
                ) as mocked_ai:
                    result = pipeline.compose_narration(
                        self._plan(),
                        self._evidence(),
                        evidence_sources=self._evidence(),
                    )

                self.assertEqual(mocked_ai.call_count, 5)
                self.assertEqual(result, " ".join(VALID_SENTENCES))
                self.assertEqual(pipeline.narration_validation_error(result), "")
                payload = mocked_ai.call_args_list[3].args[1]
                schema = payload["tools"][0]["function"]["parameters"]
                self.assertEqual(
                    [schema["properties"][f"sentence_{i}_words"]["minItems"] for i in range(1, 5)],
                    [7, 9, 10, 9],
                )
                self.assertEqual(
                    [schema["properties"][f"sentence_{i}_words"]["maxItems"] for i in range(1, 5)],
                    [7, 9, 10, 9],
                )
                self.assertEqual(
                    payload["tool_choice"]["function"]["name"],
                    "submit_narration_word_arrays",
                )
                debug = (Path(folder) / "creative_plan_debug.json").read_text(encoding="utf-8")
                self.assertIn('"structured_word_array_repair_passed": true', debug)
            finally:
                pipeline.WORK = previous_work

    def test_structured_word_arrays_reject_multiword_tokens_and_stay_fail_closed(self):
        invalid_arrays = {
            "sentence_1_words": VALID_SENTENCES[0].split(),
            "sentence_2_words": VALID_SENTENCES[1].split(),
            "sentence_3_words": VALID_SENTENCES[2].split(),
            "sentence_4_words": VALID_SENTENCES[3].split(),
        }
        invalid_arrays["sentence_2_words"][0] = "A rocking"
        bad_response = {"response": {"narration_sentences": OVERCOUNTED_SENTENCES}}
        with tempfile.TemporaryDirectory() as folder:
            previous_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "ai",
                    side_effect=[
                        bad_response,
                        bad_response,
                        bad_response,
                        {"response": invalid_arrays},
                        {"response": invalid_arrays},
                        {"response": invalid_arrays},
                    ],
                ) as mocked_ai:
                    with self.assertRaisesRegex(
                        pipeline.PipelineError,
                        "after three attempts",
                    ):
                        pipeline.compose_narration(
                            self._plan(),
                            self._evidence(),
                            evidence_sources=self._evidence(),
                        )
                self.assertEqual(mocked_ai.call_count, 6)
            finally:
                pipeline.WORK = previous_work

    def test_final_pass_still_fails_closed_when_word_count_is_invalid(self):
        bad_response = {"response": {"narration_sentences": OVERCOUNTED_SENTENCES}}
        with tempfile.TemporaryDirectory() as folder:
            previous_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "ai",
                    side_effect=[
                        bad_response,
                        bad_response,
                        bad_response,
                        {"response": {"sentence_1_words": ["Can"]}},
                        {"response": {"sentence_1_words": ["Can"]}},
                        {"response": {"sentence_1_words": ["Can"]}},
                    ],
                ) as mocked_ai:
                    with self.assertRaisesRegex(
                        pipeline.PipelineError,
                        "after three attempts",
                    ):
                        pipeline.compose_narration(
                            self._plan(),
                            self._evidence(),
                            evidence_sources=self._evidence(),
                        )
                self.assertEqual(mocked_ai.call_count, 6)
            finally:
                pipeline.WORK = previous_work


if __name__ == "__main__":
    unittest.main()
