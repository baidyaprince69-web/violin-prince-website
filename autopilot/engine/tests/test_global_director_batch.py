"""Offline contract tests for unattended Global Director batch preparation."""
from __future__ import annotations

import hashlib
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

    def test_berklee_online_is_authoritative_for_evergreen_references(self):
        self.assertTrue(engine._is_authoritative_evergreen_reference("online.berklee.edu"))

    def test_midi_quotes_do_not_cross_inline_link_boundaries(self):
        html = (
            "<html><body><h1>37. MIDI Data</h1><p>"
            "There are Note On and Note Off messages, messages about pressure applied to a key "
            "after it was played (called <a href='aftertouch'>Aftertouch</a>), messages about "
            "<a href='pitch-bend'>Pitch bend</a> and more than a hundred other messages called "
            "<a href='control-change'>Control change</a> messages that permit the subtle shaping of music."
            "</p><p>These bits are grouped into eight-bit words, each of which we call a byte.</p>"
            "</body></html>"
        )
        parser = engine.ParagraphExtractor()
        parser.feed(html)
        parser.close()
        evidence = " ".join(parser.paragraphs)
        self.assertIn("messages about Pitch bend and more than", evidence)
        self.assertIn("These bits are grouped into eight-bit words", evidence)

    def test_new_curated_reference_titles_match_the_visible_publisher_headings(self):
        fixtures = [
            (
                "https://www.phys.unsw.edu.au/jw/violinarticulation.html",
                "Articulation and vibrato on the violin",
            ),
            (
                "https://pages.uoregon.edu/emi/37.php",
                "37. MIDI Data",
            ),
            (
                "https://online.berklee.edu/takenote/contemporary-counterpoint-interview-beth-denisch/",
                "Counterpoint in Music with Beth Denisch",
            ),
        ]
        for url, title in fixtures:
            with self.subTest(url=url):
                html = (
                    "<html><head><title>Publisher course page</title></head>"
                    "<body><h1>" + title + "</h1>"
                    "<p>This is a sufficiently long visible article paragraph for verification.</p>"
                    "</body></html>"
                )
                metadata = engine.extract_article_page_metadata(html)
                self.assertTrue(
                    engine._article_page_verified({"title": title}, url, html, metadata)
                )

    def test_recent_batch_topics_retain_the_latest_use_of_a_repeated_story(self):
        old_topic = "How friction holds the violin soundpost between the plates and allows small adjustments"
        path = self._batch_path("2026-12-03")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "production_date": "2026-12-03",
            "plans": [{
                "production_date": "2026-12-03",
                "slot_id": "music-secrets",
                "slot_status": "ready",
                "title": "The Violin's Hidden Soundpost",
                "topic": old_topic,
                "core_claim": "The spruce soundpost is held by friction between the violin plates.",
            }],
        }), encoding="utf-8")

        recent = generator.load_prior_daily_batch_topics(self.root, "2026-12-04")

        self.assertIn(old_topic, recent)


    def test_prior_batch_duplicate_invalidates_only_the_repeated_ready_plan(self):
        duplicate_topic = "How friction holds the violin soundpost between the plates and allows small adjustments"
        plans = [
            {
                "slot_id": "music-secrets",
                "slot_status": "ready",
                "topic": duplicate_topic,
                "core_claim": "The spruce soundpost is held by friction between the violin plates.",
                "source_group": {"group_id": "OLD_MUSIC_GROUP"},
            },
            {
                "slot_id": "production-tech",
                "slot_status": "ready",
                "topic": "How a digital filter removes selected frequencies from an audio signal",
                "core_claim": "A digital filter changes the relative level of selected frequency bands.",
                "source_group": {"group_id": "FRESH_TECH_GROUP"},
            },
        ]

        slots, groups = generator.invalidate_prior_batch_duplicates(
            plans, [duplicate_topic]
        )

        self.assertEqual(slots, {"music-secrets"})
        self.assertEqual(groups, {"OLD_MUSIC_GROUP"})
        self.assertEqual(plans[0]["slot_status"], "blocked")
        self.assertIn("earlier production batch", plans[0]["blocked_reason"])
        self.assertEqual(plans[1]["slot_status"], "ready")

    def test_expanded_curated_seeds_keep_exact_quotes_and_35_word_voice_contract(self):
        cases = [
            {
                "slot_id": "music-secrets",
                "topic": "How bowing supplies continuous energy to violin strings and maintains their high harmonics",
                "body": (
                    "Bowing inputs energy continuously to the string and thereby maintains the power "
                    "in the high harmonics. A plucked string very quickly loses its high harmonics "
                    "and, after a few seconds, nearly all of the remaining energy is in its fundamental."
                ),
            },
            {
                "slot_id": "music-secrets",
                "topic": "How violin bow strokes change the beginning and ending of a note",
                "body": (
                    "Different bowing gestures or articulations give the violin a range of different sounds. "
                    "The differences are chiefly in the transient sounds at the beginning and end of the notes, "
                    "and in the envelope: the way the sound varies over time."
                ),
            },
            {
                "slot_id": "music-secrets",
                "topic": "How sul ponticello bowing near the bridge emphasizes high harmonics",
                "recent_topic": "How violin bow strokes change the beginning and ending of a note",
                "body": (
                    "Sul ponticello means 'on the bridge'. Bowing the string over the bridge, "
                    "it is virtually impossible to set up stable, regular Helmholtz motion, and "
                    "rather easy to excite, at least briefly, some harmonic Helmholtz motion. "
                    "This gives a peculiar and irregular sound, with lots of high harmonics."
                ),
            },
            {
                "slot_id": "production-tech",
                "topic": "How MIDI encodes musical performance instructions instead of recorded audio",
                "body": (
                    "MIDI data is a stream of digital data that carries information about a musical "
                    "performance. A simple note-on message can specify a note. There are 127 possible key velocities (0 velocity is a special case). "
                    "These bits are grouped into eight-bit words, each of which we call a byte."
                ),
            },
            {
                "slot_id": "production-tech",
                "topic": "How MIDI control-change messages shape expressive performance details",
                "body": (
                    "MIDI data is a stream of digital data that carries information about a musical performance. "
                    "There are Note On and Note Off messages, messages about pressure applied after a key is played "
                    "(called Aftertouch), messages about Pitch bend and more than a hundred other messages called "
                    "Control change messages that permit the subtle shaping of music. "
                    "These bits are grouped into eight-bit words, each of which we call a byte."
                ),
            },
            {
                "slot_id": "melody-stories",
                "topic": "How counterpoint combines independent melodic lines into a unified musical texture",
                "body": (
                    "Counterpoint is two or more independent melodic lines working together to create music. "
                    "This creates a polyphonic texture. "
                    "Listen for the two vocal lines working together to create an overall sound while each voice also maintains its melodic independence. "
                    "The primary texture of this composition is polyphonic."
                ),
            },
            {
                "slot_id": "melody-stories",
                "topic": "How monophonic, homophonic, and polyphonic textures differ",
                "body": (
                    "Counterpoint is two or more independent melodic lines working together to create music. "
                    "This creates a polyphonic texture. Music made mostly of chords creates a homophonic texture "
                    "and a piece for solo flute makes monophony."
                ),
            },
            {
                "slot_id": "melody-stories",
                "topic": "How musical cadences create a sense of arrival at phrase endings",
                "body": (
                    "A cadence is a harmonic arrival point, a harmonic moment of stasis. A cadence can "
                    "be compared to a comma or period in written language—the ear gets a moment to "
                    "process a short passage of music, then the music continues. We will differentiate between four basic cadences now."
                ),
            },
        ]

        for case in cases:
            with self.subTest(slot=case["slot_id"]):
                seeds = engine.curated_evergreen_story_seeds(case["slot_id"])
                seed = next(item for item in seeds if item["topic"] == case["topic"])
                fallback = seed["deterministic_fallback"]
                script = " ".join(fallback["narration_sentences"])
                evidence = fallback["narration_evidence"]

                self.assertFalse(engine.narration_validation_error(script))
                self.assertEqual(engine.narration_word_count(script), 35)
                self.assertEqual(len(fallback["narration_sentences"]), 4)
                self.assertEqual(len(evidence), 3)
                self.assertLessEqual(
                    engine.narration_word_count(" ".join(item["quote"] for item in evidence)),
                    25,
                )
                for item in evidence:
                    self.assertGreaterEqual(len(item["quote"]), 28)
                    self.assertIn(item["quote"], case["body"])

                old_topic = case.get("recent_topic") or engine.EVERGREEN_REFERENCE_SEED_CATALOG[case["slot_id"]][0]["topic"]
                remaining = engine.curated_evergreen_story_seeds(
                    case["slot_id"],
                    recent_topics=[old_topic],
                )
                self.assertIn(case["topic"], {item["topic"] for item in remaining})

    def test_real_performance_curated_seed_has_exact_midi_voice_and_source_contract(self):
        seeds = engine.curated_evergreen_story_seeds("real-performance")
        seed = next(item for item in seeds if item["title"] == "How Violin Fingers Change Pitch")
        fallback = seed["deterministic_fallback"]
        sentences = fallback["narration_sentences"]
        script = " ".join(sentences)
        self.assertEqual(
            [engine.narration_word_count(sentence) for sentence in sentences],
            [7, 9, 10, 9],
        )
        self.assertFalse(engine.narration_validation_error(script))
        self.assertEqual(engine.narration_word_count(script), 35)
        self.assertEqual(seed["story_type"], "violin_cover_breakdown")
        self.assertEqual(fallback["content_origin"], "curated_deterministic_evergreen_explainer")
        self.assertEqual(fallback["allowed_publisher_domains"], ["phys.unsw.edu.au"])
        self.assertEqual(len(fallback["scenes"]), 3)
        self.assertEqual(
            [item["sentence_number"] for item in fallback["narration_evidence"]],
            [2, 3, 4],
        )
        self.assertLessEqual(
            engine.narration_word_count(" ".join(item["quote"] for item in fallback["narration_evidence"])),
            25,
        )
        evidence_body = (
            "The player changes this by holding the string firmly against the fingerboard with the fingers of the left hand. "
            "Shortening the string (stopping it further up the fingerboard) gives higher pitch. "
            "On the open string, it will have no vibrato."
        )
        for item in fallback["narration_evidence"]:
            self.assertGreaterEqual(len(item["quote"]), 28)
            self.assertIn(item["quote"], evidence_body)

    def test_curated_reference_fallback_survives_seed_provider_failure_without_ai_grouping(self):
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
            "fundamentalsofmusictheory.umasscreate.net": (
                "Each pitch can move to another pitch in one of three ways: it can repeat the previous pitch; "
                "it can move by step to the next pitch; or it could skip to the next pitch. "
                "When notes move by diatonic steps, we call this CONJUNCT MOTION or STEPWISE MOTION. "
                "We can further describe the direction of this motion as ascending or descending. "
                "When notes move by an interval larger than a second, we call this DISJUNCT MOTION."
            ),
            "online.berklee.edu": (
                "Counterpoint is two or more independent melodic lines working together to create music. "
                "This creates a polyphonic texture. "
                "Listen for the two vocal lines working together to create an overall sound while each voice also maintains its melodic independence. "
                "The primary texture of this composition is polyphonic."
            ),
            "phys.unsw.edu.au": (
                "The player changes this by holding the string firmly against the fingerboard with the fingers of the left hand. "
                "Shortening the string (stopping it further up the fingerboard) gives higher pitch. "
                "On the open string, it will have no vibrato. "
                "Bowing the string not only allows a range of expressive techniques, but also supplies energy continuously."
            ),
        }
        source_by_url = {}
        for slot_id in ("music-secrets", "production-tech", "melody-stories", "real-performance"):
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
            if item["slot_id"] in ("music-secrets", "production-tech", "melody-stories", "real-performance")
        ]
        self.assertEqual(result["ready_slots"], 4)
        self.assertEqual(result["blocked_slots"], [])
        self.assertEqual(len(educational), 4)
        self.assertTrue(all(item["slot_status"] == "ready" for item in educational))
        self.assertTrue(all(
            item["content_origin"] == "curated_deterministic_evergreen_explainer"
            for item in educational
        ))
        self.assertTrue(all(
            str(item["source_group"]["group_id"]).startswith("CURATED_")
            for item in educational
        ))
        self.assertEqual(
            {item["slot_id"] for item in educational},
            {"music-secrets", "production-tech", "melody-stories", "real-performance"},
        )
        performance = next(item for item in educational if item["slot_id"] == "real-performance")
        self.assertEqual(performance["performance_mode"], "midi_arrangement")
        self.assertEqual(performance["performance_input"]["note_count"], 24)
        self.assertEqual(performance["performance_input"]["source"], "midi:builtin-sampled-violin-arrangement.mid")
        ledger = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["curated_deterministic_story_count"], 4)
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

    def test_educational_fallback_preserves_exact_scene_prompts_and_visual_asset_contracts(self):
        script = (
            "Can violin vibrato change more than pitch? "
            "A left-hand rocking finger changes string length and pitch. "
            "That same movement changes amplitude and the sound spectrum. "
            "So vibrato can shape timbre alongside the note's pitch."
        )
        cases = {
            "music-secrets": (
                ["vibrato-fingerboard", "vibrato-spectrum", "violin-performance"],
                ["vibrato_fingerboard", "vibrato_spectrum", "cover_performance"],
            ),
            "production-tech": (
                ["quantization-steps", "quantization-steps", "violin-performance"],
                ["quantization_steps", "quantization_steps", "cover_performance"],
            ),
            "melody-stories": (
                ["melody-triad", "melody-neighbor", "violin-performance"],
                ["melody_triad", "melody_neighbor", "cover_performance"],
            ),
        }
        for slot_id, (expected_concepts, expected_modes) in cases.items():
            with self.subTest(slot_id=slot_id):
                plan = {
                    "slot_id": slot_id,
                    "title": "A story-specific educational video",
                    "topic": f"Approved topic for {slot_id}",
                    "hook": "What is the key musical idea?",
                    "core_claim": "The prepared story contains one verified educational claim.",
                    "narration_script": script,
                    "target_duration_seconds": 24,
                    "scenes": [
                        {
                            "caption": f"Approved scene {index + 1}",
                            "visual_mode": "macro_illustration",
                            "image_prompt": f"Approved visual prompt for {slot_id} scene {index + 1}.",
                        }
                        for index in range(3)
                    ],
                }
                context = {
                    "title": plan["title"],
                    "topic": plan["topic"],
                    "core_claim": plan["core_claim"],
                    "hook": plan["hook"],
                    "narration_script": script,
                    "target_duration_seconds": 24,
                }
                director = generator.build_deterministic_director_fallback(
                    plan,
                    source_context=context,
                    fallback_reason="HTTP 429 anonymous provider pool temporarily paused",
                )
                shots = director["storyboard"]["shots"]
                self.assertEqual(len(shots), 6)
                for shot_index, shot in enumerate(shots):
                    source_index = shot_index // 2
                    self.assertTrue(shot["strict_visual_requirements"])
                    self.assertEqual(
                        shot["required_visual_concepts"],
                        [expected_concepts[source_index]],
                    )
                    self.assertEqual(
                        shot["required_vector_mode"],
                        expected_modes[source_index],
                    )
                    self.assertIn(
                        f"Approved visual prompt for {slot_id} scene {source_index + 1}.",
                        shot["visual_description"],
                    )
                    self.assertNotIn("city_night", shot["procedural_scene"]["environment"])

    def test_music_seed_director_fallback_uses_scene_specific_bridge_visual_contracts(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("music-secrets")
            if item["topic"] == "How sul ponticello bowing near the bridge emphasizes high harmonics"
        )
        specification = seed["deterministic_fallback"]
        plan = {
            "slot_id": "music-secrets",
            "title": seed["title"],
            "topic": seed["topic"],
            "hook": specification["hook"],
            "core_claim": specification["core_claim"],
            "narration_script": " ".join(specification["narration_sentences"]),
            "target_duration_seconds": 24,
            "scenes": [dict(scene) for scene in specification["scenes"]],
        }
        context = {
            "title": plan["title"],
            "topic": plan["topic"],
            "core_claim": plan["core_claim"],
            "hook": plan["hook"],
            "narration_script": plan["narration_script"],
            "target_duration_seconds": 24,
        }
        director = generator.build_deterministic_director_fallback(
            plan,
            source_context=context,
            fallback_reason="HTTP 429 anonymous provider pool temporarily paused",
        )
        shots = director["storyboard"]["shots"]
        contracts = specification["scenes"]
        self.assertEqual(len(shots), 6)
        for index, scene in enumerate(contracts):
            contract = scene["director_visual_contract"]
            pair = shots[index * 2:(index + 1) * 2]
            for shot in pair:
                self.assertTrue(shot["strict_visual_requirements"])
                self.assertEqual(shot["required_visual_concepts"], contract["required_visual_concepts"])
                self.assertEqual(shot["required_vector_mode"], contract["required_vector_mode"])
                self.assertEqual(shot["visual_subject"], contract["visual_subject"])
                self.assertIn(scene["image_prompt"], shot["visual_description"])
                self.assertEqual(shot["procedural_scene"]["environment"], contract["environment"])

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

    def test_curated_melody_fallback_uses_early_verified_umasscreate_quotes_within_word_budget(self):
        seed = engine.curated_evergreen_story_seeds("melody-stories")[0]
        source = {
            "source_id": "UMASSCREATE_MELODY",
            "title": "Melodic Motion",
            "url": "https://fundamentalsofmusictheory.umasscreate.net/unit-14/",
            "publisher_domain": "fundamentalsofmusictheory.umasscreate.net",
            "article_page_verified": True,
            "article_page_kind": "article",
            "evidence_text": (
                "Each pitch can move to another pitch in one of three ways: it can repeat the previous pitch; "
                "it can move by step to the next pitch; or it could skip to the next pitch. "
                "When notes move by diatonic steps, we call this CONJUNCT MOTION or STEPWISE MOTION. "
                "We can further describe the direction of this motion as ascending or descending. "
                "When notes move by an interval larger than a second, we call this DISJUNCT MOTION."
            ),
        }
        source_group = {
            "group_id": "EVERGREEN_UMASSCREATE_MELODY",
            "topic_hint": seed["topic"],
            "publisher_families": ["umasscreate.net"],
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

    def test_berklee_texture_fallback_uses_exact_monophony_homophony_polyphony_quotes(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("melody-stories")
            if item["title"] == "Three Ways Music Can Be Layered"
        )
        source = {
            "source_id": "BERKLEE_MUSIC_TEXTURE",
            "title": "Counterpoint in Music with Beth Denisch",
            "url": "https://online.berklee.edu/takenote/contemporary-counterpoint-interview-beth-denisch/",
            "publisher_domain": "online.berklee.edu",
            "article_page_verified": True,
            "article_page_kind": "article",
            "evidence_text": (
                "Counterpoint is two or more independent melodic lines working together to create music. "
                "This creates a polyphonic texture. Music made mostly of chords creates a homophonic texture "
                "and a piece for solo flute makes monophony."
            ),
        }
        source_group = {
            "group_id": "EVERGREEN_BERKLEE_MUSIC_TEXTURE",
            "topic_hint": seed["topic"],
            "publisher_families": ["berklee.edu"],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        with patch.object(
            generator, "validate_and_enrich_plan", side_effect=lambda plan: (plan, [source])
        ):
            plan = generator.build_curated_deterministic_evergreen_plan(
                "melody-stories", "2026-12-22", seed, source_group
            )

        self.assertTrue(_is_evergreen_reference_plan(plan))
        self.assertEqual(plan["story_type"], "melody_and_composition")
        self.assertEqual(plan["source_group"]["group_id"], source_group["group_id"])
        self.assertEqual(
            [engine.narration_word_count(s) for s in plan["narration_sentences"]],
            [7, 9, 10, 9],
        )
        self.assertEqual(engine.narration_word_count(plan["narration_script"]), 35)
        self.assertFalse(engine.narration_validation_error(plan["narration_script"]))
        self.assertEqual(engine.validate_creative_plan(plan), [])
        self.assertEqual(len(plan["narration_evidence"]), 3)
        quoted_words = sum(
            engine.narration_word_count(item["quote"])
            for item in plan["narration_evidence"]
        )
        self.assertLessEqual(quoted_words, 25)
        self.assertTrue(all(
            item["quote"] in source["evidence_text"]
            for item in plan["narration_evidence"]
        ))

    def test_curated_melody_fallback_refuses_unverified_or_unapproved_sources(self):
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

    def test_curated_quote_rejection_reports_the_failed_quote_and_article_excerpt(self):
        seed = engine.curated_evergreen_story_seeds("music-secrets")[0]
        seed = dict(seed)
        specification = dict(seed["deterministic_fallback"])
        evidence = [dict(item) for item in specification["narration_evidence"]]
        evidence[0]["quote"] = "This unique quotation is deliberately absent from the article."
        specification["narration_evidence"] = evidence
        seed["deterministic_fallback"] = specification
        body = (
            "A typical soundpost is a cylinder of spruce, similar to the wood used to make the top plate of the body. "
            "The post is not fixed into position, but held in place by friction. "
            "This allows for small adjustments in position and tightness, and makers set great store by such "
            "adjustments when tweaking the sound and playing properties of the instrument."
        )
        source = {
            "source_id": "EUPHONICS_SOUNDPOST_DIAGNOSTIC",
            "title": "7.6 Tonal adjustment in the violin: the soundpost",
            "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
            "publisher_domain": "euphonics.org",
            "article_page_verified": True,
            "article_page_kind": "article",
            "link_type": "publisher_article",
            "evidence_text": body,
        }
        group = {
            "group_id": "EVERGREEN_EUPHONICS_DIAGNOSTIC",
            "topic_hint": seed["topic"],
            "publisher_families": [engine.publisher_family_domain("euphonics.org")],
            "independent_publisher_count": 1,
            "sources": [source],
        }

        with self.assertRaisesRegex(
            generator.GlobalDirectorBatchError,
            "sentence=2.*This unique quotation.*evidence_excerpt=",
        ):
            generator.build_curated_deterministic_evergreen_plan(
                "music-secrets", "2026-12-13", seed, group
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


    def test_unsw_violin_body_fallback_validates_with_exact_article_evidence(self):
        first_seed = engine.curated_evergreen_story_seeds("music-secrets")[0]
        seed = engine.curated_evergreen_story_seeds(
            "music-secrets", [first_seed["topic"]]
        )[0]
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://www.phys.unsw.edu.au/jw/violintro.html",
        )
        self.assertEqual(
            seed["deterministic_fallback"]["allowed_publisher_domains"],
            ["phys.unsw.edu.au"],
        )
        source = {
            "source_id": "UNSW_VIOLIN_ACOUSTICS",
            "title": "How does a violin work?",
            "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
            "publisher_domain": "phys.unsw.edu.au",
            "article_page_verified": True,
            "article_page_kind": "article",
            "link_type": "publisher_article",
            "evidence_text": (
                "A vibrating string can produce a motion that is rich in harmonics. "
                "However, a string on its own makes little sound. "
                "The bridge and body of the violin, and other related instruments, "
                "serve to transmit some of the vibrational energy of the string into the air as sound."
            ),
        }
        group = {
            "group_id": "EVERGREEN_MUSIC_SECRETS_UNSW",
            "topic_hint": seed["topic"],
            "publisher_families": [engine.publisher_family_domain(source["publisher_domain"])],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        with patch.object(
            generator,
            "validate_and_enrich_plan",
            side_effect=lambda plan, src=source: (plan, [src]),
        ):
            plan = generator.build_curated_deterministic_evergreen_plan(
                "music-secrets", "2026-12-13", seed, group
            )

        self.assertEqual(engine.narration_word_count(plan["narration_script"]), 35)
        self.assertEqual(engine.narration_validation_error(plan["narration_script"]), "")
        self.assertEqual(engine.validate_creative_plan(plan), [])
        self.assertEqual([item["sentence_number"] for item in plan["narration_evidence"]], [2, 3, 4])
        self.assertTrue(all(
            item["quote"].casefold() in source["evidence_text"].casefold()
            for item in plan["narration_evidence"]
        ))
        quoted_words = sum(
            engine.narration_word_count(item["quote"])
            for item in plan["narration_evidence"]
        )
        self.assertEqual(quoted_words, 23)
        self.assertLessEqual(quoted_words, 25)


    def test_curated_reference_leads_receive_stable_source_ids(self):
        seed = engine.curated_evergreen_story_seeds("production-tech")[0]
        leads = generator.build_curated_reference_leads(seed)
        self.assertEqual(len(leads), len(seed["reference_urls"]))
        for reference, lead in zip(seed["reference_urls"], leads):
            stable_url = engine.source_key(reference["url"])
            digest = hashlib.sha256(stable_url.encode("utf-8")).hexdigest()[:16].upper()
            self.assertEqual(lead["source_id"], "SRC_" + digest)
            self.assertEqual(lead["url"], reference["url"])
            self.assertTrue(lead["publisher_domain"])

    def test_umasscreate_melody_seed_matches_its_verified_unit_heading(self):
        seed = engine.curated_evergreen_story_seeds("melody-stories")[0]
        reference = next(
            item for item in seed["reference_urls"]
            if engine._normalized_publisher_domain(item["url"]) == "fundamentalsofmusictheory.umasscreate.net"
        )
        self.assertEqual(reference["title"], "Melodic Motion")
        self.assertEqual(
            seed["deterministic_fallback"]["allowed_publisher_domains"],
            ["fundamentalsofmusictheory.umasscreate.net"],
        )
        html = (
            "<html><head><title>Fundamentals of Theory (An Introduction)</title>"
            "<meta property='og:type' content='article'></head>"
            "<body><h1>Melody</h1><h2>Melodic Contour</h2><h3>Melodic Motion</h3>"
            "<p>Each pitch can move to another pitch in one of three ways: it can repeat the previous pitch; "
            "it can move by step to the next pitch; or it could skip to the next pitch.</p>"
            "<p>When notes move by diatonic steps, we call this CONJUNCT MOTION or STEPWISE MOTION. "
            "We can further describe the direction of this motion as ascending or descending.</p>"
            "<p>When notes move by an interval larger than a second, we call this DISJUNCT MOTION.</p>"
            "</body></html>"
        )
        metadata = engine.extract_article_page_metadata(html)
        self.assertIn("Melodic Motion", metadata["visible_headings"])
        self.assertTrue(
            engine._article_page_verified({"title": reference["title"]}, reference["url"], html, metadata)
        )
        parser = engine.ParagraphExtractor()
        parser.feed(html)
        evidence_excerpt = " ".join(parser.paragraphs[:14])[:2200]
        expected_quotes = [
            "it can repeat the previous pitch",
            "the direction of this motion as ascending or descending",
            "we call this DISJUNCT MOTION",
        ]
        self.assertTrue(all(
            quote.casefold() in evidence_excerpt.casefold()
            for quote in expected_quotes
        ))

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
        self.assertEqual(plan["narration_sentences"][0], "Why does a violin hide a wooden soundpost?")
        self.assertEqual(plan["narration_sentences"][3], "That allows small adjustments to its position and tightness.")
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


    def test_recovery_invalidates_stale_qwen3_ready_plans_but_preserves_compatible_slots(self):
        batch_path = self._batch_path()
        batch_path.parent.mkdir(parents=True)
        stale_music_script = (
            "Why do violin makers carefully adjust the hidden soundpost? "
            "A typical soundpost is a cylinder of spruce, fitted between plates. "
            "Friction keeps the post firmly in place. "
            "Careful adjustments can change sound and playing properties."
        )
        compatible_tech_script = (
            "Why do modern music recordings use compression? "
            "A compressor turns down loud passages relative to quieter ones. "
            "It can keep a vocal at a consistent level within a mix. "
            "That reduces the recording's dynamic range."
        )
        plans = [
            {
                "production_date": "2026-12-04",
                "slot_id": "music-secrets",
                "slot_status": "ready",
                "title": "Old soundpost plan",
                "topic": "Old soundpost topic",
                "narration_script": stale_music_script,
                "narration_sentences": engine.narration_sentences(stale_music_script),
                "source_group": {"group_id": "OLD_MUSIC_GROUP"},
                "sources": [],
            },
            {
                "production_date": "2026-12-04",
                "slot_id": "production-tech",
                "slot_status": "ready",
                "title": "Existing compression plan",
                "topic": "Existing compression topic",
                "narration_script": compatible_tech_script,
                "narration_sentences": engine.narration_sentences(compatible_tech_script),
                "source_group": {"group_id": "VALID_TECH_GROUP"},
                "sources": [],
            },
            {
                "production_date": "2026-12-04",
                "slot_id": "melody-stories",
                "slot_status": "blocked",
                "blocked_reason": "Previous melody plan did not pass.",
            },
            {
                "production_date": "2026-12-04",
                "slot_id": "real-performance",
                "slot_status": "blocked",
                "blocked_reason": "Creator recording not available.",
            },
        ]
        batch_path.write_text(json.dumps({
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": plans,
        }), encoding="utf-8")

        ledger_path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        ledger_path.parent.mkdir(parents=True)
        ledger_path.write_text(json.dumps({
            "status": "completed_with_blocked_slots",
            "attempt_number": 9,
            "story_groups": [
                {
                    "group_id": "OLD_MUSIC_GROUP",
                    "topic_hint": "Old violin soundpost story hint",
                },
                {
                    "group_id": "VALID_TECH_GROUP",
                    "topic_hint": "Existing audio compression story hint",
                },
            ],
            "slots": [
                {"slot_id": "music-secrets", "status": "ready", "source_group_id": "OLD_MUSIC_GROUP"},
                {"slot_id": "production-tech", "status": "ready", "source_group_id": "VALID_TECH_GROUP"},
            ],
        }), encoding="utf-8")

        fresh_group = {
            "group_id": "FRESH_MUSIC_GROUP",
            "topic_hint": "Fresh violin soundpost friction acoustics",
            "sources": [],
        }
        fresh_script = (
            "Why does violin wood shape tone? "
            "The spruce soundpost links the violin's top and back plates. "
            "Friction alone holds the spruce post securely between the plates. "
            "Small adjustments can influence violin tone and playing response."
        )
        recent_topics_seen = []

        def build_fresh_music(slot_id, production_date, research_items, story_groups, recent_topics, now):
            recent_topics_seen.extend(recent_topics)
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "title": "Freshly rebuilt soundpost plan",
                "topic": "Fresh soundpost topic",
                "core_claim": "A violin soundpost is held by friction and can be adjusted.",
                "narration_script": fresh_script,
                "narration_sentences": engine.narration_sentences(fresh_script),
                "source_group": {"group_id": "FRESH_MUSIC_GROUP"},
                "sources": [],
            }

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

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[{"title": "Fresh violin soundpost research lead"}]),
            patch.object(
                engine, "discover_source_first_story_groups", return_value=[fresh_group]
            ),
            patch.object(generator, "_build_ready_plan", side_effect=build_fresh_music),
            patch.object(generator, "_director_for_plan", side_effect=fixture_director),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=engine.PipelineError("No new melody seed available.")),
            patch.object(engine, "curated_evergreen_story_seeds", return_value=[]),
            patch.object(
                generator, "_performance_recording_path",
                return_value=self.root / "missing-creator-take.wav",
            ),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["status"], "completed_with_blocked_slots")
        self.assertEqual(result["ready_slots"], 2)
        self.assertEqual(result["blocked_slots"], ["melody-stories", "real-performance"])
        self.assertNotIn("Old violin soundpost story hint", recent_topics_seen)
        self.assertIn("Existing audio compression story hint", recent_topics_seen)
        self.assertEqual(engine.narration_validation_error(fresh_script), "")
        final_plans = {
            item["slot_id"]: item
            for item in load_daily_batch(batch_path, expected_date="2026-12-04")
        }
        self.assertEqual(final_plans["music-secrets"]["title"], "Freshly rebuilt soundpost plan")
        self.assertEqual(final_plans["production-tech"]["title"], "Existing compression plan")
        self.assertEqual(final_plans["production-tech"]["slot_status"], "ready")
        self.assertEqual(
            json.loads(ledger_path.read_text(encoding="utf-8"))["attempt_number"],
            10,
        )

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
            "narration_script": "Why does violin wood shape tone? The spruce soundpost links the violin's top and back plates. Friction alone holds the spruce post securely between the plates. Small adjustments can influence violin tone and playing response.",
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
                "narration_script": "Why does violin wood shape tone? The spruce soundpost links the violin's top and back plates. Friction alone holds the spruce post securely between the plates. Small adjustments can influence violin tone and playing response.",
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
            patch.dict(os.environ, {"VIOLIN_PERFORMANCE_MODE": "creator_recorded_performance"}),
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

    def test_real_performance_evergreen_story_accepts_validated_midi_mode(self):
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
            patch.object(
                engine,
                "curated_evergreen_story_seeds",
                side_effect=lambda slot_id, recent_topics=None: (
                    [] if slot_id == "real-performance" else [{
                        "story_type": generator.SLOT_STORY_TYPES[slot_id][0],
                        "topic": f"generic test concept for {slot_id}",
                        "title": f"Generic test explainer for {slot_id}",
                        "description": f"research query for {slot_id}",
                        "evidence_mode": "evergreen_reference",
                    }]
                ),
            ),
            patch.object(engine, "generate_evergreen_story_seed", side_effect=seed) as seed_generator,
            patch.object(engine, "research_story_sources", return_value=[]),
            patch.object(engine, "build_evergreen_reference_story_group", side_effect=make_group),
            patch(
                "performance_input.load_midi_performance_sidecar",
                return_value={
                    "performance_mode": "midi_arrangement",
                    "source": "midi:builtin-sampled-violin-arrangement.mid",
                    "sidecar_path": "animation2d/3d-character-spike/assets/performance-events/builtin-sampled-violin-arrangement.json",
                    "bpm": 80,
                    "duration_seconds": 24,
                    "note_events": [{"time": 0, "note": 64, "velocity": 80, "duration_seconds": 0.75}] * 4,
                    "audio_rendering": "cc0_multisampled_violin",
                    "performance_claim": "MIDI-led; not a creator-recorded take.",
                    "midi_metadata": {"mapped_first_position_notes": 4, "open_string_notes": 0},
                },
            ),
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
        self.assertEqual(performance["performance_mode"], "midi_arrangement")
        self.assertEqual(performance["performance_input"]["note_count"], 4)
        self.assertEqual(performance["performance_input"]["source"], "midi:builtin-sampled-violin-arrangement.mid")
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
        # Production authorization is runtime-injected only after the daily
        # runner validates the committed public illustration approval.
        story["production_authorization"] = {
            "mode": "approved_public_motion_graphics",
            "visual_provider": "local_vector",
            "illustration_approval_sha256": "f" * 64,
        }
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



    def test_private_qwen3_contract_rejects_overlong_body_sentences_and_hooks(self):
        overlong_body = (
            "Why does a violin hide a wooden soundpost? "
            "A typical post is a spruce cylinder very carefully fitted between the plates. "
            "Friction keeps the soundpost in place. "
            "That allows small adjustments to position and tightness."
        )
        body_issue = engine.narration_validation_error(overlong_body)
        self.assertIn("body sentence 2", body_issue)
        self.assertIn("13 words", body_issue)

        overlong_hook = (
            "Why do violin makers carefully adjust the hidden soundpost? "
            "A typical soundpost is a cylinder of spruce, fitted between plates. "
            "Friction keeps the post firmly in place. "
            "Careful adjustments can change sound and playing properties."
        )
        hook_issue = engine.narration_validation_error(overlong_hook)
        self.assertIn("opening hook", hook_issue)
        self.assertIn("9 words", hook_issue)

    def test_every_curated_fallback_matches_private_qwen3_sentence_limits(self):
        for slot_id, candidates in engine.EVERGREEN_REFERENCE_SEED_CATALOG.items():
            for candidate_index, seed in enumerate(candidates):
                with self.subTest(slot_id=slot_id, candidate_index=candidate_index):
                    specification = seed["deterministic_fallback"]
                    script = " ".join(specification["narration_sentences"])
                    self.assertEqual(engine.narration_validation_error(script), "")

    def test_all_curated_evergreen_seeds_meet_exact_35_word_four_sentence_contract(self):
        """Keep reviewed deterministic narration aligned with the voice calibration."""
        for slot_id in ("music-secrets", "production-tech", "melody-stories"):
            with self.subTest(slot_id=slot_id):
                seeds = engine.curated_evergreen_story_seeds(slot_id)
                self.assertTrue(seeds, f"{slot_id} must have a reviewed curated seed")
                specification = seeds[0]["deterministic_fallback"]
                sentences = specification["narration_sentences"]
                self.assertEqual(len(sentences), 4)
                script = " ".join(sentences)
                self.assertEqual(
                    engine.narration_word_count(script),
                    35,
                    f"{slot_id} deterministic narration must contain exactly 35 spoken tokens",
                )
                self.assertEqual(
                    engine.narration_validation_error(script),
                    "",
                    f"{slot_id} deterministic narration must satisfy the four-beat voice contract",
                )


    def test_each_educational_slot_has_a_distinct_curated_fallback_after_its_first_topic_is_used(self):
        """The evergreen catalogue must rotate to another verified topic, not stall."""
        for slot_id in ("music-secrets", "production-tech", "melody-stories"):
            with self.subTest(slot_id=slot_id):
                seeds = engine.curated_evergreen_story_seeds(slot_id)
                self.assertGreaterEqual(len(seeds), 2)
                used_topics = [seeds[0]["topic"], seeds[0]["title"]]
                remaining = engine.curated_evergreen_story_seeds(slot_id, recent_topics=used_topics)
                self.assertTrue(remaining, "A fresh curated fallback must remain after the first topic is used.")
                self.assertEqual(remaining[0]["topic"], seeds[1]["topic"])
                specification = remaining[0]["deterministic_fallback"]
                sentences = specification["narration_sentences"]
                self.assertEqual(len(sentences), 4)
                script = " ".join(sentences)
                self.assertEqual(engine.narration_word_count(script), 35)
                self.assertEqual(engine.narration_validation_error(script), "")
                evidence = specification["narration_evidence"]
                self.assertEqual([item["sentence_number"] for item in evidence], [2, 3, 4])
                self.assertTrue(all(len(item["quote"]) >= 28 for item in evidence))
                self.assertLessEqual(sum(engine.narration_word_count(item["quote"]) for item in evidence), 25)
                self.assertTrue(any(scene.get("visual_mode") == "cover_performance" for scene in specification["scenes"]))
        self.assertIn("mcgill.ca", engine.EVERGREEN_REFERENCE_HOSTS)
        self.assertIn("mtosmt.org", engine.EVERGREEN_REFERENCE_HOSTS)

    def test_mp3_perceptual_compression_seed_remains_after_existing_tech_topics_are_used(self):
        """Production Tech has a verified fallback beyond the already-used audio topics."""
        seeds = engine.curated_evergreen_story_seeds("production-tech")
        used_topics = [
            value
            for seed in seeds
            if seed.get("title") != "How MP3 Makes Music Files Smaller"
            for value in (seed.get("topic", ""), seed.get("title", ""))
        ]
        remaining = engine.curated_evergreen_story_seeds(
            "production-tech",
            recent_topics=used_topics,
        )
        selected = next(
            (seed for seed in remaining if seed.get("title") == "How MP3 Makes Music Files Smaller"),
            None,
        )
        self.assertIsNotNone(selected)
        self.assertEqual(
            selected["reference_urls"][0]["url"],
            "https://www.cs.cmu.edu/~15322/book/ch15/02.html",
        )
        specification = selected["deterministic_fallback"]
        self.assertIn("cs.cmu.edu", specification["allowed_publisher_domains"])
        narration = specification["narration_sentences"]
        self.assertEqual([engine.narration_word_count(s) for s in narration], [7, 9, 10, 9])
        self.assertEqual(engine.narration_validation_error(" ".join(narration)), "")
        publisher_text = (
            "louder frequencies mask quieter ones. "
            "When frequencies cannot be perceived, whether because of masking or the absolute threshold, "
            "we can remove them from the spectrum. "
            "Lossy music compression formats (like MP3 and Ogg Vorbis files) can achieve compression factors "
            "around 10x relative to uncompressed CD-quality audio, with nearly imperceptible distortion."
        )
        for evidence in specification["narration_evidence"]:
            self.assertIn(evidence["quote"], publisher_text)
            self.assertGreaterEqual(len(evidence["quote"]), 28)
        self.assertLessEqual(
            sum(engine.narration_word_count(item["quote"]) for item in specification["narration_evidence"]),
            25,
        )



    def test_third_music_secrets_fallback_uses_opening_euphonics_evidence(self):
        existing = engine.curated_evergreen_story_seeds("music-secrets")
        self.assertGreaterEqual(len(existing), 3)
        seed = engine.curated_evergreen_story_seeds(
            "music-secrets",
            recent_topics=[existing[0]["topic"], existing[1]["topic"]],
        )[0]
        self.assertEqual(
            seed["topic"],
            "Why violin makers fine-tune soundpost contact to alter tone and response",
        )
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
        )
        self.assertEqual(
            seed["deterministic_fallback"]["allowed_publisher_domains"],
            ["euphonics.org"],
        )
        source = {
            "source_id": "EUPHONICS_SOUNDPOST_OPENING",
            "title": "7.6 Tonal adjustment in the violin: the soundpost",
            "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
            "publisher_domain": "euphonics.org",
            "article_page_verified": True,
            "article_page_kind": "article",
            "link_type": "publisher_article",
            "evidence_text": (
                "After that lengthy discussion of the physics behind bridge adjustment on a violin, "
                "we now turn to the other major resource of a tone adjuster: the soundpost. "
                "First, we need to be clear about what the soundpost is, and where it can be found. "
                "A typical soundpost is a cylinder of spruce, similar to the wood used to make the top plate of the body. "
                "It is about 6 mm in diameter, small enough to be inserted through one f-hole using a special tool. "
                "The violin maker cuts the length and the angles on the ends of the post very carefully, "
                "so that it sits snugly against the two plates at the desired position. "
                "The post is not fixed into position, but held in place by friction. "
                "This allows for small adjustments in position and tightness, and makers set great store by such "
                "adjustments when tweaking the sound and playing properties of the instrument."
            ),
        }
        group = {
            "group_id": "EVERGREEN_EUPHONICS_SOUNDPOST_OPENING",
            "topic_hint": seed["topic"],
            "publisher_families": [engine.publisher_family_domain("euphonics.org")],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        with patch.object(
            generator,
            "validate_and_enrich_plan",
            side_effect=lambda plan: (plan, [source]),
        ):
            plan = generator.build_curated_deterministic_evergreen_plan(
                "music-secrets", "2026-12-13", seed, group
            )

        self.assertEqual(engine.narration_word_count(plan["narration_script"]), 35)
        self.assertEqual(engine.narration_validation_error(plan["narration_script"]), "")
        self.assertEqual(engine.validate_creative_plan(plan), [])
        self.assertEqual(
            [item["sentence_number"] for item in plan["narration_evidence"]],
            [2, 3, 4],
        )
        self.assertTrue(all(
            item["quote"].casefold() in source["evidence_text"].casefold()
            for item in plan["narration_evidence"]
        ))
        quoted_words = sum(
            engine.narration_word_count(item["quote"])
            for item in plan["narration_evidence"]
        )
        self.assertEqual(quoted_words, 23)
        self.assertLessEqual(quoted_words, 25)


    def test_second_evergreen_fallbacks_use_direct_sources_and_exact_bounded_quotes(self):
        music = engine.curated_evergreen_story_seeds("music-secrets")
        production = engine.curated_evergreen_story_seeds("production-tech")
        self.assertGreaterEqual(len(music), 2)
        self.assertGreaterEqual(len(production), 2)

        music_seed = music[1]
        music_spec = music_seed["deterministic_fallback"]
        self.assertEqual(
            music_seed["reference_urls"][0]["url"],
            "https://www.phys.unsw.edu.au/jw/violintro.html",
        )
        self.assertEqual(music_spec["allowed_publisher_domains"], ["phys.unsw.edu.au"])
        music_excerpt = (
            "string on its own makes little sound ... "
            "bridge and body of the violin ... "
            "vibrational energy of the string into the air as sound"
        )
        music_quotes = [item["quote"] for item in music_spec["narration_evidence"]]
        self.assertTrue(all(quote in music_excerpt for quote in music_quotes))
        self.assertEqual(engine.narration_word_count(" ".join(music_spec["narration_sentences"])), 35)
        self.assertLessEqual(sum(engine.narration_word_count(q) for q in music_quotes), 25)

        production_seed = production[1]
        production_spec = production_seed["deterministic_fallback"]
        self.assertEqual(
            production_seed["reference_urls"][0]["url"],
            "https://www.cs.cmu.edu/~15322/book/ch13/06.html",
        )
        self.assertEqual(production_spec["allowed_publisher_domains"], ["cs.cmu.edu"])
        production_excerpt = (
            "turning down the loud passages relative to the quiet ones ... "
            "keeping a vocal at a consistent level within a mix ... "
            "A compressor reduces this range"
        )
        production_quotes = [item["quote"] for item in production_spec["narration_evidence"]]
        self.assertTrue(all(quote in production_excerpt for quote in production_quotes))
        self.assertEqual(engine.narration_word_count(" ".join(production_spec["narration_sentences"])), 35)
        self.assertLessEqual(sum(engine.narration_word_count(q) for q in production_quotes), 25)


    def test_music_secrets_vibrato_fallback_has_direct_unsw_support(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("music-secrets")
            if item["topic"] == "How violin vibrato changes timbre as well as pitch"
        )
        specification = seed["deterministic_fallback"]
        sentences = specification["narration_sentences"]
        script = " ".join(sentences)
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://www.phys.unsw.edu.au/jw/violinarticulation.html",
        )
        self.assertEqual(specification["allowed_publisher_domains"], ["phys.unsw.edu.au"])
        self.assertEqual([engine.narration_word_count(value) for value in sentences], [7, 9, 10, 9])
        self.assertEqual(engine.narration_word_count(script), 35)
        self.assertFalse(engine.narration_validation_error(script))
        article_excerpt = (
            "Vibrato changes the pitch of the note played. It also changes the amplitude and the spectrum. "
            "The regular rocking backwards and forwards of the finger on the left hand that stops the string "
            "changes the length of the string. This causes a cyclical variation in pitch. "
            "This has the effect of changing the timbre of the instrument as well."
        )
        quotes = [item["quote"] for item in specification["narration_evidence"]]
        self.assertTrue(all(quote in article_excerpt for quote in quotes))
        self.assertTrue(all(len(quote) >= 28 for quote in quotes))
        self.assertEqual([item["sentence_number"] for item in specification["narration_evidence"]], [2, 3, 4])
        self.assertLessEqual(sum(engine.narration_word_count(quote) for quote in quotes), 25)


    def test_production_tech_bit_depth_fallback_has_direct_columbia_support(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("production-tech")
            if item["topic"] == "How audio bit depth controls quantization noise and dynamic range"
        )
        specification = seed["deterministic_fallback"]
        sentences = specification["narration_sentences"]
        script = " ".join(sentences)
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://sites.music.columbia.edu/cmc/MusicAndComputers/applets/2_2_sampled_fader.php",
        )
        self.assertEqual(specification["allowed_publisher_domains"], ["sites.music.columbia.edu"])
        self.assertEqual(
            [engine.narration_word_count(sentence) for sentence in sentences],
            [7, 9, 10, 9],
        )
        self.assertEqual(engine.narration_word_count(script), 35)
        self.assertFalse(engine.narration_validation_error(script))
        article_excerpt = (
            "we are quantizing to 5 bits, which only gives us 32 levels ... "
            "An audio CD uses 16 bits, which yields 65,536 levels and extremely low hiss ... "
            "Quantization can cause hiss in a digital recording"
        )
        quotes = [item["quote"] for item in specification["narration_evidence"]]
        self.assertTrue(all(quote in article_excerpt for quote in quotes))
        self.assertEqual([item["sentence_number"] for item in specification["narration_evidence"]], [2, 3, 4])
        self.assertLessEqual(sum(engine.narration_word_count(quote) for quote in quotes), 25)


    def test_melody_motive_fallback_has_direct_puget_sound_support(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("melody-stories")
            if item["topic"] == "How composers develop short musical motives through later sequences"
        )
        specification = seed["deterministic_fallback"]
        sentences = specification["narration_sentences"]
        script = " ".join(sentences)
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://musictheory.pugetsound.edu/mt21c/MotiveSection.html",
        )
        self.assertEqual(
            specification["allowed_publisher_domains"],
            ["musictheory.pugetsound.edu"],
        )
        self.assertEqual(
            [engine.narration_word_count(sentence) for sentence in sentences],
            [7, 9, 10, 9],
        )
        self.assertEqual(engine.narration_word_count(script), 35)
        self.assertFalse(engine.narration_validation_error(script))
        article_excerpt = (
            "A motive (or motif) is the smallest identifiable melodic idea in music ... "
            "Later in the movement we find Beethoven extracting motives from this four-measure phrase "
            "in order to develop them through sequences."
        )
        quotes = [item["quote"] for item in specification["narration_evidence"]]
        self.assertTrue(all(quote in article_excerpt for quote in quotes))
        self.assertEqual([item["sentence_number"] for item in specification["narration_evidence"]], [2, 3, 4])
        self.assertLessEqual(sum(engine.narration_word_count(quote) for quote in quotes), 25)


    def test_melody_triad_fallback_has_direct_columbia_support(self):
        seed = next(
            item for item in engine.curated_evergreen_story_seeds("melody-stories")
            if item["topic"] == (
                "How a minor triad shapes the opening motive of Mendelssohn's Fingal's Cave"
            )
        )
        specification = seed["deterministic_fallback"]
        sentences = specification["narration_sentences"]
        script = " ".join(sentences)
        self.assertEqual(
            seed["reference_urls"][0]["url"],
            "https://ccnmtl.columbia.edu/projects/majmin/lessons/10236.html",
        )
        self.assertEqual(
            specification["allowed_publisher_domains"],
            ["ccnmtl.columbia.edu"],
        )
        self.assertEqual(
            [engine.narration_word_count(sentence) for sentence in sentences],
            [7, 9, 10, 9],
        )
        self.assertEqual(engine.narration_word_count(script), 35)
        self.assertFalse(engine.narration_validation_error(script))
        article_excerpt = (
            "are going to have a motive based on the triad ... "
            "go right back to its neighbor in the triad ... "
            "elaboration of a single underlying minor triad"
        )
        quotes = [item["quote"] for item in specification["narration_evidence"]]
        self.assertTrue(all(quote in article_excerpt for quote in quotes))
        self.assertEqual(
            [item["sentence_number"] for item in specification["narration_evidence"]],
            [2, 3, 4],
        )
        self.assertLessEqual(
            sum(engine.narration_word_count(quote) for quote in quotes),
            25,
        )



if __name__ == "__main__":
    unittest.main()
