"""Regression tests for event-date and future-wording checks."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as pipeline


class StoryDateQualityTests(unittest.TestCase):
    AS_OF = date(2026, 11, 14)


    def test_timeline_year_conflicting_with_publisher_article_is_blocked(self):
        sources = [
            {
                "source_id": "SRC_A",
                "evidence_text": (
                    "The World Soundtrack Awards will take place in Ghent from "
                    "October 8–10, 2026, during Film Fest Gent."
                ),
            },
            {
                "source_id": "SRC_B",
                "evidence_text": (
                    "The 2026 World Soundtrack Awards programme runs from October 8 to 10, 2026."
                ),
            },
        ]
        with self.assertRaisesRegex(pipeline.PipelineError, "conflicts with publisher date evidence"):
            pipeline.validate_timeline_date_against_sources("2025-10-10", sources, "World Soundtrack Awards")

    def test_timeline_year_matching_publisher_article_is_allowed(self):
        sources = [
            {
                "source_id": "SRC_A",
                "evidence_text": "The World Soundtrack Awards take place October 8–10, 2026, in Ghent.",
            }
        ]
        self.assertIsNone(
            pipeline.validate_timeline_date_against_sources(
                "2026-10-10", sources, "World Soundtrack Awards"
            )
        )

    def test_plain_text_timeline_entry_is_normalized_and_source_bound(self):
        plan = {
            "topic": "MIT virtual violin model",
            "title": "The virtual violin model",
            "description": (
                "MIT virtual violin model simulates string vibrations and instrument body interaction with air"
            ),
            "timeline": [
                "MIT virtual violin model simulates string vibrations and instrument body interaction"
            ],
        }
        sources = [
            {
                "source_id": "SRC_A",
                "publisher_domain": "news.mit.edu",
                "title": "MIT engineers develop a physics based virtual violin model",
                "url": "https://news.mit.edu/2026/virtual-violin-model",
                "evidence_text": (
                    "The MIT virtual violin model simulates string vibrations and instrument body interaction "
                    "with the surrounding air. Researchers can change wood type and body thickness."
                ),
            }
        ]

        evidence = pipeline.validate_and_bind_timeline_sources(plan, sources)

        self.assertEqual(len(evidence), 1)
        self.assertIsInstance(plan["timeline"][0], dict)
        self.assertEqual(plan["timeline"][0]["event"], "MIT virtual violin model simulates string vibrations and instrument body interaction")
        self.assertEqual(plan["timeline"][0]["source_ids"], ["SRC_A"])
        self.assertEqual(evidence[0]["verified_source_ids"], ["SRC_A"])

    def test_past_event_described_as_upcoming_is_blocked(self):
        plan = {
            "narration_script": "She will perform at the final on October 15, 2026.",
            "timeline": [
                {
                    "event": "BBC Young Musician final",
                    "date": "2026-10-15",
                    "status": "upcoming",
                    "source_ids": ["S0001", "S0002"],
                }
            ],
        }
        result = pipeline.validate_story_dates(plan, as_of=self.AS_OF)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("has passed" in issue for issue in result["issues"]))
        self.assertTrue(any("future wording" in issue for issue in result["issues"]))

    def test_future_event_wording_without_a_verified_future_timeline_is_blocked(self):
        plan = {"narration_script": "She will perform at the national final."}
        result = pipeline.validate_story_dates(plan, as_of=self.AS_OF)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("verified future-dated timeline" in issue for issue in result["issues"]))

    def test_past_event_described_as_completed_passes(self):
        plan = {
            "narration_script": "She performed at the final on October 15, 2026.",
            "timeline": [
                {
                    "event": "BBC Young Musician final",
                    "date": "2026-10-15",
                    "status": "completed",
                    "source_ids": ["S0001", "S0002"],
                }
            ],
        }
        result = pipeline.validate_story_dates(plan, as_of=self.AS_OF)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["dates_found_in_story"][0]["date"], "2026-10-15")

    def test_correctly_dated_future_event_passes(self):
        plan = {
            "narration_script": "She will perform at the final on December 15, 2026.",
            "timeline": [
                {
                    "event": "National final",
                    "date": "2026-12-15",
                    "status": "upcoming",
                    "source_ids": ["S0001"],
                }
            ],
        }
        result = pipeline.validate_story_dates(plan, as_of=self.AS_OF)
        self.assertEqual(result["status"], "passed")

    def test_english_month_date_parser_supports_ordinal_suffixes(self):
        self.assertEqual(
            pipeline.parse_story_date("October 15th, 2026"),
            date(2026, 10, 15),
        )



class NarrationCompletenessTests(unittest.TestCase):
    def test_dangling_preposition_at_end_of_sentence_is_rejected(self):
        script = (
            "Why does this silent film need music? "
            "An astronaut leaves her trusted robot behind in silence. "
            "Karen O performs Soft Machine's theme, giving the film emotion. "
            "A lullaby about finding a place to belong in."
        )
        error = pipeline.narration_validation_error(script)
        self.assertIn("sentence 4 appears incomplete", error)
        self.assertIn("dangling word 'in'", error)

    def test_complete_35_word_narration_passes_the_same_validation(self):
        script = (
            "Why does this silent film need music? "
            "An astronaut leaves her trusted robot behind in silence. "
            "Karen O performs Soft Machine's theme, giving the film emotion. "
            "A lullaby about finding a place to belong here."
        )
        self.assertEqual(pipeline.narration_word_count(script), 35)
        self.assertEqual(pipeline.narration_validation_error(script), "")

    def test_exact_35_word_qwen3_contract_is_enforced(self):
        script = (
            "Why can violin sound change so much? "
            "The soundpost connects the violin's front and back plates. "
            "It transfers string vibrations between the two wooden body plates. "
            "That small support helps shape the instrument's acoustic response."
        )
        self.assertEqual(pipeline.narration_word_count(script), 35)
        self.assertEqual(pipeline.narration_validation_error(script), "")

    def test_narration_outside_exact_35_word_contract_is_rejected(self):
        too_short = (
            "Why does sound change? "
            "The soundpost connects two wooden plates. "
            "It transfers vibrations through the violin. "
            "That shapes its tone."
        )
        self.assertIn("exactly 35", pipeline.narration_validation_error(too_short))

    def test_composer_uses_one_plain_text_rewrite_when_first_rewrite_is_valid(self):
        initial = {
            "topic": "The violin soundpost",
            "title": "The Violin's Hidden Soundpost",
            "narration_sentences": [
                "What supports violin sound?",
                "The soundpost transfers vibrations.",
                "It connects the plates.",
                "This changes resonance.",
            ],
        }
        final_sentences = [
            "Why can violin sound change so much?",
            "The soundpost connects the violin's front and back plates.",
            "It transfers string vibrations between the two wooden body plates.",
            "That small support helps shape the instrument's acoustic response.",
        ]
        final_script = " ".join(final_sentences)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(pipeline, "WORK", Path(folder)), patch.object(
                pipeline,
                "ai",
                return_value={"response": json.dumps({
                    "narration_script": final_script,
                    "narration_sentences": final_sentences,
                })},
            ) as model:
                result = pipeline.compose_narration(initial, [], evidence_sources=[])

        self.assertEqual(result, final_script)
        self.assertEqual(initial["narration_script"], final_script)
        self.assertEqual(pipeline.narration_word_count(result), 35)
        self.assertEqual(model.call_count, 1)
        self.assertNotIn("tools", model.call_args.args[1])

    def test_composer_retries_once_when_first_rewrite_misses_exact_word_count(self):
        initial = {
            "topic": "Chromaspheres sample-based instrument",
            "title": "One Recording Becomes an Instrument",
            "narration_sentences": [
                "Can one recording become an instrument?",
                "Chromaspheres changes samples into sounds.",
                "Its engines shape recordings.",
                "Composers can use those sounds.",
            ],
        }
        good_sentences = [
            "Can one recording become a playable instrument?",
            "Chromaspheres lets composers turn recordings into new playable sounds.",
            "Its engines offer wavetable, granular, spectral, and sample sound shaping.",
            "This creates fresh starting points for new musical compositions.",
        ]
        bad_sentences = [
            good_sentences[0],
            good_sentences[1],
            good_sentences[2],
            "This creates starting points for new musical compositions around the world.",
        ]
        good_script = " ".join(good_sentences)
        bad_script = " ".join(bad_sentences)
        self.assertEqual(pipeline.narration_word_count(bad_script), 37)
        self.assertEqual(pipeline.narration_word_count(good_script), 35)
        responses = [
            {"response": json.dumps({
                "narration_script": bad_script,
                "narration_sentences": bad_sentences,
            })},
            {"response": json.dumps({
                "narration_script": good_script,
                "narration_sentences": good_sentences,
            })},
        ]
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(pipeline, "WORK", Path(folder)), patch.object(
                pipeline, "ai", side_effect=responses
            ) as model:
                result = pipeline.compose_narration(initial, [], evidence_sources=[])

        self.assertEqual(result, good_script)
        self.assertEqual(initial["narration_script"], good_script)
        self.assertEqual(model.call_count, 2)
        retry_prompt = model.call_args_list[1].args[1]["messages"][0]["content"]
        self.assertIn("exactly 35 spoken words", retry_prompt)
        self.assertIn("7, 9, 10 and 9 words", retry_prompt)
        self.assertIn(r"[\w’'-]+", retry_prompt)
        self.assertIn("en dashes and em dashes split tokens", retry_prompt)
        self.assertNotIn("ordinary whitespace-separated", retry_prompt)


class NarrationEvidenceQualityTests(unittest.TestCase):
    def test_evidence_gate_reports_all_unsupported_body_sentences(self):
        plan = {
            "narration_script": (
                "Can computers truly feel music? "
                "New AI models can identify emotions in instrumental music with precision. "
                "Researchers use convolutional neural networks for classification tasks. "
                "Technology is learning the deep soul of each note."
            )
        }
        with self.assertRaises(pipeline.PipelineError) as raised:
            pipeline.validate_narration_against_sources(plan, self.sources)
        message = str(raised.exception)
        self.assertIn("narration sentence 2", message)
        self.assertIn("narration sentence 3", message)
        self.assertIn("narration sentence 4", message)

    def setUp(self):
        self.sources = [
            {
                "source_id": "SRC_MIT_VIOLIN",
                "title": "MIT engineers' virtual violin produces realistic sounds",
                "publisher_name": "MIT News",
                "publisher_domain": "news.mit.edu",
                "evidence_text": (
                    "MIT engineers developed a physics-based computational violin model. "
                    "It produces realistic sounds when strings are plucked. The model simulates "
                    "how the instrument structure and surrounding air interact. Bowing is a more "
                    "complicated interaction to model. Luthiers can adjust wood type and body "
                    "thickness to compare predicted sound before carving a physical instrument."
                ),
            }
        ]

    def test_unsupported_transformative_narration_claim_is_blocked(self):
        plan = {
            "narration_script": (
                "Can computers model violin sounds? "
                "MIT engineers developed a computational violin model. "
                "It produces realistic sounds when strings are plucked. "
                "These digital strings are fundamentally transforming the entire future of music."
            )
        }
        with self.assertRaisesRegex(pipeline.PipelineError, "narration sentence 4"):
            pipeline.validate_narration_against_sources(plan, self.sources)

    def test_each_factual_sentence_records_a_direct_article_evidence_match(self):
        plan = {
            "narration_script": (
                "Can computers model violin sounds? "
                "MIT engineers developed a computational violin model. "
                "It produces realistic sounds when strings are plucked. "
                "Bowing is a more complicated interaction to model."
            )
        }
        evidence = pipeline.validate_narration_against_sources(plan, self.sources)
        self.assertEqual(len(evidence), 3)
        self.assertEqual([item["sentence_number"] for item in evidence], [2, 3, 4])
        self.assertTrue(all(item["source_id"] == "SRC_MIT_VIOLIN" for item in evidence))
        self.assertTrue(all(item["matched_terms"] for item in evidence))


if __name__ == "__main__":
    unittest.main()
