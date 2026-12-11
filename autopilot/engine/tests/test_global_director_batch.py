"""Offline contract tests for unattended Global Director batch preparation."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as engine  # noqa: E402
import global_director_batch as generator  # noqa: E402
from freellmapi_director_provider import FreeLLMAPIError  # noqa: E402
from run_daily_plan import _is_evergreen_reference_plan  # noqa: E402
from master_creative_director import DIRECTOR_CONTRACT_VERSION, require_valid_director_plan  # noqa: E402
from slot_registry import SLOT_CATALOG, load_daily_batch  # noqa: E402


class GlobalDirectorBatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.now = datetime(2026, 12, 4, 4, 5, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.saved_work, self.saved_out, self.saved_images = engine.WORK, engine.OUT, engine.IMAGES
        self.env = patch.dict(os.environ, {
            "AUTOPILOT_TEXT_PROVIDER": "freellmapi",
            "MASTER_DIRECTOR_PROVIDER": "freellmapi",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        engine.WORK, engine.OUT, engine.IMAGES = self.saved_work, self.saved_out, self.saved_images
        self.temporary.cleanup()

    def _batch_path(self, date="2026-12-04"):
        return self.root / ".autopilot" / "daily-batches" / f"{date}.json"

    def test_curated_seeds_bind_directly_and_skip_ai_grouping(self):
        approved_bodies = {
            "euphonics.org": (
                "A typical soundpost is a cylinder of spruce, similar to the wood used to make the top plate of the body. "
                "The post is not fixed into position, but held in place by friction. "
                "This allows for small adjustments in position and tightness, and makers set great store by such adjustments."
            ),
            "sites.music.columbia.edu": (
                "We sample a continuous waveform to represent it digitally. The Nyquist sampling theorem says "
                "the sampling rate needs to be at least twice the highest frequency contained in the signal "
                "for an accurate representation of the original waveform."
            ),
            "human.libretexts.org": (
                "Such a line gives the contour or shape of the melodic line. As the melody progresses, "
                "the pitches may go up or down slowly or quickly. You can also describe the shape of a melody verbally."
            ),
        }
        source_by_url = {}
        for slot_id in ("music-secrets", "production-tech", "melody-stories"):
            seed = engine.curated_evergreen_story_seeds(slot_id)[0]
            allowed_domain = seed["deterministic_fallback"]["allowed_publisher_domains"][0]
            matching_reference = next(
                item for item in seed["reference_urls"]
                if engine._normalized_publisher_domain(item["url"]) == allowed_domain
            )
            source_by_url[matching_reference["url"]] = {
                "source_id": "FIXTURE_" + slot_id.upper(),
                "title": matching_reference["title"],
                "url": matching_reference["url"],
                "publisher_domain": allowed_domain,
                "article_page_verified": True,
                "article_page_kind": "article",
                "link_type": "publisher_article",
                "evidence_text": approved_bodies[allowed_domain],
            }

        def enrich_references(leads):
            return [
                dict(source_by_url[item["url"]])
                for item in leads
                if item["url"] in source_by_url
            ]

        def forbidden_model(*args, **kwargs):
            raise AssertionError("curated source plans must not invoke the AI planner")

        def fixture_director(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {
                    "duration_seconds": 24,
                    "shots": [{"id": f"{slot_id}-shot-{index}"} for index in range(8)],
                },
            }

        def validate_fixture_plan(plan):
            # The builder has already enforced exact quote substrings and the
            # source allowlist. This fixture represents the normal re-fetch
            # validator returning the same verified source from its test input.
            return plan, list(plan.get("sources") or [])

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(
                engine,
                "generate_evergreen_story_seed",
                side_effect=AssertionError("the reviewed curated seeds should be selected first"),
            ),
            patch.object(engine, "enrich_source_evidence", side_effect=enrich_references),
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(
                engine,
                "build_evergreen_reference_story_group",
                side_effect=AssertionError("curated educational slots must bypass generic AI topic grouping"),
            ),
            patch.object(engine, "make_plan", side_effect=forbidden_model),
            patch.object(generator, "_build_ready_plan", side_effect=forbidden_model),
            patch.object(generator, "validate_and_enrich_plan", side_effect=validate_fixture_plan),
            patch.object(generator, "_director_for_plan", side_effect=fixture_director),
            patch.object(
                generator,
                "_performance_recording_path",
                return_value=self.root / "missing-creator-take.wav",
            ),
        ):
            result = generator.build_global_director_batch(
                self.root,
                production_date="2026-12-04",
                now=self.now,
                dry_run=True,
            )

        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        educational = [
            item for item in plans
            if item["slot_id"] in ("music-secrets", "production-tech", "melody-stories")
        ]
        self.assertEqual(result["ready_slots"], 3)
        self.assertEqual(result["blocked_slots"], ["real-performance"])
        self.assertEqual(len(educational), 3)
        self.assertTrue(all(item["slot_status"] == "ready" for item in educational))
        self.assertTrue(all(
            item["content_origin"] == "curated_deterministic_evergreen_explainer"
            for item in educational
        ))
        self.assertTrue(all(
            item["source_group"]["selection_mode"] == "curated_exact_host_source"
            for item in educational
        ))
        self.assertEqual(
            {item["slot_id"] for item in educational},
            {"music-secrets", "production-tech", "melody-stories"},
        )
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["curated_deterministic_story_count"], 3)
        self.assertEqual(ledger["evergreen_ai_story_count"], 0)
        self.assertFalse(ledger["rendered"])
        self.assertFalse(ledger["published"])

    def test_curated_source_group_rejects_unapproved_or_unreadable_sources(self):
        seed = engine.curated_evergreen_story_seeds("music-secrets")[0]
        unapproved = {
            "source_id": "UNAPPROVED",
            "title": "Unapproved violin article",
            "url": "https://example.com/violin-soundpost",
            "publisher_domain": "example.com",
            "article_page_verified": True,
            "article_page_kind": "article",
            "link_type": "publisher_article",
            "evidence_text": (
                "A readable article body about violin soundpost construction, plate vibration "
                "and instrument acoustics with enough explanatory content to pass a length check."
            ),
        }
        with self.assertRaisesRegex(
            generator.GlobalDirectorBatchError,
            "exactly one direct, readable article",
        ):
            generator.build_curated_deterministic_source_group(
                "music-secrets", seed, [unapproved]
            )

    def test_deterministic_director_fallback_passes_procedural_contract_without_new_facts(self):
        plan = {
            "title": "A Melody's Hidden Contour",
            "topic": "How melodic contour shapes the rise and fall of a phrase",
            "hook": "Why do melodies have different shapes?",
            "core_claim": "Melodic contour describes the relative rise and fall of pitches in a melody.",
            "narration_script": (
                "Why do melodies have different shapes? "
                "Melodic contour describes the relative rise and fall of pitches. "
                "A melody can move upward, downward, or repeat a pitch. "
                "Those movements create a shape listeners can recognize."
            ),
            "target_duration_seconds": 24,
            "cover_payoff": "Use an original short violin phrase that visibly rises and then falls.",
            "scenes": [
                {"caption": "A melodic line begins", "visual_mode": "macro_illustration"},
                {"caption": "Pitch movement creates a contour", "visual_mode": "melody_map"},
                {"caption": "Hear the shape in a violin phrase", "visual_mode": "cover_performance"},
            ],
        }
        source_context = {
            "title": plan["title"],
            "topic": plan["topic"],
            "core_claim": plan["core_claim"],
            "hook": plan["hook"],
            "narration_script": plan["narration_script"],
            "target_duration_seconds": 24,
        }

        director = generator.build_deterministic_director_fallback(
            plan,
            source_context=source_context,
            fallback_reason="HTTP 429 anonymous provider pool temporarily paused",
        )
        require_valid_director_plan(director)

        self.assertEqual(director["render_mode"], "procedural_2d")
        self.assertEqual(director["story_understanding"]["central_truth"], plan["core_claim"])
        self.assertEqual(director["storyboard"]["duration_seconds"], 24)
        self.assertEqual(len(director["storyboard"]["shots"]), 6)
        self.assertEqual(
            director["_director_provider"]["provider"],
            "deterministic_procedural_fallback",
        )
        self.assertTrue(all(
            shot["narration_cue"] in engine.narration_sentences(plan["narration_script"])
            for shot in director["storyboard"]["shots"]
        ))
        self.assertEqual(
            sum(1 for shot in director["storyboard"]["shots"] if shot["character_action"]["visible"]),
            3,
        )
        self.assertEqual(
            director["storyboard"]["shots"][-1]["transition_to_next"],
            "none",
        )

    def test_deterministic_director_fallback_rejects_missing_story_beats(self):
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "four validated narration"):
            generator.build_deterministic_director_fallback(
                {"narration_script": "A sentence. Only two."},
                source_context={},
                fallback_reason="HTTP 429",
            )

    def test_director_fallback_only_handles_transient_provider_availability_failures(self):
        self.assertTrue(generator._is_transient_director_provider_failure(
            FreeLLMAPIError("All FreeLLMAPI Director model candidates failed safely: HTTP 429 provider free limits.")
        ))
        self.assertFalse(generator._is_transient_director_provider_failure(
            FreeLLMAPIError("Director response failed the shared v3 schema.")
        ))

    def test_curated_melody_fallback_uses_verified_libretexts_quotes_within_word_budget(self):
        seed = engine.curated_evergreen_story_seeds("melody-stories")[0]
        source = {
            "source_id": "LIBRETEXTS_MELODY",
            "title": "4.3: Melody — Understanding Basic Music Theory",
            "url": "https://human.libretexts.org/Bookshelves/Music/Music_Theory/Understanding_Basic_Music_Theory_(Schmidt-Jones)/04%3A_Defintions/4.03%3A_Melody",
            "publisher_domain": "human.libretexts.org",
            "article_page_verified": True,
            "article_page_kind": "article",
            "evidence_text": (
                "Such a line gives the contour or shape of the melodic line. "
                "As the melody progresses, the pitches may go up or down slowly or quickly. "
                "You can also describe the shape of a melody verbally."
            ),
        }
        source_group = {
            "group_id": "EVERGREEN_LIBRETEXTS_MELODY",
            "topic_hint": seed["topic"],
            "publisher_families": ["libretexts.org"],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        with patch.object(generator, "validate_and_enrich_plan", side_effect=lambda plan: (plan, [source])):
            plan = generator.build_curated_deterministic_evergreen_plan(
                "melody-stories", "2026-12-04", seed, source_group
            )
        self.assertTrue(_is_evergreen_reference_plan(plan))
        self.assertEqual(plan["content_origin"], "curated_deterministic_evergreen_explainer")
        self.assertEqual(plan["source_group"]["group_id"], source_group["group_id"])
        self.assertEqual(engine.narration_validation_error(plan["narration_script"]), "")
        self.assertEqual(engine.validate_creative_plan(plan), [])
        self.assertEqual(len(plan["narration_evidence"]), 3)
        self.assertTrue(all(
            item["quote"].casefold() in source["evidence_text"].casefold()
            for item in plan["narration_evidence"]
        ))
        quoted_words = sum(engine.narration_word_count(item["quote"]) for item in plan["narration_evidence"])
        self.assertLessEqual(quoted_words, 25)

    def test_curated_melody_fallback_refuses_unverified_or_non_libretexts_sources(self):
        seed = engine.curated_evergreen_story_seeds("melody-stories")[0]
        bad_group = {
            "group_id": "UNVERIFIED",
            "publisher_families": ["example.com"],
            "sources": [{
                "source_id": "BAD",
                "publisher_domain": "example.com",
                "evidence_text": "The contour or shape of the melodic line.",
                "article_page_verified": False,
            }],
        }
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "exactly one directly verified authoritative source"):
            generator.build_curated_deterministic_evergreen_plan(
                "melody-stories", "2026-12-04", seed, bad_group
            )

    def test_curated_deterministic_fallback_refuses_an_unapproved_publisher_domain(self):
        seed = engine.curated_evergreen_story_seeds("music-secrets")[0]
        seed["deterministic_fallback"] = dict(seed["deterministic_fallback"])
        seed["deterministic_fallback"]["allowed_publisher_domains"] = ["example.com"]
        source = {
            "source_id": "BAD",
            "url": "https://example.com/violin-soundpost",
            "publisher_domain": "example.com",
            "article_page_verified": True,
            "evidence_text": (
                "A readable article body about violin soundpost construction, plate vibration and instrument acoustics."
            ),
        }
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "exactly one directly verified authoritative source"):
            generator.build_curated_deterministic_evergreen_plan(
                "music-secrets", "2026-12-04", seed,
                {"group_id": "BAD", "sources": [source]},
            )

    def test_curated_deterministic_fallback_only_handles_editorial_skip_or_outage(self):
        seed = engine.curated_evergreen_story_seeds("melody-stories")[0]
        self.assertTrue(generator._can_use_curated_deterministic_seed_fallback(
            seed, engine.PipelineError("Editorial agent skipped: no suitable story.")
        ))
        self.assertFalse(generator._can_use_curated_deterministic_seed_fallback(
            seed, engine.PipelineError("Narration sentence quote did not match the source.")
        ))

    def test_soundpost_and_sampling_curated_fallbacks_validate_against_one_authoritative_article(self):
        cases = [
            {
                "slot": "music-secrets",
                "source_id": "EUPHONICS_SOUNDPOST",
                "domain": "euphonics.org",
                "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
                "evidence_text": (
                    "A typical soundpost is a cylinder of spruce, similar to the wood used to make the top plate of the body. "
                    "The post is not fixed into position, but held in place by friction. "
                    "This allows for small adjustments in position and tightness, and makers set great store by such adjustments when tweaking the sound and playing properties of the instrument."
                ),
            },
            {
                "slot": "production-tech",
                "source_id": "COLUMBIA_SAMPLING",
                "domain": "sites.music.columbia.edu",
                "url": "https://sites.music.columbia.edu/cmc/MusicAndComputers/chapter2/02_03.php",
                "evidence_text": (
                    "We sample a continuous waveform to represent it digitally. The Nyquist sampling "
                    "theorem says the sampling rate needs to be at least twice the highest frequency "
                    "contained in the signal for an accurate representation."
                ),
            },
        ]
        for case in cases:
            with self.subTest(slot=case["slot"]):
                seed = engine.curated_evergreen_story_seeds(case["slot"])[0]
                source = {
                    "source_id": case["source_id"],
                    "title": "Verified authoritative reference for " + case["slot"],
                    "url": case["url"],
                    "publisher_domain": case["domain"],
                    "article_page_verified": True,
                    "article_page_kind": "article",
                    "evidence_text": case["evidence_text"],
                }
                group = {
                    "group_id": "EVERGREEN_" + case["slot"].upper(),
                    "topic_hint": seed["topic"],
                    "publisher_families": [engine.publisher_family_domain(case["domain"])],
                    "independent_publisher_count": 1,
                    "sources": [source],
                }
                with patch.object(generator, "validate_and_enrich_plan", side_effect=lambda plan, src=source: (plan, [src])):
                    plan = generator.build_curated_deterministic_evergreen_plan(
                        case["slot"], "2026-12-04", seed, group
                    )
                self.assertEqual(plan["content_origin"], "curated_deterministic_evergreen_explainer")
                self.assertTrue(_is_evergreen_reference_plan(plan))
                self.assertEqual(plan["source_group"]["group_id"], group["group_id"])
                self.assertEqual(engine.narration_validation_error(plan["narration_script"]), "")
                self.assertEqual(engine.validate_creative_plan(plan), [])
                self.assertEqual([item["sentence_number"] for item in plan["narration_evidence"]], [2, 3, 4])
                self.assertTrue(all(
                    item["quote"].casefold() in source["evidence_text"].casefold()
                    for item in plan["narration_evidence"]
                ))
                quoted_words = sum(
                    engine.narration_word_count(item["quote"]) for item in plan["narration_evidence"]
                )
                self.assertLessEqual(quoted_words, 25)
                if case["slot"] == "music-secrets":
                    self.assertEqual(quoted_words, 23)

    def test_verified_curated_seed_is_used_before_ai_narration_rewrite(self):
        seed = engine.curated_evergreen_story_seeds("music-secrets")[0]
        source = {
            "source_id": "EUPHONICS_SOUNDPOST",
            "title": "7.6 Tonal adjustment in the violin: the soundpost",
            "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
            "publisher_domain": "euphonics.org",
            "article_page_verified": True,
            "article_page_kind": "article",
            "link_type": "publisher_article",
            "evidence_text": (
                "A typical soundpost is a cylinder of spruce, similar to the wood used to make the top plate of the body. "
                "The post is not fixed into position, but held in place by friction. "
                "This allows for small adjustments in position and tightness, and makers set great store by such adjustments when tweaking the sound and playing properties of the instrument."
            ),
        }
        group = {
            "group_id": "VERIFIED_EUPHONICS_SOUNDPOST",
            "topic_hint": seed["topic"],
            "publisher_families": ["euphonics.org"],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        with (
            patch.object(engine, "build_evergreen_reference_story_group", return_value=group) as group_builder,
            patch.object(generator, "validate_and_enrich_plan", side_effect=lambda plan: (plan, [source])),
        ):
            result = generator._build_curated_seed_plan_from_verified_sources(
                "music-secrets",
                "2026-12-04",
                seed,
                [source],
                now=self.now,
            )

        self.assertIsNotNone(result)
        plan, selected_group = result
        self.assertEqual(selected_group["group_id"], group["group_id"])
        self.assertEqual(plan["content_origin"], "curated_deterministic_evergreen_explainer")
        self.assertEqual(plan["narration_sentences"][0], "Why does the violin hide a wooden soundpost?")
        self.assertEqual(plan["narration_sentences"][3], "That allows small adjustments to position and tightness.")
        self.assertEqual(engine.narration_word_count(plan["narration_sentences"][0]), 8)
        self.assertEqual(engine.narration_validation_error(plan["narration_script"]), "")
        self.assertEqual(engine.validate_creative_plan(plan), [])
        quoted_words = sum(
            engine.narration_word_count(item["quote"])
            for item in plan["narration_evidence"]
        )
        self.assertLessEqual(quoted_words, 25)
        self.assertEqual(quoted_words, 23)
        group_builder.assert_called_once()

        rejected = generator._build_curated_seed_plan_from_verified_sources(
            "music-secrets",
            "2026-12-04",
            seed,
            [{**source, "publisher_domain": "example.com"}],
            now=self.now,
        )
        self.assertIsNone(rejected)

    def test_story_group_slot_filter_rejects_dj_product_story_for_melody_slot(self):
        djay_group = {
            "group_id": "DJAY_TRACKSENSE",
            "topic_hint": "Algoriddim's djay Pro 6 adds TrackSense song-structure analysis",
            "sources": [
                {"title": "Algoriddim launches djay Pro 6 with TrackSense music intelligence"}
            ],
        }

        self.assertTrue(generator.story_group_matches_slot("production-tech", djay_group))
        self.assertFalse(generator.story_group_matches_slot("melody-stories", djay_group))
        self.assertFalse(generator.story_group_matches_slot("music-secrets", djay_group))

    def test_story_group_slot_filter_accepts_a_melodic_contour_story(self):
        melody_group = {
            "group_id": "MELODIC_CONTOUR",
            "topic_hint": "How melodic contour shapes a musical phrase",
            "sources": [{"title": "Music theory: melodic contour and pitch movement"}],
        }

        self.assertTrue(generator.story_group_matches_slot("melody-stories", melody_group))
        self.assertFalse(generator.story_group_matches_slot("production-tech", melody_group))

    def test_generator_refuses_retired_copilot_or_unspecified_provider(self):
        os.environ["AUTOPILOT_TEXT_PROVIDER"] = "copilot"
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "AUTOPILOT_TEXT_PROVIDER"):
            generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertFalse(self._batch_path().exists())

    def test_all_blocked_existing_batch_can_be_recovered_with_fresh_research(self):
        path = self._batch_path()
        path.parent.mkdir(parents=True)
        original = {
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": [
                {
                    "production_date": "2026-12-04",
                    "slot_id": slot,
                    "slot_status": "blocked",
                    "blocked_reason": "Existing batch did not pass production readiness.",
                }
                for slot in SLOT_CATALOG
            ],
        }
        path.write_text(json.dumps(original), encoding="utf-8")

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]) as discover,
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("Evergreen test seed unavailable.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        discover.assert_called_once_with(
            [], max_seed_queries=5, max_phrases=5, as_of=self.now
        )
        self.assertEqual(result["status"], "completed_with_blocked_slots")
        self.assertEqual(result["ready_slots"], 0)
        self.assertEqual(len(result["blocked_slots"]), 4)
        plans = load_daily_batch(path, expected_date="2026-12-04")
        self.assertTrue(all(item["slot_status"] == "blocked" for item in plans))
        self.assertTrue(all(str(item.get("blocked_reason") or "").strip() for item in plans))
        record_path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["attempt_number"], 1)
        self.assertIn("no run ledger", record["recovery_reason"])


    def test_retry_keeps_unselected_research_leads_but_excludes_verified_story_groups(self):
        batch_path = self._batch_path()
        batch_path.parent.mkdir(parents=True)
        batch_path.write_text(json.dumps({
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": [
                {
                    "production_date": "2026-12-04",
                    "slot_id": slot,
                    "slot_status": "blocked",
                    "blocked_reason": "Previous research did not produce a verified group.",
                }
                for slot in SLOT_CATALOG
            ],
        }), encoding="utf-8")

        ledger_path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        ledger_path.parent.mkdir(parents=True)
        ledger_path.write_text(json.dumps({
            "status": "completed_with_blocked_slots",
            "attempt_number": 2,
            "research_items": [
                {"title": "Unselected candidate from previous research scan"},
                {"title": "Previously verified violin resonance story"},
            ],
            "story_groups": [
                {"group_id": "PREVIOUSLY_READY_GROUP", "topic_hint": "Previously verified violin resonance story"},
            ],
            "slots": [
                {"slot_id": "music-secrets", "status": "ready", "source_group_id": "PREVIOUSLY_READY_GROUP"},
            ],
        }), encoding="utf-8")

        candidates = [
            {
                "title": "Unselected candidate from previous research scan",
                "url": "https://publisher.example/unselected-candidate",
            },
            {
                "title": "Previously verified violin resonance story",
                "url": "https://publisher.example/previously-used-story",
            },
        ]

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=candidates),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]) as discover,
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("Evergreen test seed unavailable.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["status"], "completed_with_blocked_slots")
        passed_to_discovery = discover.call_args.args[0]
        passed_titles = {item["title"] for item in passed_to_discovery}
        self.assertIn("Unselected candidate from previous research scan", passed_titles)
        self.assertNotIn("Previously verified violin resonance story", passed_titles)

    def test_retry_does_not_consume_a_source_group_when_its_slot_was_blocked(self):
        batch_path = self._batch_path()
        batch_path.parent.mkdir(parents=True)
        batch_path.write_text(json.dumps({
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": [
                {
                    "production_date": "2026-12-04",
                    "slot_id": slot,
                    "slot_status": "blocked",
                    "blocked_reason": "The previous Director step did not finish.",
                }
                for slot in SLOT_CATALOG
            ],
        }), encoding="utf-8")

        ledger_path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        ledger_path.parent.mkdir(parents=True)
        ledger_path.write_text(json.dumps({
            "status": "completed_with_blocked_slots",
            "attempt_number": 11,
            "story_groups": [{
                "group_id": "SOURCE_VERIFIED_BUT_NOT_READY",
                "topic_hint": "How the violin soundpost couples the two plates",
                "sources": [],
            }],
            "slots": [{
                "slot_id": "music-secrets",
                "status": "blocked",
                "reason": "Director provider failed after research.",
            }],
        }), encoding="utf-8")

        candidates = [{
            "title": "How the violin soundpost couples the two plates",
            "url": "https://publisher.example/violin-soundpost",
        }]
        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=candidates),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]) as discover,
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("No seed needed.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["status"], "completed_with_blocked_slots")
        passed_to_discovery = discover.call_args.args[0]
        self.assertIn(
            "How the violin soundpost couples the two plates",
            {item["title"] for item in passed_to_discovery},
        )

    def test_interrupted_batch_is_resumable_and_preserves_completed_ready_slots(self):
        path = self._batch_path()
        path.parent.mkdir(parents=True)
        ready_slot = next(iter(SLOT_CATALOG))
        ready_plan = {
            "production_date": "2026-12-04",
            "slot_id": ready_slot,
            "slot_status": "ready",
            "title": "A previously completed violin explainer",
            "topic": "A distinct verified topic already completed",
            "narration_script": "A short validated narration for this completed slot.",
            "source_group": {"group_id": "PREVIOUSLY_READY_GROUP"},
            "sources": [],
        }
        original = {
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": [ready_plan] + [
                {
                    "production_date": "2026-12-04",
                    "slot_id": slot,
                    "slot_status": "blocked",
                    "blocked_reason": "The previous attempt had not reached this slot.",
                }
                for slot in SLOT_CATALOG if slot != ready_slot
            ],
        }
        path.write_text(json.dumps(original), encoding="utf-8")
        ledger_path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        ledger_path.parent.mkdir(parents=True)
        ledger_path.write_text(json.dumps({
            "status": "researching",
            "attempt_number": 1,
            "completed_slot_ids": [ready_slot],
            "slots": [{"slot_id": ready_slot, "status": "ready"}],
        }), encoding="utf-8")

        interrupted = generator.mark_interrupted_batch(
            self.root, production_date="2026-12-04", dry_run=True
        )
        self.assertEqual(interrupted["status"], "interrupted")
        self.assertEqual(interrupted["ready_slots"], 1)
        self.assertTrue(interrupted["resumable"])
        preserved = load_daily_batch(path, expected_date="2026-12-04")
        self.assertEqual(
            next(item for item in preserved if item["slot_id"] == ready_slot)["title"],
            ready_plan["title"],
        )

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("No free concept route available.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
            patch.object(generator, "_performance_recording_path", return_value=self.root / "missing-creator-take.wav"),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["ready_slots"], 1)
        recovered = load_daily_batch(path, expected_date="2026-12-04")
        self.assertEqual(
            next(item for item in recovered if item["slot_id"] == ready_slot)["title"],
            ready_plan["title"],
        )
        final_ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(final_ledger["attempt_number"], 2)
        self.assertIn("interrupted", final_ledger["recovery_reason"])

    def test_existing_run_claim_requires_reconciliation_not_repeat_research(self):
        path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"status": "researching"}), encoding="utf-8")
        with patch.object(engine, "research") as research:
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertEqual(result["status"], "reconciliation_required")
        research.assert_not_called()

    def test_generates_exact_four_distinct_slot_plans_with_master_director_contract(self):
        groups = [
            {"group_id": "G0", "topic_hint": "violin acoustics and instrument resonance", "sources": []},
            {"group_id": "G1", "topic_hint": "digital audio sampling and music technology", "sources": []},
            {"group_id": "G2", "topic_hint": "melodic contour, composition and musical phrases", "sources": []},
            {"group_id": "G3", "topic_hint": "creator violin performance", "sources": []},
        ]

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now):
            group = story_groups[0]
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "title": f"Story for {slot_id}",
                "topic": f"Independent verified topic {slot_id}",
                "narration_script": "A validated four sentence narration for this story.",
                "source_group": {"group_id": group["group_id"]},
                "sources": [],
            }

        def director_plan(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
                "production_binding": {
                    "production_date": production_date,
                    "slot_id": slot_id,
                    "title": plan["title"],
                    "topic": plan["topic"],
                    "narration_script": plan["narration_script"],
                },
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[{"title": "fresh research lead"}]),
            patch.object(engine, "discover_source_first_story_groups", return_value=groups),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan),
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
            patch.object(generator, "_performance_recording_path", return_value=self.root / "creator.wav"),
            patch.object(engine, "_validate_creator_violin_recording", return_value={"duration_seconds":24}),
            patch.object(generator, "_commit_paths", wraps=generator._commit_paths) as commit_spy,
        ):
            (self.root / "creator.wav").write_bytes(b"creator-recording-placeholder")
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["ready_slots"], 4)
        checkpoint_messages = [
            call.args[2] for call in commit_spy.call_args_list
            if len(call.args) > 2 and str(call.args[2]).startswith("Checkpoint Global Director batch ")
        ]
        self.assertEqual(len(checkpoint_messages), 4)
        payload = json.loads(self._batch_path().read_text(encoding="utf-8"))
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        self.assertEqual(len(plans), 4)
        self.assertEqual({item["slot_id"] for item in plans}, set(SLOT_CATALOG))
        self.assertEqual(len({item["source_group"]["group_id"] for item in plans}), 4)
        self.assertTrue(all(item["master_director_plan"]["render_mode"] == "procedural_2d" for item in plans))
        self.assertEqual(payload["generation_mode"], "unattended_global_director")
        record = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertFalse(record["copilot_dependency"])
        self.assertFalse(record["publishing_enabled"])

        before = self._batch_path().read_bytes()
        second = generator.build_global_director_batch(
            self.root, production_date="2026-12-04", now=self.now, dry_run=True
        )
        self.assertEqual(second["status"], "existing_batch_preserved")
        self.assertEqual(second["ready_slots"], 4)
        self.assertEqual(self._batch_path().read_bytes(), before)

    def test_insufficient_verified_story_groups_yields_four_honestly_blocked_slots(self):
        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("Evergreen test seed unavailable.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertEqual(result["ready_slots"], 0)
        self.assertEqual(len(result["blocked_slots"]), 4)
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        self.assertTrue(all(item["slot_status"] == "blocked" for item in plans))
        self.assertTrue(all(item.get("blocked_reason") for item in plans))


    def test_current_news_editorial_skip_retries_each_educational_slot_with_evergreen(self):
        missing_recording = self.root / "missing-creator-take.wav"
        current_groups = [
            {
                "group_id": "CURRENT_ONE",
                "topic_hint": "fresh verified violin acoustics digital audio sampling melodic composition science",
                "sources": [],
            },
            {
                "group_id": "CURRENT_TWO",
                "topic_hint": "fresh verified instrument resonance music production harmony and melody science",
                "sources": [],
            },
        ]

        def seed(slot_id, allowed_types, recent_topics=None):
            return {
                "story_type": allowed_types[0],
                "topic": f"original evergreen concept for {slot_id}",
                "title": f"An original explainer for {slot_id}",
                "description": f"authoritative educational reference query for {slot_id}",
                "evidence_mode": "evergreen_reference",
            }

        def make_group(topic, research_items, *, as_of=None):
            suffix = topic.split()[-1].upper()
            return {
                "group_id": "EVERGREEN_" + suffix,
                "topic_hint": topic,
                "evidence_mode": "evergreen_reference",
                "source_ids": ["REF_A_" + suffix, "REF_B_" + suffix],
                "publisher_families": ["mit.edu", "physicsworld.com"],
                "independent_publisher_count": 2,
                "sources": [],
            }

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now,
                       evidence_mode="news", allowed_story_types_override=None):
            if evidence_mode == "news":
                raise engine.PipelineError("Editorial agent explicitly skipped the available current-news groups.")
            group = story_groups[0]
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "story_type": (allowed_story_types_override or generator.SLOT_STORY_TYPES[slot_id])[0],
                "title": f"AI original {slot_id}",
                "topic": f"distinct evergreen topic {slot_id}",
                "narration_script": "A validated four sentence narration for this explainer.",
                "source_group": {"group_id": group["group_id"]},
                "sources": [],
                "evidence_mode": evidence_mode,
                "content_origin": "ai_original_evergreen_explainer",
            }

        def director_plan(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=current_groups),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=seed) as seed_generator,
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(engine, "build_evergreen_reference_story_group", side_effect=make_group),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan) as planner,
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
            patch.object(generator, "_performance_recording_path", return_value=missing_recording),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["ready_slots"], 3)
        self.assertEqual(len(result["blocked_slots"]), 1)
        self.assertEqual(seed_generator.call_count, 1)
        self.assertEqual(planner.call_count, 6)
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        ready = [item for item in plans if item["slot_status"] == "ready"]
        self.assertEqual(len(ready), 3)
        self.assertTrue(all(item["evidence_mode"] == "evergreen_reference" for item in ready))
        self.assertTrue(all(item["content_origin"] == "ai_original_evergreen_explainer" for item in ready))
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["evergreen_ai_story_count"], 3)
        self.assertFalse(ledger["rendered"])
        self.assertFalse(ledger["published"])

    def test_curated_reference_fallback_survives_free_model_seed_skip(self):
        missing_recording = self.root / "missing-creator-take.wav"
        reference_batches = []
        created_groups = []

        def enrich_references(leads):
            reference_batches.append(leads)
            return [
                {
                    "title": str(leads[0]["title"]),
                    "url": str(leads[0]["url"]),
                    "publisher_domain": "university-a.edu",
                    "source_id": f"REF_A_{len(reference_batches)}",
                    "article_page_verified": True,
                    "article_page_kind": "article_title_matched",
                    "link_type": "publisher_article",
                    "evidence_text": (
                        "This independently verified educational article explains the musical "
                        "mechanism, its physical properties, and the relevant evidence in detail."
                    ),
                },
                {
                    "title": str(leads[1]["title"]),
                    "url": str(leads[1]["url"]),
                    "publisher_domain": "university-b.edu",
                    "source_id": f"REF_B_{len(reference_batches)}",
                    "article_page_verified": True,
                    "article_page_kind": "article_title_matched",
                    "link_type": "publisher_article",
                    "evidence_text": (
                        "A second independent university reference describes the same mechanism "
                        "and provides a separate explanation grounded in its own educational material."
                    ),
                },
            ]

        def make_group(topic, research_items, *, as_of=None):
            group_id = f"CURATED_{len(created_groups) + 1}"
            group = {
                "group_id": group_id,
                "topic_hint": topic,
                "evidence_mode": "evergreen_reference",
                "source_ids": [item["source_id"] for item in research_items],
                "publisher_families": ["university-a.edu", "university-b.edu"],
                "independent_publisher_count": 2,
                "sources": research_items,
            }
            created_groups.append(group)
            return group

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now,
                       evidence_mode="news", allowed_story_types_override=None):
            group = story_groups[0]
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "story_type": (allowed_story_types_override or generator.SLOT_STORY_TYPES[slot_id])[0],
                "title": f"AI original {slot_id}",
                "topic": f"distinct curated topic for {slot_id}",
                "narration_script": "A validated four sentence narration for this original explainer.",
                "source_group": {"group_id": group["group_id"]},
                "sources": research_items,
                "evidence_mode": evidence_mode,
                "content_origin": "ai_original_evergreen_explainer",
            }

        def director_plan(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(engine, "generate_evergreen_story_seed",
                         side_effect=engine.PipelineError("All free concept models declined or failed.")),
            patch.object(engine, "enrich_source_evidence", side_effect=enrich_references),
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(engine, "build_evergreen_reference_story_group", side_effect=make_group),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan),
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
            patch.object(generator, "_performance_recording_path", return_value=missing_recording),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["ready_slots"], 3)
        self.assertEqual(result["blocked_slots"], ["real-performance"])
        self.assertEqual(len(reference_batches), 3)
        self.assertTrue(all(len(batch) >= 2 for batch in reference_batches))
        self.assertEqual(len(created_groups), 3)
        self.assertTrue(all(group["independent_publisher_count"] == 2 for group in created_groups))
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["evergreen_ai_story_count"], 3)
        self.assertFalse(ledger["rendered"])
        self.assertFalse(ledger["published"])

    def test_current_news_empty_uses_curated_evergreen_explainers_before_ai_seed_generation(self):
        recording = self.root / "missing-creator-take.wav"

        def seed(slot_id, allowed_types, recent_topics=None):
            return {
                "story_type": allowed_types[0],
                "topic": f"original evergreen concept for {slot_id}",
                "title": f"An original music explainer for {slot_id}",
                "description": f"authoritative reference query for {slot_id}",
                "evidence_mode": "evergreen_reference",
            }

        def make_group(topic, research_items, *, as_of=None):
            return {
                "group_id": "EVERGREEN_" + topic.split()[-1].upper(),
                "topic_hint": topic,
                "evidence_mode": "evergreen_reference",
                "source_ids": ["REF_A", "REF_B"],
                "publisher_families": ["mit.edu", "physicsworld.com"],
                "independent_publisher_count": 2,
                "sources": [],
            }

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now,
                       evidence_mode="news", allowed_story_types_override=None):
            group = story_groups[0]
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "title": f"AI original {slot_id}",
                "topic": f"distinct AI original topic {slot_id}",
                "narration_script": "A validated four sentence narration for this original explainer.",
                "source_group": {"group_id": group["group_id"]},
                "sources": [],
                "evidence_mode": evidence_mode,
                "content_origin": "ai_original_evergreen_explainer",
            }

        def director_plan(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=seed) as seed_generator,
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(engine, "build_evergreen_reference_story_group", side_effect=make_group),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan),
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
            patch.object(generator, "_performance_recording_path", return_value=recording),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["ready_slots"], 3)
        self.assertEqual(len(result["blocked_slots"]), 1)
        self.assertEqual(seed_generator.call_count, 0)
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        evergreen = [item for item in plans if item.get("slot_status") == "ready"]
        self.assertEqual(len(evergreen), 3)
        self.assertTrue(all(item["evidence_mode"] == "evergreen_reference" for item in evergreen))
        self.assertTrue(all(item["content_origin"] == "ai_original_evergreen_explainer" for item in evergreen))
        performance = next(item for item in plans if item["slot_id"] == "real-performance")
        self.assertEqual(performance["slot_status"], "blocked")
        self.assertIn("creator-recording-only", performance["blocked_reason"])
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["evergreen_ai_story_count"], 3)
        self.assertFalse(ledger["rendered"])
        self.assertFalse(ledger["published"])


    def test_real_performance_evergreen_story_requires_actual_creator_recording(self):
        recording = self.root / "creator-performance.wav"
        recording.write_bytes(b"creator PCM recording fixture")

        def seed(slot_id, allowed_types, recent_topics=None):
            return {
                "story_type": allowed_types[0],
                "topic": f"evergreen technique concept for {slot_id}",
                "title": f"An original technique explainer for {slot_id}",
                "description": f"verified technique research query for {slot_id}",
                "evidence_mode": "evergreen_reference",
            }

        def make_group(topic, research_items, *, as_of=None):
            suffix = topic.split()[-1].upper()
            return {
                "group_id": "EVERGREEN_" + suffix,
                "topic_hint": topic,
                "evidence_mode": "evergreen_reference",
                "source_ids": ["REF_A_" + suffix, "REF_B_" + suffix],
                "publisher_families": ["mit.edu", "physicsworld.com"],
                "independent_publisher_count": 2,
                "sources": [],
            }

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now,
                       evidence_mode="news", allowed_story_types_override=None):
            allowed = tuple(allowed_story_types_override or generator.SLOT_STORY_TYPES[slot_id])
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "story_type": allowed[0],
                "title": f"AI original {slot_id}",
                "topic": f"distinct AI original topic {slot_id}",
                "narration_script": "A validated four sentence narration for this original explainer.",
                "source_group": {"group_id": story_groups[0]["group_id"]},
                "sources": [],
                "evidence_mode": evidence_mode,
                "content_origin": "ai_original_evergreen_explainer",
            }

        def director_plan(plan, *, production_date, slot_id):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=seed) as seed_generator,
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(engine, "build_evergreen_reference_story_group", side_effect=make_group),
            patch.object(engine, "_validate_creator_violin_recording", return_value={"duration_seconds": 24}),
            patch.object(generator, "_performance_recording_path", return_value=recording),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan),
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["ready_slots"], 4)
        self.assertEqual(result["blocked_slots"], [])
        self.assertEqual(seed_generator.call_count, 1)
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        performance = next(item for item in plans if item["slot_id"] == "real-performance")
        self.assertEqual(performance["slot_status"], "ready")
        self.assertEqual(performance["story_type"], "violin_cover_breakdown")
        self.assertEqual(performance["evidence_mode"], "evergreen_reference")
        self.assertEqual(performance["content_origin"], "ai_original_evergreen_explainer")
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["evergreen_ai_story_count"], 4)
        self.assertFalse(ledger["rendered"])
        self.assertFalse(ledger["published"])


    def test_master_director_plan_is_bound_to_story_and_renderer_labels_batch_origin(self):
        from procedural_daily_renderer import _validated_batch_director_plan

        story = {
            "production_date": "2026-12-04",
            "slot_id": "music-secrets",
            "title": "A verified sound story",
            "topic": "How a violin bridge transfers string energy",
            "narration_script": "A four sentence, source-checked story for the audience.",
            "evidence_mode": "news",
            "content_origin": "source_verified_current_story",
            "sources": [
                {"source_id": "S001", "publisher_domain": "publisher-one.example"},
                {"source_id": "S002", "publisher_domain": "publisher-two.example"},
            ],
        }
        sources = list(story["sources"])
        director = {
            "schema_version": 2,
            "render_mode": "procedural_2d",
            "_director_provider": {
                "provider": "freellmapi",
                "contract_version": DIRECTOR_CONTRACT_VERSION,
                "model": "sample-free-model",
                "routed_via": "kilo",
            },
            "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
        }
        with patch.object(generator, "validate_and_enrich_plan", return_value=(story, sources)), \
             patch.object(generator, "generate_director_plan", return_value=director) as director_call:
            result = generator._director_for_plan(
                story, production_date="2026-12-04", slot_id="music-secrets"
            )

        director_context = director_call.call_args.args[0]
        self.assertEqual(director_context["evidence_mode"], "news")
        self.assertEqual(director_context["content_origin"], "source_verified_current_story")
        self.assertEqual(result["production_binding"], {
            "production_date": "2026-12-04",
            "slot_id": "music-secrets",
            "title": story["title"],
            "topic": story["topic"],
            "narration_script": story["narration_script"],
        })
        story_with_director = {
            **story,
            "director_origin": "unattended_global_director",
            "master_director_plan": result,
        }
        renderer_plan = _validated_batch_director_plan(story_with_director)
        self.assertEqual(
            renderer_plan["_director_provider"]["provider"],
            "unattended-global-director",
        )
        self.assertEqual(
            renderer_plan["_director_provider"]["model_selection"],
            "ephemeral-keyless-FreeLLMAPI-batch",
        )

        legacy = _validated_batch_director_plan({
            **story,
            "master_director_plan": result,
        })
        self.assertEqual(legacy["_director_provider"]["provider"], "chatgpt-global-director")

    def test_batch_rebase_sets_the_github_actions_committer_identity(self):
        from subprocess import CompletedProcess

        target = self._batch_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}", encoding="utf-8")
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return_code = 1 if command[1:3] == ["diff", "--cached"] else 0
            return CompletedProcess(command, return_code, stdout="", stderr="")

        with patch.object(generator.subprocess, "run", side_effect=fake_run):
            generator._commit_paths(
                self.root,
                [target],
                "test batch persistence",
                dry_run=False,
            )

        rebase = next(command for command in calls if command[-2:] == ["rebase", "origin/main"])
        self.assertEqual(rebase[0], "git")
        self.assertIn("user.name=github-actions[bot]", rebase)
        self.assertIn(
            "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            rebase,
        )
        commit = next(command for command in calls if "commit" in command)
        self.assertIn("user.name=github-actions[bot]", commit)
        self.assertIn(
            "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            commit,
        )

    def test_date_must_be_canonical(self):
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "YYYY-MM-DD"):
            generator.build_global_director_batch(
                self.root, production_date="04-12-2026", now=self.now, dry_run=True
            )


if __name__ == "__main__":
    unittest.main()
