# CI retrigger: validate the latest music-relevance regression tests.
"""Tests for evidence-first article discovery and story grouping."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as pipeline


# General fixtures stay fresh; freshness boundary tests below inject an explicit as_of.
FIXTURE_PUBLICATION_TIME = datetime.now(timezone.utc).replace(microsecond=0)


def article(title, domain, path, body):
    return {
        "title": title,
        "publisher_name": domain,
        "publisher_domain": domain,
        "url": f"https://{domain}/{path}",
        "date": FIXTURE_PUBLICATION_TIME.date().isoformat(),
        "published_at_utc": FIXTURE_PUBLICATION_TIME.isoformat().replace("+00:00", "Z"),
        "publication_date_source": "test publisher metadata",
        "article_page_verified": True,
        "article_page_kind": "article_metadata",
        "source_feed": "test direct article",
        "link_type": "publisher_article",
        "evidence_text": body,
    }


MIT_ARTICLE = article(
    "MIT engineers develop a physics based virtual violin model",
    "news.mit.edu",
    "2026/virtual-violin-model",
    (
        "MIT engineers developed a physics based computational violin model. "
        "The model simulates string vibration and the interaction between the "
        "instrument structure and surrounding air. Researchers can change wood "
        "type and body thickness to compare predicted acoustic properties before "
        "building a physical instrument. The current model handles plucked strings "
        "more completely than the complex interaction involved in bowing."
    ),
)

SECOND_ARTICLE = article(
    "MIT's virtual violin model explains realistic instrument sounds",
    "physicsworld.com",
    "features/mit-virtual-violin-sound-model",
    (
        "Researchers at MIT developed a virtual violin model that simulates string "
        "vibrations and explains how the instrument body interacts with surrounding "
        "air. The computational design produces realistic sounds when strings are "
        "plucked. The team can adjust digital wood properties and body dimensions "
        "to examine predicted acoustic results. Reproducing the interaction of a "
        "bow with the strings remains a more difficult modelling problem."
    ),
)

UNRELATED_ARTICLE = article(
    "MIT museum opens a new exhibition about modern architecture",
    "museumreview.example",
    "arts/mit-architecture-exhibition",
    (
        "The museum announced a new architecture exhibition featuring buildings "
        "from several cities. Curators assembled drawings, models, photographs, "
        "and design notes to explain how urban spaces have changed. The public "
        "display includes historical materials and interviews with architects."
    ),
)


PHIL_COLLINS_FAREWELL = article(
    "Phil Collins details farewell tour dates and plans for a new album",
    "tournews.example",
    "music/phil-collins-farewell-tour",
    (
        "Phil Collins is a British musician and singer. He has released many albums "
        "and songs with Genesis and as a solo artist. This report explains his "
        "farewell tour schedule and final concert dates, including venues and "
        "ticket details. His music remains popular with fans."
    ),
)

PHIL_COLLINS_REMASTER = article(
    "Phil Collins previews a remastered album from Genesis sessions with unheard recordings",
    "albumnews.example",
    "music/phil-collins-genesis-remaster",
    (
        "Phil Collins is a British musician and singer. He has released many albums "
        "and songs with Genesis and as a solo artist. This article previews a "
        "remastered Genesis box set with previously unheard studio recordings. "
        "His music remains popular with fans."
    ),
)


SPACE_CADET_BILLBOARD = article(
    "Hear Karen O's Original Song Soft Machine in Kid Koala's Space Cadet",
    "billboard.com",
    "culture/tv-film/space-cadet-karen-o-soft-machine",
    (
        "Music is a centerpiece of Space Cadet, the film adaptation of Kid Koala's "
        "graphic novel. The animated movie has no dialogue. The exclusive clip is "
        "soundtracked by the mournful original song Soft Machine, written and "
        "performed by Karen O. Space Cadet follows astronaut Celeste on her first "
        "solo mission and the Guardianbot Robot who raised her. Kid Koala directed "
        "the film and composed its original score."
    ),
)

SPACE_CADET_WEEKLY_ROUNDUP = article(
    "Weekly Film Music Roundup (November 13, 2026)",
    "filmmusicreporter.com",
    "2026/11/13/weekly-film-music-roundup-november-13-2026",
    (
        "Opening in theaters nationwide this weekend is the gothic fantasy comedy "
        "Ebenezer, directed by Ti West and starring Johnny Depp, Rupert Grint, Daisy "
        "Ridley and Ian McKellen. The film's original music is composed by Tyler "
        "Bates. Milan Records has released a soundtrack album featuring the "
        "composer's score today. Also opening nationwide is the action thriller "
        "How to Rob a Bank, with original music composed by Dom Lewis."
    ),
)

SPACE_CADET_SECOND_ARTICLE = article(
    "Kid Koala's Space Cadet Features Karen O's New Song Soft Machine",
    "animationmusicjournal.example",
    "2026/space-cadet-kid-koala-karen-o-soft-machine",
    (
        "Kid Koala's animated film Space Cadet features the original song Soft "
        "Machine, performed by Karen O. The dialogue-free story follows astronaut "
        "Celeste and her guardian robot as she begins a solo mission. The new song "
        "adds a wistful musical thread to the Space Cadet film, whose score was "
        "also composed by Kid Koala."
    ),
)



class EvidenceFirstGroupingTests(unittest.TestCase):
    def test_same_subject_articles_form_a_group_before_story_selection(self):
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, SECOND_ARTICLE])
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["independent_publisher_count"], 2)
        self.assertEqual(set(group["publisher_families"]), {"mit.edu", "physicsworld.com"})
        self.assertEqual(len(group["source_ids"]), 2)
        self.assertTrue(all(len(item["evidence_text"]) >= 90 for item in group["sources"]))



    def test_gdelt_discovery_query_is_music_specific(self):
        query = pipeline.GDELT_MUSIC_DISCOVERY_QUERY.casefold()
        for term in ("music", "violin", "composer", "acoustics", "string vibration"):
            self.assertIn(term, query)
        for unrelated_category in ("entertainment", "culture", "film", "science"):
            self.assertNotIn(unrelated_category, query)
        # "music technology" is a relevant phrase; only bare, broad technology
        # discovery is excluded.
        self.assertIn('"music technology"', query)
        self.assertNotIn("(technology", query)
        self.assertNotIn(" or technology", query)

    def test_source_first_groups_reject_sports_and_weather_topics(self):
        sports = {
            "topic_hint": "New Jersey Devils vs New York Rangers prediction and odds",
            "sources": [
                {"title": "New Jersey Devils and New York Rangers game preview",
                 "evidence_text": "The teams meet tonight. The Devils seek a win in the hockey game."},
                {"title": "New Jersey Devils vs Rangers betting preview",
                 "evidence_text": "The Devils and Rangers face off in a hockey matchup with game odds."},
            ],
        }
        weather = {
            "topic_hint": "High winds topple trees and prompt road closures",
            "sources": [
                {"title": "High winds topple trees in Hillsborough",
                 "evidence_text": "Wind gusts toppled trees and poles, prompting road closures."},
                {"title": "Road closures follow high winds in Hillsborough",
                 "evidence_text": "Strong winds brought down trees and utility poles near roads."},
            ],
        }

        self.assertFalse(pipeline.is_music_relevant_story_group(sports))
        self.assertFalse(pipeline.is_music_relevant_story_group(weather))

    def test_ambiguous_headline_words_do_not_count_as_music_evidence(self):
        ambiguous_groups = [
            {
                "topic_hint": "A new bass record is set at a local track",
                "sources": [
                    {"title": "A new bass record at the local track",
                     "evidence_text": "A local event set a new record on the track."},
                    {"title": "Record reported after the track event",
                     "evidence_text": "The event organisers confirmed the result."},
                ],
            },
            {
                "topic_hint": "A studio producer announces a new audio facility",
                "sources": [
                    {"title": "Studio producer announces an audio facility",
                     "evidence_text": "The company opened a new production facility."},
                    {"title": "New studio facility announced by local producer",
                     "evidence_text": "The business confirmed the expansion."},
                ],
            },
            {
                "topic_hint": "A manufacturer releases a new financial instrument",
                "sources": [
                    {"title": "A new instrument is released",
                     "evidence_text": "The company announced a new financial instrument."},
                    {"title": "Instrument release expands the market",
                     "evidence_text": "The release covers a new market product."},
                ],
            },
        ]

        for group in ambiguous_groups:
            with self.subTest(topic=group["topic_hint"]):
                self.assertFalse(pipeline.is_music_relevant_story_group(group))

    def test_ambiguous_article_seeds_are_not_sent_for_music_source_expansion(self):
        unrelated = {
            "title": "Studio producer sets a new track record",
            "url": "https://example.com/industry/studio-track-record",
            "publisher_domain": "example.com",
            "evidence_text": "The company reported a record year at its new studio.",
        }
        self.assertFalse(pipeline.is_music_relevant_story_item(unrelated))

    def test_personal_health_story_is_not_music_relevant_when_music_is_only_biographical_context(self):
        health_group = {
            "topic_hint": "Phil Collins opens up about health struggles and near-death experience",
            "sources": [
                {
                    "title": "Phil Collins opens up about health struggles and near-death experience",
                    "evidence_text": (
                        "Phil Collins is a musician and singer who recorded many albums and songs. "
                        "His work with Genesis and his solo music remain popular with listeners. "
                        "The interview focuses on his medical condition and recent health struggles."
                    ),
                },
                {
                    "title": "Phil Collins admits he was close to death's door",
                    "evidence_text": (
                        "Phil Collins discussed his health, alcohol abuse and medical recovery. "
                        "The article mentions his music career and famous songs as background."
                    ),
                },
            ],
        }
        self.assertFalse(pipeline.is_music_relevant_story_group(health_group))

    def test_explicit_music_subject_can_still_be_relevant_when_health_is_mentioned(self):
        music_health_group = {
            "topic_hint": "How music supports recovery and wellbeing",
            "sources": [
                {
                    "title": "How music supports recovery and wellbeing",
                    "evidence_text": "Researchers studied music listening and rhythm during rehabilitation.",
                },
                {
                    "title": "Music sessions explored as part of recovery care",
                    "evidence_text": "The study examines musical listening and its role in patient care.",
                },
            ],
        }
        self.assertTrue(pipeline.is_music_relevant_story_group(music_health_group))

    def test_overlapping_personal_story_groups_collapse_only_when_the_event_matches(self):
        body = (
            "Phil Collins is a musician and singer. He discussed his health struggles, "
            "medical treatment and recovery in a recent interview."
        )
        first = {
            "group_id": "HEALTH_A",
            "topic_hint": "Phil Collins opens up about health struggles and near-death experience",
            "source_ids": ["SRC_A", "SRC_B", "SRC_C", "SRC_D"],
            "sources": [
                {"title": "Phil Collins opens up about health struggles", "evidence_text": body},
                {"title": "Phil Collins discusses medical struggles", "evidence_text": body},
            ],
            "preferred_source_count": 2,
            "oldest_source_age_hours": 12,
            "independent_publisher_count": 4,
            "evidence_characters": 500,
        }
        second = {
            "group_id": "HEALTH_B",
            "topic_hint": "Phil Collins admits he was close to death's door",
            "source_ids": ["SRC_A", "SRC_E", "SRC_F"],
            "sources": [
                {"title": "Phil Collins admits he was close to death's door", "evidence_text": body},
                {"title": "Phil Collins opens up about alcohol abuse", "evidence_text": body},
            ],
            "preferred_source_count": 1,
            "oldest_source_age_hours": 20,
            "independent_publisher_count": 3,
            "evidence_characters": 350,
        }
        unrelated = {
            "group_id": "ALBUM_C",
            "topic_hint": "Phil Collins previews a remastered Genesis album",
            "source_ids": ["SRC_G", "SRC_H"],
            "sources": [
                {
                    "title": "Phil Collins previews a remastered Genesis album",
                    "evidence_text": "Phil Collins discussed newly remastered recordings from Genesis sessions.",
                },
                {
                    "title": "A new Genesis album box set is announced",
                    "evidence_text": "The release features remastered music and previously unheard recordings.",
                },
            ],
            "preferred_source_count": 1,
            "oldest_source_age_hours": 24,
            "independent_publisher_count": 2,
            "evidence_characters": 250,
        }

        self.assertTrue(pipeline._story_groups_describe_same_event(first, second))
        self.assertFalse(pipeline._story_groups_describe_same_event(first, unrelated))

        retained = pipeline._deduplicate_story_groups([first, second, unrelated])
        self.assertEqual(len(retained), 2)
        self.assertEqual(retained[0]["group_id"], first.get("group_id"))

    def test_source_first_groups_keep_music_topics_and_multi_article_context(self):
        music = {
            "topic_hint": "MIT engineers develop a physics based virtual violin model",
            "sources": [MIT_ARTICLE, SECOND_ARTICLE],
        }
        body_only_music = {
            "topic_hint": "An artist recalls an unusual collaboration",
            "sources": [
                {"title": "An artist recalls an unusual collaboration",
                 "evidence_text": "The bassist described the melody, harmony and rhythm of the song."},
                {"title": "An interview revisits the collaboration",
                 "evidence_text": "The composer discussed the guitar arrangement and recorded music."},
            ],
        }

        self.assertTrue(pipeline.is_music_relevant_story_group(music))
        self.assertTrue(pipeline.is_music_relevant_story_group(body_only_music))

    def test_source_expansion_skips_nonmusic_seeds_before_search(self):
        unrelated = {
            "title": "New Jersey Devils vs New York Rangers prediction and odds",
            "url": "https://example.com/sports/devils-rangers-preview",
            "publisher_domain": "example.com",
            "evidence_text": "The teams meet in a hockey game with betting odds.",
        }
        self.assertFalse(pipeline.is_music_relevant_story_item(unrelated))
        self.assertTrue(pipeline.is_music_relevant_story_item(MIT_ARTICLE))

    def test_narration_evidence_bridge_returns_an_exact_article_quote(self):
        sentence = "MIT engineers developed a physics based computational violin model."
        quote = pipeline._exact_publisher_quote_for_claim(sentence, MIT_ARTICLE)
        self.assertTrue(quote)
        self.assertIn(quote, MIT_ARTICLE["evidence_text"])
        self.assertGreaterEqual(len(quote), 28)

    def test_narration_evidence_bridge_rejects_a_claim_not_supported_by_the_article(self):
        sentence = "The violin creates a mysterious emotional colour through magic."
        self.assertEqual(pipeline._exact_publisher_quote_for_claim(sentence, MIT_ARTICLE), "")

    def test_evergreen_narration_can_use_one_exactly_verified_article(self):
        first = dict(MIT_ARTICLE, source_id="SRC_MIT")
        plan = {
            "narration_script": (
                "Why is a virtual violin model useful? "
                "The model simulates string vibration and the interaction between the instrument structure and surrounding air. "
                "Researchers can change wood type and body thickness to compare predicted acoustic properties before building a physical instrument. "
                "The current model handles plucked strings more completely than the complex interaction involved in bowing."
            )
        }
        evidence = pipeline.validate_narration_against_sources(
            plan, [first], allow_single_source=True
        )
        self.assertEqual({item["sentence_number"] for item in evidence}, {2, 3, 4})
        self.assertEqual({item["source_id"] for item in evidence}, {"SRC_MIT"})

    def test_narration_cites_more_than_one_independent_publisher_when_available(self):
        first = dict(MIT_ARTICLE, source_id="SRC_MIT")
        second = dict(SECOND_ARTICLE, source_id="SRC_PHYSICS")
        plan = {
            "narration_script": (
                "What makes a virtual violin model believable? "
                "The model simulates string vibrations and the instrument body's interaction with surrounding air. "
                "Researchers can adjust digital wood properties and body dimensions to compare predicted acoustic results. "
                "Reproducing bow and string interaction remains more difficult than modelling plucked strings."
            )
        }

        evidence = pipeline.validate_narration_against_sources(plan, [first, second])

        self.assertEqual({item["sentence_number"] for item in evidence}, {2, 3, 4})
        self.assertEqual(
            {pipeline.publisher_family_domain(item["publisher_domain"]) for item in evidence},
            {"mit.edu", "physicsworld.com"},
        )
        self.assertGreaterEqual(len({item["source_id"] for item in evidence}), 2)
    def test_same_musician_mention_does_not_join_unrelated_story_events(self):
        self.assertFalse(
            pipeline.story_articles_cover_same_subject(
                PHIL_COLLINS_FAREWELL, PHIL_COLLINS_REMASTER
            )
        )
        self.assertEqual(
            pipeline.build_verified_story_groups([
                PHIL_COLLINS_FAREWELL, PHIL_COLLINS_REMASTER
            ]),
            [],
        )

    def test_editorial_planner_literal_skip_is_a_valid_decline(self):
        parsed = pipeline.parse_planner_result({"response": "skip"})
        self.assertTrue(parsed["skip"])
        self.assertIn("declined", parsed["reason"])

    def test_missing_group_id_is_inferred_only_from_unique_independent_citations(self):
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, SECOND_ARTICLE])
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(
            pipeline._resolve_selected_story_group_id(
                {"sources": group["source_ids"]},
                {group["group_id"]: group},
            ),
            group["group_id"],
        )
        self.assertEqual(
            pipeline._resolve_selected_story_group_id(
                {"sources": [group["source_ids"][0], "SRC_NOT_IN_GROUP"]},
                {group["group_id"]: group},
            ),
            "",
        )

    def test_weekly_film_music_roundup_is_not_corroboration_for_space_cadet(self):
        self.assertFalse(
            pipeline.story_articles_cover_same_subject(
                SPACE_CADET_BILLBOARD, SPACE_CADET_WEEKLY_ROUNDUP
            )
        )
        self.assertEqual(
            pipeline.build_verified_story_groups([
                SPACE_CADET_BILLBOARD, SPACE_CADET_WEEKLY_ROUNDUP
            ]),
            [],
        )

    def test_a_second_article_with_the_same_named_subject_can_corroborate(self):
        groups = pipeline.build_verified_story_groups([
            SPACE_CADET_BILLBOARD, SPACE_CADET_SECOND_ARTICLE
        ])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["independent_publisher_count"], 2)

    def test_story_relevance_cannot_be_satisfied_by_genre_words_only(self):
        plan = {
            "topic": "Film Music and Animation",
            "title": "The Melancholy Lullaby of Space Cadet",
            "description": "Space Cadet; Soft Machine; Karen O; Kid Koala.",
            "hook": "A silent film needs music.",
            "narration_script": (
                "A silent film needs music. Space Cadet has no dialogue. "
                "Karen O performed Soft Machine for Kid Koala's animated film. "
                "The song gives the film an emotional center."
            ),
        }
        self.assertFalse(
            pipeline.source_supports_story(plan, SPACE_CADET_WEEKLY_ROUNDUP)
        )
        self.assertTrue(
            pipeline.source_supports_story(plan, SPACE_CADET_BILLBOARD)
        )

    def test_subdomains_of_one_publisher_do_not_count_as_independent(self):
        same_family = dict(SECOND_ARTICLE)
        same_family["publisher_domain"] = "lab.mit.edu"
        same_family["publisher_name"] = "MIT Laboratory News"
        same_family["url"] = "https://lab.mit.edu/2026/virtual-violin-model"
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, same_family])
        self.assertEqual(groups, [])

    def test_near_identical_syndicated_article_bodies_are_not_corroboration(self):
        copied = dict(SECOND_ARTICLE)
        copied["evidence_text"] = MIT_ARTICLE["evidence_text"]
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, copied])
        self.assertEqual(groups, [])

    def test_general_topic_overlap_does_not_join_unrelated_articles(self):
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, UNRELATED_ARTICLE])
        self.assertEqual(groups, [])

    def test_aggregator_links_and_short_excerpts_never_count_as_articles(self):
        aggregator = dict(SECOND_ARTICLE)
        aggregator["url"] = "https://news.google.com/rss/articles/example"
        short = dict(MIT_ARTICLE)
        short["evidence_text"] = "A short result snippet."
        self.assertEqual(
            pipeline.build_verified_story_groups([aggregator, short]),
            [],
        )

    def test_category_tag_archive_and_event_pages_are_not_article_pages(self):
        for url in (
            "https://soundtrackworld.com/category/news/",
            "https://example.com/tag/violin/",
            "https://example.com/archive/2026/",
            "https://example.com/events/world-soundtrack-awards/",
            "https://en.wikipedia.org/wiki/World_Soundtrack_Awards",
        ):
            with self.subTest(url=url):
                self.assertFalse(pipeline.is_direct_publisher_article(url))

    def test_publication_date_policy_prefers_fifty_hours_but_accepts_up_to_seven_days(self):
        as_of = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        cases = [
            (49, "preferred", True),
            (50, "preferred", True),
            (51, "acceptable", True),
            (120, "acceptable", True),
            (168, "acceptable", True),
            (169, "stale", False),
        ]
        for age, expected_status, expected_eligible in cases:
            with self.subTest(age_hours=age):
                record = {
                    "published_at_utc": (as_of - timedelta(hours=age)).isoformat(),
                }
                result = pipeline.article_freshness(record, as_of=as_of)
                self.assertEqual(result["freshness_status"], expected_status)
                self.assertEqual(result["freshness_eligible"], expected_eligible)

    def test_recent_but_undated_or_future_articles_do_not_qualify(self):
        as_of = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        undated = dict(MIT_ARTICLE)
        undated.pop("date", None)
        undated.pop("published_at_utc", None)
        future = dict(SECOND_ARTICLE)
        future["published_at_utc"] = (as_of + timedelta(hours=2)).isoformat()
        self.assertFalse(pipeline._story_article_eligibility(undated, as_of)[0])
        self.assertEqual(pipeline._story_article_eligibility(undated, as_of)[1], "publication_date_missing")
        self.assertFalse(pipeline._story_article_eligibility(future, as_of)[0])
        self.assertEqual(pipeline._story_article_eligibility(future, as_of)[1], "publication_date_is_in_the_future")

    def test_two_independent_articles_six_days_old_remain_eligible(self):
        as_of = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        older_first = dict(MIT_ARTICLE)
        older_second = dict(SECOND_ARTICLE)
        published = (as_of - timedelta(days=6)).isoformat()
        older_first["published_at_utc"] = published
        older_second["published_at_utc"] = published
        groups = pipeline.build_verified_story_groups([older_first, older_second], as_of=as_of)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["preferred_source_count"], 0)
        self.assertEqual(groups[0]["oldest_source_age_hours"], 144)

    def test_articles_older_than_seven_days_do_not_form_a_group(self):
        as_of = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        old_first = dict(MIT_ARTICLE)
        old_second = dict(SECOND_ARTICLE)
        published = (as_of - timedelta(days=7, hours=1)).isoformat()
        old_first["published_at_utc"] = published
        old_second["published_at_utc"] = published
        self.assertEqual(
            pipeline.build_verified_story_groups([old_first, old_second], as_of=as_of),
            [],
        )

    def test_article_metadata_extraction_reads_published_time_and_jsonld(self):
        html = (
            '<html><head><meta property="og:type" content="article">'
            '<meta property="article:published_time" content="2026-11-12T17:46:00Z">'
            '<meta property="og:title" content="A virtual violin model">'
            '</head><body><p>Article evidence.</p></body></html>'
        )
        meta = pipeline.extract_article_page_metadata(html)
        self.assertTrue(meta["is_article"])
        self.assertEqual(meta["published_at_utc"], "2026-11-12T17:46:00Z")
        self.assertEqual(meta["page_title"], "A virtual violin model")

        jsonld = (
            '<script type="application/ld+json">'
            '{"@type":"NewsArticle","headline":"A new violin discovery",'
            '"datePublished":"2026-11-13T08:00:00Z"}'
            '</script>'
        )
        structured = pipeline.extract_article_page_metadata(jsonld)
        self.assertTrue(structured["is_article"])
        self.assertEqual(structured["published_at_utc"], "2026-11-13T08:00:00Z")

    def test_source_first_expansion_finds_corroboration_before_planner_runs(self):
        lead = {
            "title": "MIT engineers develop a virtual violin model",
            "url": "https://news.google.com/rss/articles/seed",
            "publisher_domain": "news.mit.edu",
        }
        with tempfile.TemporaryDirectory() as folder:
            original_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "research_story_sources",
                    return_value=[MIT_ARTICLE, SECOND_ARTICLE],
                ) as targeted_search:
                    groups = pipeline.discover_source_first_story_groups(
                        [lead], max_seed_queries=1, max_phrases=3
                    )
                self.assertEqual(len(groups), 1)
                self.assertEqual(groups[0]["independent_publisher_count"], 2)
                self.assertEqual(targeted_search.call_count, 1)
                self.assertEqual(targeted_search.call_args.kwargs["max_phrases"], 3)
                diagnostics = Path(folder) / "story_candidates.json"
                self.assertTrue(diagnostics.is_file())
            finally:
                pipeline.WORK = original_work

    def test_source_first_expansion_prioritizes_fresh_music_seed_before_older_headlines(self):
        as_of = datetime(2026, 12, 8, 4, 30, tzinfo=timezone.utc)
        older_but_topical = {
            "title": "Music composition, harmony, orchestra, violin and symphony developments",
            "url": "https://archive.example.com/music/old-review",
            "publisher_domain": "archive.example.com",
            "published_at_utc": "2026-06-01T08:00:00Z",
        }
        recent = {
            "title": "New violin bow material study reveals acoustic changes",
            "url": "https://strings.example.com/research/violin-bow-material",
            "publisher_domain": "strings.example.com",
            "published_at_utc": "2026-12-07T08:00:00Z",
        }

        with tempfile.TemporaryDirectory() as folder:
            original_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with patch.object(
                    pipeline,
                    "research_story_sources",
                    return_value=[],
                ) as targeted_search:
                    pipeline.discover_source_first_story_groups(
                        [older_but_topical, recent],
                        max_seed_queries=1,
                        as_of=as_of,
                    )
                self.assertEqual(targeted_search.call_count, 1)
                self.assertEqual(
                    targeted_search.call_args.args[0]["topic"],
                    recent["title"],
                )
            finally:
                pipeline.WORK = original_work

    def test_evergreen_reference_group_accepts_one_old_verified_authoritative_page(self):
        topic = "violin bridge transfers string vibration to the soundboard"
        first = article(
            "How a violin bridge transfers string vibration",
            "news.mit.edu",
            "music/violin-bridge-vibration",
            (
                "A violin bridge transfers vibration from the strings to the soundboard. "
                "The bridge is a mechanical coupling that helps move string energy into the "
                "wooden body of the instrument. Its shape and position affect how the violin "
                "radiates sound into the surrounding air."
            ),
        )
        second = article(
            "The violin bridge and soundboard",
            "physicsworld.com",
            "acoustics/violin-bridge-soundboard",
            (
                "The violin bridge passes string vibration into the soundboard. "
                "This coupling allows the wooden body to vibrate and radiate acoustic energy. "
                "The bridge is fitted between the strings and the body of the instrument."
            ),
        )
        first["published_at_utc"] = "2014-05-01T08:00:00Z"
        second["published_at_utc"] = "2019-09-12T08:00:00Z"

        group = pipeline.build_evergreen_reference_story_group(
            topic,
            [first],
            as_of=datetime(2026, 12, 8, 4, 30, tzinfo=timezone.utc),
        )

        self.assertEqual(group["evidence_mode"], "evergreen_reference")
        self.assertEqual(group["independent_publisher_count"], 1)
        self.assertEqual(len(group["sources"]), 1)
        self.assertTrue(all(item["evergreen_reference_eligible"] for item in group["sources"]))
        self.assertTrue(all(item["article_page_verified"] for item in group["sources"]))

    def test_evergreen_quality_report_accepts_one_verified_authoritative_page(self):
        topic = "violin bridge transfers string vibration to the soundboard"
        first = article(
            "How a violin bridge transfers string vibration",
            "news.mit.edu",
            "music/violin-bridge-vibration",
            (
                "A violin bridge transfers vibration from the strings to the soundboard. "
                "The bridge couples the strings to the wooden body, which then radiates sound."
            ),
        )
        second = article(
            "The violin bridge and soundboard",
            "physicsworld.com",
            "acoustics/violin-bridge-soundboard",
            (
                "The violin bridge passes string vibration into the soundboard. "
                "The wooden body vibrates and radiates acoustic energy into the room."
            ),
        )
        first["published_at_utc"] = "2014-05-01T08:00:00Z"
        second["published_at_utc"] = "2019-09-12T08:00:00Z"
        plan = {
            "evidence_mode": "evergreen_reference",
            "narration_script": (
                "Why does this bridge matter? It transfers string vibration into the soundboard. "
                "The wooden body then radiates acoustic energy. That is how the violin projects sound."
            ),
            "narration_evidence": [
                {"sentence_number": 2, "sentence": "It transfers string vibration into the soundboard."},
                {"sentence_number": 3, "sentence": "The wooden body then radiates acoustic energy."},
                {"sentence_number": 4, "sentence": "That is how the violin projects sound."},
            ],
        }
        report = pipeline.build_story_quality_report(
            plan,
            [first],
            {"status": "passed"},
            as_of=datetime(2026, 12, 8, 4, 30, tzinfo=timezone.utc),
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["freshness"]["status"], "not_required_for_evergreen_reference")
        self.assertEqual(report["minimum_independent_publishers"], 1)

    def test_evergreen_source_selection_accepts_old_direct_articles_but_not_unverified_leads(self):
        topic = "violin bridge transfers string vibration to the soundboard"
        first = article(
            "How a violin bridge transfers string vibration",
            "news.mit.edu",
            "music/violin-bridge-vibration",
            (
                "A violin bridge transfers vibration from the strings to the soundboard. "
                "The bridge couples the strings to the wooden body, which then radiates sound."
            ),
        )
        second = article(
            "The violin bridge and soundboard",
            "physicsworld.com",
            "acoustics/violin-bridge-soundboard",
            (
                "The violin bridge passes string vibration into the soundboard. "
                "The wooden body vibrates and radiates acoustic energy into the room."
            ),
        )
        first["published_at_utc"] = "2014-05-01T08:00:00Z"
        second["published_at_utc"] = "2019-09-12T08:00:00Z"
        unverified = {
            "title": "A new violin bridge fact",
            "publisher_domain": "mit.edu",
            "url": "https://news.mit.edu/unverified/bridge",
            "article_page_verified": False,
            "evidence_text": "The violin bridge transfers string vibration to the soundboard.",
        }
        plan = {
            "topic": topic,
            "title": topic,
            "description": topic,
        }
        selected = pipeline.select_verified_story_sources(
            plan,
            [first, second, unverified],
            minimum_sources=2,
            evidence_mode="evergreen_reference",
        )
        self.assertEqual(len(selected), 2)
        self.assertEqual(
            {pipeline.publisher_family_domain(item["publisher_domain"]) for item in selected},
            {"mit.edu", "physicsworld.com"},
        )

    def test_curated_evergreen_seeds_have_two_independent_direct_reference_urls(self):
        for slot_id in ("music-secrets", "production-tech", "melody-stories"):
            seeds = pipeline.curated_evergreen_story_seeds(slot_id)
            self.assertTrue(seeds, slot_id)
            seed = seeds[0]
            self.assertEqual(seed["evidence_mode"], "evergreen_reference")
            self.assertGreaterEqual(len(seed["reference_urls"]), 2)
            families = {
                pipeline.publisher_family_domain(pipeline.urlparse(reference["url"]).netloc)
                for reference in seed["reference_urls"]
            }
            self.assertGreaterEqual(len(families), 2, slot_id)
            self.assertTrue(all(reference["url"].startswith("https://") for reference in seed["reference_urls"]))
            remaining = pipeline.curated_evergreen_story_seeds(slot_id, [seed["topic"]])
            self.assertTrue(remaining, "A different curated evergreen fallback must remain after this topic is used.")
            self.assertTrue(all(item["topic"] != seed["topic"] for item in remaining))

    def test_evergreen_seed_generator_returns_a_slot_bounded_original_concept(self):
        response = {
            "response": json.dumps({
                "story_type": "violin_physics",
                "topic": "Why a violin bridge transfers string vibration",
                "title": "The Violin Bridge's Hidden Job",
                "search_query": "violin bridge string vibration soundboard physics university research",
            })
        }
        with patch.object(pipeline, "ai", return_value=response) as model:
            seed = pipeline.generate_evergreen_story_seed(
                "music-secrets",
                ("violin_physics", "instrument_design"),
                recent_topics=["Violin string harmonics"],
            )
        self.assertEqual(seed["story_type"], "violin_physics")
        self.assertEqual(seed["evidence_mode"], "evergreen_reference")
        self.assertIn("violin bridge", seed["topic"].casefold())
        model.assert_called_once()

    def test_evergreen_seed_generator_rejects_news_like_generated_topics(self):
        response = {
            "response": json.dumps({
                "story_type": "music_technology",
                "topic": "The latest audio plugin launch",
                "title": "A new production tool",
                "search_query": "latest audio plugin launch today",
            })
        }
        with patch.object(pipeline, "ai", return_value=response):
            with self.assertRaisesRegex(
                pipeline.PipelineError,
                "time-sensitive news wording",
            ):
                pipeline.generate_evergreen_story_seed(
                    "production-tech",
                    ("music_production", "music_technology"),
                )

    def test_planner_cannot_select_a_story_group_that_was_not_supplied(self):
        groups = pipeline.build_verified_story_groups([MIT_ARTICLE, SECOND_ARTICLE])
        self.assertEqual(len(groups), 1)
        response = {
            "response": {
                "story_group_id": "STORY_NOT_ELIGIBLE",
                "sources": groups[0]["source_ids"],
            }
        }
        with patch.object(pipeline, "ai", return_value=response):
            with self.assertRaisesRegex(
                pipeline.PipelineError, "did not select an eligible source-first story_group_id"
            ):
                pipeline.make_plan(
                    [MIT_ARTICLE, SECOND_ARTICLE],
                    story_groups=groups,
                )


class EvergreenSingleAuthorityTests(unittest.TestCase):
    def _single_source_group(self):
        source = article(
            "University explainer: how a violin soundpost transfers vibration",
            "phys.unsw.edu.au",
            "jw/violintro.html",
            (
                "The soundpost sits inside the violin between the front and back plates. "
                "It transfers vibrations through the instrument structure. "
                "Its position influences the violin's acoustic response."
            ),
        )
        source["source_id"] = "SRC_EVERGREEN_ONLY"
        source["evergreen_reference_eligible"] = True
        source["evidence_mode"] = "evergreen_reference"
        group = {
            "group_id": "EVERGREEN_SINGLE_AUTHORITY",
            "topic_hint": "How a violin soundpost transfers vibration",
            "source_ids": ["SRC_EVERGREEN_ONLY"],
            "publisher_families": ["unsw.edu.au"],
            "independent_publisher_count": 1,
            "sources": [source],
        }
        return source, group

    def test_evergreen_planner_accepts_one_verified_authoritative_reference(self):
        source, group = self._single_source_group()
        with patch.object(
            pipeline,
            "ai",
            return_value={"response": json.dumps({"skip": True, "reason": "test reached planner"})},
        ) as model:
            with self.assertRaisesRegex(pipeline.PipelineError, "Editorial agent skipped"):
                pipeline.make_plan(
                    [source],
                    story_groups=[group],
                    evidence_mode="evergreen_reference",
                )
        model.assert_called_once()

    def test_current_news_planner_still_requires_two_independent_publishers(self):
        source, group = self._single_source_group()
        source["freshness_eligible"] = True
        with patch.object(pipeline, "ai") as model:
            with self.assertRaisesRegex(
                pipeline.PipelineError,
                "two independent readable direct publishers",
            ):
                pipeline.make_plan(
                    [source],
                    story_groups=[group],
                    evidence_mode="news",
                )
        model.assert_not_called()

    def test_single_source_can_resolve_only_in_evergreen_mode(self):
        _source, group = self._single_source_group()
        plan = {"sources": ["SRC_EVERGREEN_ONLY"]}
        groups = {group["group_id"]: group}
        self.assertEqual(
            pipeline._resolve_selected_story_group_id(plan, groups, minimum_sources=1),
            group["group_id"],
        )
        self.assertEqual(pipeline._resolve_selected_story_group_id(plan, groups), "")


if __name__ == "__main__":
    unittest.main()
