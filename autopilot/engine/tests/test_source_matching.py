"""Regression tests for robust source ID and URL resolution."""
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as pipeline


def _select_verified_test_sources(plan, sources, **kwargs):
    """Mark synthetic articles as verified and evaluate them against a fixed test date."""
    for item in sources:
        if isinstance(item, dict):
            item.setdefault("article_page_verified", True)
            item.setdefault("article_page_kind", "article_metadata")
            item.setdefault("published_at_utc", "2026-11-14T12:00:00Z")
    # Source freshness tests must not change outcome as the real calendar advances.
    kwargs.setdefault("as_of", pipeline.datetime(2026, 11, 14, 12, tzinfo=pipeline.timezone.utc))
    return pipeline.select_verified_story_sources(plan, sources, **kwargs)


class PlannerSourceMatchingTests(unittest.TestCase):
    def setUp(self):
        pipeline.reset_gdelt_rate_limit_state()
        self.items = [
            {
                "title": "MIT engineers' virtual violin produces realistic sounds",
                "summary": "Researchers developed a virtual violin with realistic sound.",
                "evidence_text": "MIT News explains how engineers developed the virtual violin and tested its realistic sound. The article describes the research team and its findings in detail.",
                "publisher_name": "MIT News",
                "publisher_domain": "news.mit.edu",
                "url": "https://news.mit.edu/2026/virtual-violin",
                "article_page_verified": True,
                "article_page_kind": "article_metadata",
                "published_at_utc": "2026-11-14T12:00:00Z",
                "source": "MIT News",
            },
            {
                "title": "A new concert season begins in the city",
                "summary": "A local orchestra announced its concert schedule.",
                "evidence_text": "City Arts reviewed a virtual violin performance and reported how the instrument produced a realistic sound. The article explains the concert context and the instrument's role in the programme.",
                "publisher_name": "City Arts",
                "publisher_domain": "arts.example",
                "url": "https://arts.example/concert-season",
                "article_page_verified": True,
                "article_page_kind": "article_metadata",
                "published_at_utc": "2026-11-14T12:00:00Z",
                "source": "City Arts",
            },
        ]
        self.compact = pipeline.planner_research_items(self.items)

    def test_all_researched_topics_uses_only_ready_plans_and_ready_story_groups(self):
        with tempfile.TemporaryDirectory() as folder:
            repository_root = Path(folder)
            fake_run = repository_root / "autopilot" / "engine" / "run.py"
            fake_run.parent.mkdir(parents=True)
            fake_run.write_text("# test module path", encoding="utf-8")

            batch_root = repository_root / ".autopilot" / "daily-batches"
            batch_root.mkdir(parents=True)
            (batch_root / "2026-12-08.json").write_text(json.dumps({
                "plans": [
                    {
                        "slot_status": "ready",
                        "topic": "Ready plan topic",
                        "core_claim": "A ready story claim",
                    },
                    {
                        "slot_status": "blocked",
                        "topic": "Blocked plan topic",
                        "core_claim": "A failed story claim",
                    },
                ],
            }), encoding="utf-8")

            history_root = repository_root / ".autopilot" / "research-history"
            history_root.mkdir(parents=True)
            (history_root / "2026-12-08.json").write_text(json.dumps({
                "story_groups": [
                    {
                        "group_id": "READY_GROUP",
                        "topic_hint": "A ready research group",
                        "sources": [{"title": "A source used by a ready group"}],
                    },
                    {
                        "group_id": "FAILED_GROUP",
                        "topic_hint": "A failed research group",
                        "sources": [{"title": "A source found for a failed group"}],
                    },
                ],
                "slots": [
                    {"slot_id": "music-secrets", "status": "ready", "source_group_id": "READY_GROUP"},
                    {"slot_id": "production-tech", "status": "blocked", "source_group_id": "FAILED_GROUP"},
                ],
                "research_items": [{"title": "An unselected research lead"}],
            }), encoding="utf-8")

            with patch.object(pipeline, "__file__", str(fake_run)):
                topics = pipeline.all_researched_topics()

        self.assertIn("Ready plan topic", topics)
        self.assertIn("A ready story claim", topics)
        self.assertIn("A ready research group", topics)
        self.assertIn("A source used by a ready group", topics)
        self.assertNotIn("Blocked plan topic", topics)
        self.assertNotIn("A failed story claim", topics)
        self.assertNotIn("A failed research group", topics)
        self.assertNotIn("A source found for a failed group", topics)
        self.assertNotIn("An unselected research lead", topics)

    def test_planner_assigns_stable_source_ids(self):
        self.assertTrue(all(item["source_id"].startswith("SRC_") for item in self.compact))
        initial = {item["url"]: item["source_id"] for item in self.compact}
        reversed_results = {
            item["url"]: item["source_id"]
            for item in pipeline.planner_research_items(list(reversed(self.items)))
        }
        self.assertEqual(initial, reversed_results)

    def test_source_id_resolves_to_original_research_url(self):
        plan = {
            "topic": "A virtual violin with realistic sound",
            "title": "The virtual violin",
            "hook": "Can a virtual violin sound real?",
            "sources": [self.compact[0]["source_id"]],
        }
        selected = pipeline.resolve_plan_sources(plan, self.compact)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["url"], self.items[0]["url"])

    def test_publisher_name_resolves_without_rewriting_url(self):
        plan = {
            "topic": "A virtual violin with realistic sound",
            "title": "The virtual violin",
            "hook": "Can a virtual violin sound real?",
            "sources": ["MIT News"],
        }
        selected = pipeline.resolve_plan_sources(plan, self.compact)
        self.assertEqual([item["url"] for item in selected], [self.items[0]["url"]])

    def test_topic_fallback_uses_closest_supplied_headline(self):
        plan = {
            "topic": "A virtual violin produces realistic sound",
            "title": "How engineers recreated a violin virtually",
            "hook": "Can a virtual violin sound real?",
            "narration_script": "Engineers developed a virtual violin with realistic sound.",
            "sources": ["https://mit.edu/a-made-up-article"],
        }
        selected = pipeline.resolve_plan_sources(plan, self.compact)
        self.assertEqual([item["url"] for item in selected], [self.items[0]["url"]])

    def test_url_normalization_ignores_tracking_query_and_www(self):
        self.assertEqual(
            pipeline.source_key("https://www.example.com/article?utm_source=feed#top"),
            pipeline.source_key("https://example.com/article?oc=5"),
        )

    def test_verified_story_sources_require_two_independent_direct_publishers(self):
        plan = {
            "topic": "A virtual violin with realistic sound",
            "title": "The virtual violin",
            "hook": "Can a virtual violin sound real?",
            "sources": [],
        }
        selected = _select_verified_test_sources(plan, self.items, minimum_sources=2)
        self.assertEqual(len(selected), 2)
        self.assertEqual(
            {item["publisher_domain"] for item in selected},
            {"news.mit.edu", "arts.example"},
        )
        self.assertTrue(all(pipeline.is_direct_publisher_article(item) for item in selected))

    def test_verified_story_sources_fail_closed_when_only_one_publisher_exists(self):
        plan = {
            "topic": "A virtual violin with realistic sound",
            "title": "The virtual violin",
            "hook": "Can a virtual violin sound real?",
            "sources": [],
        }
        with self.assertRaisesRegex(pipeline.PipelineError, "at least 2 independent publishers"):
            _select_verified_test_sources(plan, self.items[:1], minimum_sources=2)

    def test_story_search_includes_relevant_seed_headline_variants(self):
        plan = {
            "topic": "MIT Virtual Violin Technology",
            "title": "The Digital Soul of the Violin",
            "hook": "Can a computer mimic a violin?",
        }
        phrases = pipeline.story_search_phrases(plan, self.items)
        self.assertIn("MIT engineers' virtual violin produces realistic sounds", phrases)
        self.assertIn("mit virtual violin technology digital soul", phrases)
        self.assertNotIn("A new concert season begins in the city", phrases)

    def test_bing_news_rss_record_preserves_publisher_and_article_url(self):
        item = ET.fromstring(
            "<item>"
            "<title>MIT virtual violin produces realistic sounds - MIT News</title>"
            "<link>https://news.mit.edu/2026/virtual-violin</link>"
            "<pubDate>Wed, 14 Nov 2026 10:00:00 GMT</pubDate>"
            '<source url="https://news.mit.edu">MIT News</source>'
            "</item>"
        )
        record = pipeline.bing_news_item_record(item)
        self.assertEqual(record["title"], "MIT virtual violin produces realistic sounds")
        self.assertEqual(record["publisher_name"], "MIT News")
        self.assertEqual(record["publisher_domain"], "news.mit.edu")
        self.assertEqual(record["url"], "https://news.mit.edu/2026/virtual-violin")
        self.assertEqual(record["summary"], "")
        self.assertEqual(record["link_type"], "discovery_lead")

    def test_gdelt_429_pauses_the_entire_batch_but_rss_searches_continue(self):
        empty_rss = b"<rss><channel></channel></rss>"
        gdelt_calls = []
        rss_calls = []

        class FakeResponse:
            def __init__(self, content=b"", status_code=200):
                self.content = content
                self.text = content.decode("utf-8", errors="replace")
                self.status_code = status_code

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise pipeline.requests.HTTPError(
                        f"HTTP {self.status_code}", response=self
                    )

            def json(self):
                return {"articles": []}

        def fake_get(url, *args, **kwargs):
            if "api.gdeltproject.org" in url:
                gdelt_calls.append(url)
                return FakeResponse(status_code=429)
            if "news.google.com" in url or "bing.com/news/search" in url:
                rss_calls.append(url)
                return FakeResponse(content=empty_rss)
            if "html.duckduckgo.com" in url:
                return FakeResponse(content=b"<html><body></body></html>")
            raise AssertionError("Unexpected research URL: " + str(url))

        original_work = pipeline.WORK
        with tempfile.TemporaryDirectory() as folder:
            try:
                pipeline.WORK = Path(folder)
                pipeline.reset_gdelt_rate_limit_state()
                with (
                    patch.object(pipeline.http, "get", side_effect=fake_get),
                    patch.object(
                        pipeline,
                        "duckduckgo_search_records",
                        return_value=[{
                            "title": "A violin acoustics research lead",
                            "url": "https://publisher.example/violin-acoustics",
                            "publisher_domain": "publisher.example",
                            "source_feed": "DuckDuckGo broad publisher discovery",
                            "link_type": "discovery_lead",
                        }],
                    ),
                    patch.object(pipeline, "enrich_source_evidence", side_effect=lambda items: items),
                    patch.object(pipeline, "story_search_phrases", return_value=["violin acoustics"]),
                ):
                    pipeline.research()
                    pipeline.research_story_sources(
                        {"topic": "violin acoustics", "title": "Violin acoustics"},
                        [],
                        max_phrases=1,
                    )
                    pipeline.research_story_sources(
                        {"topic": "soundpost vibration", "title": "The violin soundpost"},
                        [],
                        max_phrases=1,
                    )
            finally:
                pipeline.WORK = original_work
                pipeline.reset_gdelt_rate_limit_state()

        self.assertEqual(len(gdelt_calls), 1)
        self.assertGreater(len(rss_calls), 15)

    def test_research_continues_on_rss_after_first_gdelt_429(self):
        bing_xml = (
            b"<rss><channel><item>"
            b"<title>MIT virtual violin produces realistic sounds - MIT News</title>"
            b"<link>https://news.mit.edu/2026/virtual-violin</link>"
            b"<pubDate>Wed, 14 Nov 2026 10:00:00 GMT</pubDate>"
            b'<source url="https://news.mit.edu">MIT News</source>'
            b"</item></channel></rss>"
        )
        empty_rss = b"<rss><channel></channel></rss>"

        class FakeResponse:
            def __init__(self, content=b"", status_code=200):
                self.content = content
                self.text = content.decode("utf-8", errors="replace")
                self.status_code = status_code

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise pipeline.requests.HTTPError(
                        f"HTTP {self.status_code}", response=self
                    )

            def json(self):
                return {"articles": []}

        gdelt_calls = []
        bing_calls = []

        def fake_get(url, *args, **kwargs):
            if "api.gdeltproject.org" in url:
                gdelt_calls.append(url)
                return FakeResponse(status_code=429)
            if "news.google.com" in url:
                return FakeResponse(content=empty_rss)
            if "bing.com/news/search" in url:
                bing_calls.append(url)
                return FakeResponse(content=bing_xml)
            if "html.duckduckgo.com" in url:
                return FakeResponse(content=empty_rss)
            raise AssertionError("Unexpected story research URL: " + str(url))

        with tempfile.TemporaryDirectory() as folder:
            original_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with (
                    patch.object(pipeline, "story_search_phrases", return_value=["virtual violin", "MIT violin"]),
                    patch.object(pipeline.http, "get", side_effect=fake_get),
                    patch.object(pipeline, "enrich_source_evidence", side_effect=lambda items: items),
                ):
                    result = pipeline.research_story_sources(
                        {"topic": "MIT virtual violin", "title": "Digital violin"},
                        self.items[:1],
                    )
            finally:
                pipeline.WORK = original_work

        self.assertEqual(len(gdelt_calls), 1, "GDELT should pause after its first 429")
        self.assertEqual(len(bing_calls), 2, "Bing RSS should be attempted for each broad query")
        self.assertTrue(any(
            item.get("source_feed") == "Bing News story search"
            and item.get("url") == "https://news.mit.edu/2026/virtual-violin"
            for item in result
        ))

    def test_news_aggregator_urls_never_count_as_publisher_articles(self):
        for url in (
            "https://www.bing.com/news/apiclick.aspx?ref=feed",
            "https://www.msn.com/en-us/news/science/story",
            "https://news.google.com/rss/articles/example",
            "https://duckduckgo.com/?q=violin",
        ):
            with self.subTest(url=url):
                self.assertFalse(pipeline.is_direct_publisher_article(url))

    def test_bing_namespaced_source_metadata_preserves_publisher_domain(self):
        item = ET.fromstring(
            '<item xmlns:News="https://schemas.microsoft.com/News/2010/10">'
            "<title>MIT virtual violin produces realistic sounds - MIT News</title>"
            "<link>https://www.bing.com/news/apiclick.aspx?ref=feed</link>"
            "<pubDate>Sat, 14 Nov 2026 10:00:00 GMT</pubDate>"
            '<News:Source Url="https://news.mit.edu">MIT News</News:Source>'
            "</item>"
        )
        record = pipeline.bing_news_item_record(item)
        self.assertEqual(record["publisher_name"], "MIT News")
        self.assertEqual(record["publisher_home"], "https://news.mit.edu")
        self.assertEqual(record["publisher_domain"], "news.mit.edu")
        self.assertTrue(record["url"].startswith("https://www.bing.com/"))
        self.assertEqual(record["link_type"], "discovery_lead")
        self.assertFalse(pipeline.is_direct_publisher_article(record))

    def test_google_news_decode_preserves_publisher_page_identity_diagnostics(self):
        google_url = "https://news.google.com/rss/articles/TEST_ARTICLE_ID"
        publisher_url = "https://news.example.org/music/article"
        wrapper = type("WrapperResponse", (), {
            "url": google_url,
            "status_code": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "text": "<html><body>Google News article wrapper</body></html>",
        })()
        publisher = type("PublisherResponse", (), {
            "url": publisher_url,
            "status_code": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "text": (
                "<html><head><title>Music home</title></head><body>"
                "<h1>Music home</h1>"
                "<p>This readable page is a general music landing page and does not contain "
                "the requested article about the sampling theorem or its expected subject.</p>"
                "</body></html>"
            ),
        })()

        with patch.object(pipeline, "_google_news_article_id", return_value=True), \
             patch.object(pipeline, "google_news_decode_allowlist", return_value={google_url}), \
             patch.object(pipeline, "resolve_google_news_article_url", return_value=publisher_url), \
             patch.object(
                 pipeline.requests,
                 "get",
                 side_effect=lambda url, **kwargs: wrapper if url == google_url else publisher,
             ):
            result = pipeline.enrich_source_evidence([{
                "title": "Section 2.3: Sampling Theory",
                "url": google_url,
                "publisher_domain": "news.example.org",
                "source_feed": "Google News story search",
                "link_type": "discovery_lead",
            }])

        self.assertEqual(result[0]["publisher_resolution_status"], "article_page_identity_mismatch")
        self.assertIn("Section 2.3: Sampling Theory", result[0]["publisher_resolution_error"])
        self.assertIn("Music home", result[0]["publisher_resolution_error"])
        self.assertFalse(result[0]["article_page_verified"])

    def test_bing_interstitial_is_replaced_only_after_publisher_article_fetch(self):
        article_url = "https://news.mit.edu/2026/virtual-violin"
        aggregator_html = (
            '<html><head><link rel="canonical" href="' + article_url +
            '"></head><body><p>This is only a search results page and not article evidence.</p></body></html>'
        )
        article_text = (
            "MIT engineers describe a computational virtual violin and explain how "
            "the model reproduces the resonance and timbre of acoustic instruments. "
            "The article outlines the research approach, the instrument's sound model, "
            "and the technical details that distinguish the work from a simple recording."
        )
        article_html = (
            '<html><head><meta property="og:type" content="article">'
            '<meta property="article:published_time" content="2026-11-14T10:00:00Z">'
            '<meta property="og:title" content="MIT virtual violin"></head>'
            "<body><p>" + article_text + "</p></body></html>"
        )

        class FakeResponse:
            def __init__(self, url, body):
                self.url = url
                self.status_code = 200
                self.headers = {"Content-Type": "text/html; charset=utf-8"}
                self.text = body

        responses = {
            "https://www.bing.com/news/apiclick.aspx?ref=feed": FakeResponse(
                "https://www.bing.com/news/apiclick.aspx?ref=feed", aggregator_html
            ),
            article_url: FakeResponse(article_url, article_html),
        }

        with patch.object(pipeline.requests, "get", side_effect=lambda url, **kwargs: responses[url]):
            result = pipeline.enrich_source_evidence([{
                "title": "MIT virtual violin",
                "url": "https://www.bing.com/news/apiclick.aspx?ref=feed",
                "publisher_name": "MIT News",
                "publisher_domain": "news.mit.edu",
                "source_feed": "Bing News story search",
                "link_type": "discovery_lead",
            }])

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["url"], article_url)
        self.assertEqual(result[0]["publisher_domain"], "news.mit.edu")
        self.assertEqual(result[0]["link_type"], "publisher_article")
        self.assertGreaterEqual(len(result[0]["evidence_text"]), 90)

    def test_direct_publisher_fetch_retries_one_transient_503_before_verifying(self):
        article_url = "https://example.edu/music/sampling-theory"
        article_text = (
            "Sampling theory explains how often a continuous signal must be measured "
            "to represent its highest frequency. The sampling rate must exceed twice "
            "the highest frequency contained in the original signal. This relationship "
            "sets the frequency range that a digital audio recording can preserve."
        )
        article_html = (
            "<html><head><title>Sampling Theory</title>"
            '<meta property="og:type" content="article"></head><body>'
            "<h1>Sampling Theory</h1><p>" + article_text + "</p></body></html>"
        )

        class FakeResponse:
            def __init__(self, status_code, body, content_type):
                self.url = article_url
                self.status_code = status_code
                self.headers = {"Content-Type": content_type}
                self.text = body

        temporary = FakeResponse(503, "Temporarily unavailable", "text/plain")
        recovered = FakeResponse(200, article_html, "text/html; charset=utf-8")
        with (
            patch.object(pipeline.requests, "get", side_effect=[temporary, recovered]) as get,
            patch.object(pipeline.time, "sleep") as sleep,
        ):
            result = pipeline.enrich_source_evidence([{
                "title": "Sampling Theory",
                "url": article_url,
                "publisher_domain": "example.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])

        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(0.75)
        self.assertTrue(result[0]["article_page_verified"])
        self.assertIn("highest frequency", result[0]["evidence_text"])

    def test_direct_publisher_fetch_does_not_retry_permanent_404(self):
        article_url = "https://example.edu/music/missing-page"

        class FakeResponse:
            url = article_url
            status_code = 404
            headers = {"Content-Type": "text/plain"}
            text = "Not found"

        with (
            patch.object(pipeline.requests, "get", return_value=FakeResponse()) as get,
            patch.object(pipeline.time, "sleep") as sleep,
        ):
            result = pipeline.enrich_source_evidence([{
                "title": "Missing article",
                "url": article_url,
                "publisher_domain": "example.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])

        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()
        self.assertFalse(result[0]["article_page_verified"])

    def test_curated_course_page_can_be_verified_by_a_matching_visible_section_heading(self):
        article_url = "https://sites.music.columbia.edu/cmc/MusicAndComputers/chapter2/02_03.php"
        article_title = "Section 2.3: Sampling Theory"
        article_text = (
            "The Nyquist sampling theorem explains how often a continuous waveform must be sampled "
            "to represent its highest frequency. The sampling rate must be at least twice the highest "
            "frequency contained in the signal, and this relationship determines the frequency range "
            "that can be represented in a digital audio recording."
        )
        article_html = (
            "<html><head><title>Music and Computers</title></head><body>"
            "<h1>Chapter 2: The Digital Representation of Sound</h1>"
            "<h2>Section 2.3: Sampling Theory</h2>"
            "<p>" + article_text + "</p></body></html>"
        )

        class FakeResponse:
            url = article_url
            status_code = 200
            headers = {"Content-Type": "text/html; charset=utf-8"}
            text = article_html

        with patch.object(pipeline.requests, "get", return_value=FakeResponse()):
            result = pipeline.enrich_source_evidence([{
                "title": article_title,
                "url": article_url,
                "publisher_domain": "sites.music.columbia.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])

        self.assertTrue(result[0]["article_page_verified"])
        self.assertEqual(result[0]["article_page_kind"], "article_title_matched")
        self.assertIn("Nyquist sampling theorem", result[0]["evidence_text"])

    def test_curated_melody_course_page_matches_its_visible_section_heading(self):
        article_url = "https://fundamentalsofmusictheory.umasscreate.net/unit-14/"
        article_text = (
            "Melody is a succession of pitches. Each pitch can repeat, move by step, or skip to another pitch. "
            "Melodic contour describes the rise, fall, and changes of direction across a musical phrase. "
            "These patterns help describe and recognize musical ideas."
        )
        article_html = (
            "<html><head><title>Fundamentals of Theory (An Introduction)</title></head><body>"
            "<h1>Fundamentals of Theory (An Introduction)</h1>"
            "<h2>Melody</h2><h3>Melodic Motion</h3>"
            "<p>" + article_text + "</p></body></html>"
        )

        class FakeResponse:
            url = article_url
            status_code = 200
            headers = {"Content-Type": "text/html; charset=utf-8"}
            text = article_html

        with patch.object(pipeline.requests, "get", return_value=FakeResponse()):
            result = pipeline.enrich_source_evidence([{
                "title": "Melodic Motion",
                "url": article_url,
                "publisher_domain": "fundamentalsofmusictheory.umasscreate.net",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])

        self.assertTrue(result[0]["article_page_verified"])
        self.assertEqual(result[0]["article_page_kind"], "article_title_matched")
        self.assertIn("Melodic contour", result[0]["evidence_text"])

    def test_article_evidence_keeps_intro_div_and_body_beyond_old_excerpt_limit(self):
        article_url = "https://www.phys.unsw.edu.au/jw/violintro.html"
        intro = (
            "A vibrating string can produce rich harmonics. However, a string on its own "
            "makes little sound, while the violin bridge and body transmit vibrational "
            "energy into the surrounding air."
        )
        body_paragraphs = "".join(
            "<p>Article section " + str(index) + ": " +
            (
                "The violin body helps transfer vibrational energy from the bridge "
                "into the air around the instrument. This explanation describes "
                "the acoustic role of the instrument's body and its resonances. "
            ) * 3 +
            "</p>"
            for index in range(1, 18)
        )
        final_marker = (
            "FINAL_ARTICLE_EVIDENCE_MARKER: The last section explains how the violin's "
            "body converts energy supplied by the bow into sound more efficiently."
        )
        article_html = (
            "<html><head>"
            '<meta property="og:type" content="article">'
            '<meta property="og:title" content="How does a violin work?">'
            "</head><body>"
            "<header><p>HEADER_ONLY_MARKER: site navigation and masthead text.</p></header>"
            "<nav><p>NAVIGATION_ONLY_MARKER: unrelated site links and sections.</p></nav>"
            "<main><h1>How does a violin work?</h1>"
            '<div class="intro">' + intro + "</div>"
            "<section>" + body_paragraphs + "<p>" + final_marker + "</p></section>"
            "</main>"
            "<footer><p>FOOTER_ONLY_MARKER: contact and unrelated site links.</p></footer>"
            "</body></html>"
        )

        class FakeResponse:
            url = article_url
            status_code = 200
            headers = {"Content-Type": "text/html; charset=utf-8"}
            text = article_html

        with patch.object(pipeline.requests, "get", return_value=FakeResponse()):
            result = pipeline.enrich_source_evidence([{
                "title": "How does a violin work?",
                "url": article_url,
                "publisher_domain": "www.phys.unsw.edu.au",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])

        self.assertTrue(result[0]["article_page_verified"])
        evidence = result[0]["evidence_text"]
        self.assertIn("string on its own makes little sound", evidence)
        self.assertIn("FINAL_ARTICLE_EVIDENCE_MARKER", evidence)
        self.assertGreater(len(evidence), 2200)
        self.assertNotIn("HEADER_ONLY_MARKER", evidence)
        self.assertNotIn("NAVIGATION_ONLY_MARKER", evidence)
        self.assertNotIn("FOOTER_ONLY_MARKER", evidence)

    def test_evergreen_reference_failure_reports_per_source_rejection_reason(self):
        item = {
            "title": "Section 2.3: Sampling Theory",
            "url": "https://example.edu/course/chapter2/section-2-3",
            "publisher_domain": "example.edu",
            "source_feed": "curated evergreen reference",
            "link_type": "discovery_lead",
            "article_page_verified": False,
            "article_page_kind": "non_article_or_unverified_page",
            "publisher_resolution_status": "article_page_identity_mismatch",
            "publisher_resolution_error": (
                "Page identity did not match supplied title 'Section 2.3: Sampling Theory'; "
                "visible headings=['Course Overview']"
            ),
        }

        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "at least one direct, readable authoritative reference page",
        ) as raised:
            pipeline.build_evergreen_reference_story_group(
                "How digital audio sampling represents frequency",
                [item],
            )

        self.assertIn("Section 2.3: Sampling Theory", str(raised.exception))
        self.assertIn("not_an_article_specific_publisher_page", str(raised.exception))
        self.assertIn("Course Overview", str(raised.exception))

    def test_unrelated_visible_heading_does_not_verify_a_curated_page(self):
        article_url = "https://sites.music.columbia.edu/cmc/MusicAndComputers/chapter2/02_03.php"
        html = (
            "<html><head><title>Music and Computers</title></head><body>"
            "<h1>General Music Resources</h1><h2>Course Overview</h2>"
            "<p>General course information and navigation for students taking a music class. "
            "This page introduces the course structure, the instructor, and the learning resources.</p>"
            "</body></html>"
        )
        metadata = pipeline.extract_article_page_metadata(html)
        self.assertFalse(pipeline._article_page_verified(
            {"title": "Section 2.3: Sampling Theory"},
            article_url,
            html,
            metadata,
        ))

    def test_publisher_fetch_failure_and_identity_mismatch_include_diagnostics(self):
        failed_response = type("FailedResponse", (), {
            "url": "https://example.edu/course/sampling",
            "status_code": 503,
            "headers": {"Content-Type": "text/plain"},
            "text": "Temporarily unavailable",
        })()
        with patch.object(pipeline.requests, "get", return_value=failed_response):
            failed = pipeline.enrich_source_evidence([{
                "title": "Section 2.3: Sampling Theory",
                "url": "https://example.edu/course/sampling",
                "publisher_domain": "example.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])[0]

        self.assertFalse(failed["article_page_verified"])
        self.assertEqual(failed["publisher_resolution_status"], "publisher_response_not_html")
        self.assertIn("HTTP 503", failed["publisher_resolution_error"])

        mismatch_url = "https://example.edu/course/chapter2/section-2-3"
        mismatch_html = (
            "<html><head><title>Music Course Resources</title></head><body>"
            "<h1>General Music Resources</h1><h2>Course Overview</h2>"
            "<p>This page contains general course navigation, contact information, "
            "class resources, and learning materials for enrolled students.</p></body></html>"
        )
        mismatch_response = type("MismatchResponse", (), {
            "url": mismatch_url,
            "status_code": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "text": mismatch_html,
        })()
        with patch.object(pipeline.requests, "get", return_value=mismatch_response):
            mismatch = pipeline.enrich_source_evidence([{
                "title": "Section 2.3: Sampling Theory",
                "url": mismatch_url,
                "publisher_domain": "example.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "discovery_lead",
            }])[0]

        self.assertFalse(mismatch["article_page_verified"])
        self.assertEqual(mismatch["publisher_resolution_status"], "article_page_identity_mismatch")
        self.assertIn("Section 2.3: Sampling Theory", mismatch["publisher_resolution_error"])
        self.assertIn("Course Overview", mismatch["publisher_resolution_error"])

    def test_bing_interstitial_without_publisher_target_remains_discovery_only(self):
        class FakeResponse:
            def __init__(self):
                self.url = "https://www.bing.com/news/apiclick.aspx?ref=feed"
                self.status_code = 200
                self.headers = {"Content-Type": "text/html; charset=utf-8"}
                self.text = "<html><body><p>Search results page only, not publisher evidence.</p></body></html>"

        with patch.object(pipeline.requests, "get", return_value=FakeResponse()):
            result = pipeline.enrich_source_evidence([{
                "title": "A news headline",
                "url": "https://www.bing.com/news/apiclick.aspx?ref=feed",
                "publisher_name": "Unknown publisher",
                "publisher_domain": "",
                "source_feed": "Bing News story search",
                "link_type": "discovery_lead",
            }])

        self.assertEqual(result[0]["link_type"], "discovery_lead")
        self.assertNotIn("publisher_url", result[0])
        self.assertNotIn("evidence_text", result[0])
        self.assertFalse(pipeline.is_direct_publisher_article(result[0]))

    def test_duckduckgo_search_extracts_final_publisher_urls_from_redirects(self):
        page = (
            '<html><body>'
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fspaceandsky.com%2Froman-space-telescope-instruments-aligned-commissioning%2F">'
            '<span>Roman telescope instruments now line up</span></a>'
            '<a data-testid="result-title-a" href="https://orbital-wire.com/astronomy-astrophysics/roman-space-telescope-completes-instrument-alignment/">'
            'Roman Space Telescope completes instrument alignment</a>'
            '</body></html>'
        )
        records = pipeline.duckduckgo_search_records(page)
        self.assertEqual(len(records), 2)
        self.assertEqual(
            records[0]["url"],
            "https://spaceandsky.com/roman-space-telescope-instruments-aligned-commissioning/",
        )
        self.assertEqual(records[0]["publisher_domain"], "spaceandsky.com")
        self.assertEqual(records[1]["publisher_domain"], "orbital-wire.com")
        self.assertTrue(all(item["link_type"] == "discovery_lead" for item in records))
        self.assertTrue(all(pipeline.is_direct_publisher_article(item) for item in records))

    def test_direct_link_search_results_can_supply_two_readable_publishers(self):
        space_url = "https://spaceandsky.com/roman-space-telescope-instruments-aligned-commissioning/"
        orbital_url = "https://orbital-wire.com/astronomy-astrophysics/roman-space-telescope-completes-instrument-alignment/"
        search_html = (
            '<html><body>'
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fspaceandsky.com%2Froman-space-telescope-instruments-aligned-commissioning%2F">'
            'Roman telescope instruments now line up to a hair’s breadth</a>'
            '<a class="result__a" href="https://orbital-wire.com/astronomy-astrophysics/roman-space-telescope-completes-instrument-alignment/">'
            'Roman Space Telescope completes key instrument alignment</a>'
            '</body></html>'
        )
        empty_rss = b"<rss><channel></channel></rss>"

        class FakeResponse:
            def __init__(self, url="", text="", content=b"", status_code=200):
                self.url = url
                self.text = text
                self.content = content or text.encode("utf-8")
                self.status_code = status_code
                self.headers = {"Content-Type": "text/html; charset=utf-8"}

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise pipeline.requests.HTTPError(
                        f"HTTP {self.status_code}", response=self
                    )

            def json(self):
                return {"articles": []}

        def fake_search_get(url, *args, **kwargs):
            if "api.gdeltproject.org" in url:
                return FakeResponse(url, status_code=429)
            if "news.google.com" in url or "bing.com/news/search" in url:
                return FakeResponse(url, content=empty_rss)
            if "html.duckduckgo.com" in url:
                return FakeResponse(url, text=search_html)
            raise AssertionError("Unexpected discovery provider: " + str(url))

        article_paragraphs = {
            space_url: (
                "NASA’s Nancy Grace Roman Space Telescope has finished aligning its instruments in space. "
                "Engineers compared observed star positions with expected positions, then updated the telescope’s internal map. "
                "The Wide Field Instrument guides the telescope while the Coronagraph searches nearby stars."
            ),
            orbital_url: (
                "NASA’s Nancy Grace Roman Space Telescope completed instrument alignment work on November 13, 2026. "
                "The Wide Field Instrument’s detectors work together when Roman locks onto guide stars. "
                "The observatory’s instruments are now prepared for the next commissioning tests."
            ),
        }

        def fake_article_get(url, **kwargs):
            article_title = (
                "Roman telescope instruments now line up to a hair’s breadth"
                if url == space_url else
                "Roman Space Telescope completes key instrument alignment"
            )
            body = (
                '<html><head><meta property="og:type" content="article">'
                '<meta property="article:published_time" content="2026-11-13T10:00:00Z">'
                '<meta property="og:title" content="' + article_title + '"></head>'
                "<body><p>" + article_paragraphs[url] + "</p></body></html>"
            )
            return FakeResponse(url, text=body)

        with tempfile.TemporaryDirectory() as folder:
            original_work = pipeline.WORK
            try:
                pipeline.WORK = Path(folder)
                with (
                    patch.object(pipeline, "story_search_phrases", return_value=["roman telescope instruments aligned"]),
                    patch.object(pipeline.http, "get", side_effect=fake_search_get),
                    patch.object(pipeline.requests, "get", side_effect=fake_article_get),
                ):
                    research = pipeline.research_story_sources(
                        {
                            "topic": "NASA Roman Space Telescope instrument alignment",
                            "title": "Roman Telescope Instruments Aligned",
                            "hook": "How do space instruments align?",
                        },
                        [],
                    )

                selected = _select_verified_test_sources(
                    {
                        "topic": "NASA Roman Space Telescope instrument alignment",
                        "title": "Roman Telescope Instruments Aligned",
                        "hook": "How do space instruments align?",
                    },
                    research,
                    minimum_sources=2,
                )
            finally:
                pipeline.WORK = original_work

        self.assertEqual(
            {item["publisher_domain"] for item in selected},
            {"spaceandsky.com", "orbital-wire.com"},
        )
        self.assertTrue(all(len(item["evidence_text"]) >= 90 for item in selected))
        self.assertTrue(all(pipeline.is_direct_publisher_article(item) for item in selected))

    def test_run28_generic_virtual_violin_sites_do_not_support_mit_research_claim(self):
        plan = {
            "topic": "Virtual Violin Technology",
            "title": "The Future of the Violin",
            "hook": "Can a computer play a violin?",
            "description": (
                "MIT engineers have developed a new and highly advanced virtual string instrument. "
                "This technology replicates the complex sounds of a real acoustic violin."
            ),
            "narration_script": (
                "Can a computer play a violin? MIT engineers have developed a new and highly advanced "
                "virtual string instrument. This technology replicates the complex sounds of a real "
                "acoustic violin. Digital innovation now achieves the precision of traditional classical "
                "musical performance."
            ),
        }
        sources = [
            {
                "title": "MIT engineers' virtual violin produces realistic sounds",
                "url": "https://news.mit.edu/2026/mit-engineers-virtual-violin-produces-realistic-sounds-0429",
                "publisher_domain": "news.mit.edu",
                "publisher_name": "MIT News",
                "evidence_text": (
                    "MIT engineers developed a computational violin model that reproduces realistic "
                    "sounds. The article explains the research team's methods for modelling resonance, "
                    "timbre, and expressive acoustic properties of a violin."
                ),
            },
            {
                "title": "Virtual Violin — Play Violin Online Free",
                "url": "https://raugen.com/toolbox/virtual-violin",
                "publisher_domain": "raugen.com",
                "publisher_name": "RauGen",
                "evidence_text": (
                    "Play a virtual violin online using your keyboard. This browser-based tool lets "
                    "you explore notes and practice melodies with an interactive instrument."
                ),
            },
            {
                "title": "Virtual violin",
                "url": "https://www.musicca.com/violin",
                "publisher_domain": "musicca.com",
                "publisher_name": "Musicca",
                "evidence_text": (
                    "Play the violin online with this virtual instrument. Select notes and play melodies "
                    "using your computer keyboard in a simple interactive music tool."
                ),
            },
            {
                "title": "Online Virtual Violin Sheet Music",
                "url": "https://iplaymusic.com/strings/online-virtual-violin-sheet-music/",
                "publisher_domain": "iplaymusic.com",
                "publisher_name": "iPlayMusic",
                "evidence_text": (
                    "Use online virtual violin sheet music to practice songs. The web player offers "
                    "notes and melodies for people learning how to play a violin."
                ),
            },
        ]
        for source in sources[1:]:
            self.assertFalse(
                pipeline.source_supports_story(plan, source),
                source["publisher_domain"] + " should not corroborate the MIT research claim",
            )
        self.assertTrue(pipeline.source_supports_story(plan, sources[0]))

        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 1 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_two_publishers_must_both_support_the_named_mit_claim(self):
        plan = {
            "topic": "Virtual Violin Technology",
            "title": "The Future of the Violin",
            "hook": "Can a computer play a violin?",
            "description": (
                "MIT engineers developed a computational virtual violin model that reproduces "
                "the resonance and timbre of acoustic instruments."
            ),
        }
        sources = [
            {
                "title": "MIT engineers' virtual violin produces realistic sounds",
                "url": "https://news.mit.edu/2026/mit-engineers-virtual-violin-produces-realistic-sounds-0429",
                "publisher_domain": "news.mit.edu",
                "publisher_name": "MIT News",
                "evidence_text": (
                    "MIT engineers developed a computational violin model that reproduces realistic "
                    "sounds. The article explains their research methods and how the model recreates "
                    "the resonance and timbre of an acoustic violin."
                ),
            },
            {
                "title": "MIT engineers build a computational virtual violin",
                "url": "https://arstechnica.com/science/2026/11/mit-computational-virtual-violin",
                "publisher_domain": "arstechnica.com",
                "publisher_name": "Ars Technica",
                "evidence_text": (
                    "MIT engineers have developed a computational virtual violin. Their model recreates "
                    "the resonance, timbre, and nuanced sounds of a physical violin by modelling how "
                    "strings and acoustic components respond."
                ),
            },
            {
                "title": "Virtual violin simulator for music practice",
                "url": "https://music-tool.example/virtual-violin",
                "publisher_domain": "music-tool.example",
                "publisher_name": "Music Tool",
                "evidence_text": (
                    "Play an online virtual violin in your browser. Use the keyboard to select notes "
                    "and practice simple melodies with an interactive instrument."
                ),
            },
        ]
        selected = _select_verified_test_sources(plan, sources, minimum_sources=2)
        self.assertEqual(
            {item["publisher_domain"] for item in selected},
            {"news.mit.edu", "arstechnica.com"},
        )

    def test_identical_article_text_from_two_domains_counts_as_one_source(self):
        plan = {
            "topic": "MIT computational virtual violin",
            "title": "MIT engineers create a virtual violin",
            "description": "MIT engineers developed a physics-based computational violin model.",
        }
        shared_body = (
            "MIT engineers developed a computational violin model that reproduces realistic sounds. "
            "The article explains how the research team models the resonance and timbre of acoustic "
            "instruments before a physical violin is built. Their work gives instrument makers a way "
            "to evaluate design changes using a computational model and detailed acoustic measurements."
        )
        sources = [
            {
                "title": "MIT engineers create a computational virtual violin",
                "url": "https://publisher-one.example/mit-virtual-violin",
                "publisher_domain": "publisher-one.example",
                "publisher_name": "Publisher One",
                "evidence_text": shared_body,
            },
            {
                "title": "MIT engineers create a computational virtual violin",
                "url": "https://publisher-two.example/mit-virtual-violin",
                "publisher_domain": "publisher-two.example",
                "publisher_name": "Publisher Two",
                "evidence_text": shared_body.replace(".", ";"),
            },
        ]

        self.assertGreaterEqual(
            pipeline.source_content_similarity(sources[0], sources[1]),
            0.88,
        )
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 1 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_syndicated_article_with_different_boilerplate_is_detected(self):
        plan = {
            "topic": "MIT computational virtual violin",
            "title": "MIT engineers create a virtual violin",
            "description": "MIT engineers developed a computational violin model.",
        }
        shared_body = (
            "MIT engineers developed a computational violin model. The system realistically "
            "reproduces the sound of plucked strings by simulating how the instrument structure "
            "interacts with surrounding air. Researchers used the model to explore violin design "
            "changes before a physical instrument is carved. The current implementation models "
            "pizzicato, while bowed playing requires additional work. Luthiers can adjust material "
            "properties and body thickness to compare predicted acoustic results."
        )
        sources = [
            {
                "title": "MIT computational violin research",
                "url": "https://publisher-one.example/mit-virtual-violin",
                "publisher_domain": "publisher-one.example",
                "publisher_name": "Publisher One",
                "evidence_text": (
                    shared_body +
                    " The publisher also lists newsroom contacts, editor biographies, image captions, "
                    "licensing notes, and publication policy details."
                ),
            },
            {
                "title": "MIT computational violin research",
                "url": "https://publisher-two.example/mit-virtual-violin",
                "publisher_domain": "publisher-two.example",
                "publisher_name": "Publisher Two",
                "evidence_text": (
                    "A syndication notice identifies the article editor, copyright owner, illustration "
                    "credit, distribution terms, and newsroom contact details. " + shared_body
                ),
            },
        ]

        similarity = pipeline.source_content_similarity(sources[0], sources[1])
        self.assertGreaterEqual(similarity, 0.82)
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 1 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_distinct_article_body_text_from_second_publisher_counts_independently(self):
        plan = {
            "topic": "MIT computational virtual violin",
            "title": "MIT engineers create a virtual violin",
            "description": "MIT engineers developed a physics-based computational violin model.",
        }
        first_body = (
            "MIT engineers developed a computational violin model that reproduces realistic sounds. "
            "The model recreates resonance and timbre using the physical properties of the instrument."
        )
        second_body = (
            "MIT engineers developed a distinct computational modelling approach for violin instruments. "
            "Their research compares predicted acoustic responses of strings and materials before a maker "
            "constructs the instrument, combining physical modelling with detailed measurements."
        )
        sources = [
            {
                "title": "MIT engineers create a computational virtual violin",
                "url": "https://publisher-one.example/mit-virtual-violin",
                "publisher_domain": "publisher-one.example",
                "publisher_name": "Publisher One",
                "evidence_text": first_body,
            },
            {
                "title": "MIT researchers model violin acoustics digitally",
                "url": "https://publisher-two.example/mit-acoustic-model",
                "publisher_domain": "publisher-two.example",
                "publisher_name": "Publisher Two",
                "evidence_text": second_body,
            },
        ]
        self.assertLess(
            pipeline.source_content_similarity(sources[0], sources[1]),
            0.88,
        )
        selected = _select_verified_test_sources(plan, sources, minimum_sources=2)
        self.assertEqual(
            {item["publisher_domain"] for item in selected},
            {"publisher-one.example", "publisher-two.example"},
        )

    def test_sibling_subdomains_of_one_publisher_count_as_one_outlet(self):
        self.assertEqual(pipeline.publisher_family_domain("news.mit.edu"), "mit.edu")
        self.assertEqual(pipeline.publisher_family_domain("oge.mit.edu"), "mit.edu")
        self.assertEqual(pipeline.publisher_family_domain("news.example.co.uk"), "example.co.uk")
        self.assertEqual(pipeline.publisher_family_domain("research.example.co.uk"), "example.co.uk")

        plan = {
            "topic": "MIT computational virtual violin",
            "title": "MIT engineers create a virtual violin",
            "description": "MIT engineers developed a physics-based computational violin model.",
        }
        sources = [
            {
                "title": "MIT engineers create a computational virtual violin",
                "url": "https://news.mit.edu/2026/virtual-violin",
                "publisher_domain": "news.mit.edu",
                "publisher_name": "MIT News",
                "evidence_text": (
                    "MIT engineers developed a computational violin that reproduces the sound "
                    "of a real instrument. The article explains how the model predicts resonance "
                    "and timbre from the violin's physical structure."
                ),
            },
            {
                "title": "MIT virtual violin research and instrument design",
                "url": "https://oge.mit.edu/oge_news/virtual-violin",
                "publisher_domain": "oge.mit.edu",
                "publisher_name": "MIT Office of Graduate Education",
                "evidence_text": (
                    "MIT researchers created a virtual violin model to simulate how a physical "
                    "instrument produces sound. The report describes computational methods for "
                    "testing changes to instrument design before carving wood."
                ),
            },
        ]
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 1 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_timecoded_editorial_hook_label_does_not_require_publisher_evidence(self):
        plan = {
            "topic": "Violin soundpost coupling",
            "title": "The Violin's Hidden Soundpost",
            "description": "How the soundpost couples vibrations between violin plates.",
            "timeline": [
                {
                    "event": "0-5s: curiosity hook",
                    "date": "",
                    "status": "unknown",
                    "source_ids": [],
                }
            ],
        }

        evidence = pipeline.validate_and_bind_timeline_sources(plan, [])

        self.assertEqual(evidence, [])
        self.assertEqual(plan["timeline"][0]["event"], "0-5s: curiosity hook")
        self.assertEqual(plan["timeline"][0]["source_ids"], [])

    def test_standalone_editorial_hook_label_does_not_require_publisher_evidence(self):
        plan = {
            "topic": "How digital audio sampling represents frequency",
            "title": "How Digital Audio Captures Sound",
            "description": "How sample rate limits the highest frequency represented.",
            "timeline": [
                {"event": "hook", "date": "", "status": "unknown", "source_ids": []}
            ],
        }

        evidence = pipeline.validate_and_bind_timeline_sources(plan, [])

        self.assertEqual(evidence, [])
        self.assertEqual(plan["timeline"][0]["source_ids"], [])

    def test_bare_time_range_does_not_require_publisher_evidence(self):
        plan = {
            "topic": "How melodic contour shapes a melody",
            "title": "The Shape Hidden Inside a Melody",
            "description": "How a melody rises, falls, and changes direction.",
            "timeline": [
                {"event": "0-8s", "date": "", "status": "unknown", "source_ids": []}
            ],
        }

        evidence = pipeline.validate_and_bind_timeline_sources(plan, [])

        self.assertEqual(evidence, [])
        self.assertEqual(plan["timeline"][0]["event"], "0-8s")

    def test_numbered_scene_marker_is_editorial_but_factual_extension_is_not(self):
        self.assertTrue(
            pipeline.is_nonfactual_editorial_timeline_marker("0-8s: Scene 1")
        )
        self.assertTrue(
            pipeline.is_nonfactual_editorial_timeline_marker("Shot 2")
        )
        self.assertFalse(
            pipeline.is_nonfactual_editorial_timeline_marker(
                "0-8s: Scene 1 — the soundpost couples both violin plates"
            )
        )
        self.assertFalse(
            pipeline.is_nonfactual_editorial_timeline_marker(
                "0-8s: Scene 1", event_date="2026-12-09"
            )
        )
        self.assertFalse(
            pipeline.is_nonfactual_editorial_timeline_marker(
                "0-8s: Scene 1", status="completed"
            )
        )

    def test_numbered_scene_marker_does_not_require_evidence_but_claim_does(self):
        marker_plan = {
            "topic": "Violin soundpost coupling",
            "title": "The Violin's Hidden Soundpost",
            "description": "How the soundpost couples vibrations between violin plates.",
            "timeline": [{
                "event": "0-8s: Scene 1",
                "date": "",
                "status": "unknown",
                "source_ids": [],
            }],
        }
        self.assertEqual(
            pipeline.validate_and_bind_timeline_sources(marker_plan, []),
            [],
        )
        claim_plan = {
            **marker_plan,
            "timeline": [{
                "event": "0-8s: Scene 1 — the soundpost couples both plates",
                "date": "",
                "status": "unknown",
                "source_ids": [],
            }],
        }
        with self.assertRaisesRegex(pipeline.PipelineError, "timeline event .* cannot be linked"):
            pipeline.validate_and_bind_timeline_sources(claim_plan, [])

    def test_dated_editorial_word_is_not_exempt_from_timeline_evidence(self):
        plan = {
            "topic": "Violin soundpost coupling",
            "title": "The Violin's Hidden Soundpost",
            "description": "How a soundpost couples vibrations between violin plates.",
            "timeline": [
                {"event": "hook", "date": "2026-12-01", "status": "completed", "source_ids": []}
            ],
        }

        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "timeline event .* cannot be linked",
        ):
            pipeline.validate_and_bind_timeline_sources(plan, [])

    def test_timecoded_hook_with_factual_claim_still_requires_publisher_evidence(self):
        plan = {
            "topic": "Violin soundpost coupling",
            "title": "The Violin's Hidden Soundpost",
            "description": "How the soundpost couples vibrations between violin plates.",
            "timeline": [
                {
                    "event": "0-5s: curiosity hook — the soundpost couples both plates",
                    "date": "",
                    "status": "unknown",
                    "source_ids": [],
                }
            ],
        }

        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "timeline event .* cannot be linked",
        ):
            pipeline.validate_and_bind_timeline_sources(plan, [])

    def test_run33_generic_space_music_sources_do_not_support_roman_telescope_claim(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "narration_script": (
                "Can instruments play in deep space? The Roman Space Telescope utilizes "
                "advanced tools to observe the vast cosmos. These precision instruments "
                "must operate in perfect rhythmic and technical sync."
            ),
        }
        self.assertIn(
            {"roman", "telescope"},
            pipeline.story_primary_entity_groups(plan),
        )

        sources = [
            {
                "title": "Innovation in Focus: Space for Music - ISS National Lab",
                "url": "https://issnationallab.org/iss360/innovation-in-focus-space-for-music/",
                "publisher_domain": "issnationallab.org",
                "publisher_name": "ISS National Lab",
                "evidence_text": (
                    "This photo essay explores a profound connection between music and the universe. "
                    "From astronauts playing instruments in space to musical moments inspired by the "
                    "International Space Station, music and space continue to inspire new discoveries."
                ),
            },
            {
                "title": "How do you take a violin to space? The story of astronaut Sarah Gillis",
                "url": "https://www.thestrad.com/lutherie/how-do-you-take-a-violin-to-space/18772.article",
                "publisher_domain": "thestrad.com",
                "publisher_name": "The Strad",
                "evidence_text": (
                    "Taking a violin into space is no simple task. Astronaut Sarah Gillis selected "
                    "the instrument for her mission and worked with a violin shop to prepare it for "
                    "its journey aboard the Polaris Dawn capsule."
                ),
            },
            {
                "title": "Music in space",
                "url": "https://en.wikipedia.org/wiki/Music_in_space",
                "publisher_domain": "en.wikipedia.org",
                "publisher_name": "Wikipedia",
                "evidence_text": (
                    "Music in space is music played in or broadcast from a spacecraft. Astronauts "
                    "have carried small instruments aboard spacecraft, and music has been played "
                    "during several missions."
                ),
            },
            {
                "title": "Musical Innovation: Techniques and History",
                "url": "https://www.studysmarter.co.uk/explanations/music/music-composition/musical-innovation/",
                "publisher_domain": "studysmarter.co.uk",
                "publisher_name": "StudySmarter",
                "evidence_text": (
                    "Musical innovation refers to creative advancements in composition, performance, "
                    "and production, often incorporating new technologies and diverse cultural influences."
                ),
            },
        ]
        for source in sources:
            self.assertFalse(
                pipeline.source_supports_story(plan, source),
                source["publisher_domain"] + " does not support the Roman Space Telescope claim",
            )
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 0 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_roman_telescope_description_is_included_in_story_search_queries(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
        }
        phrases = pipeline.story_search_phrases(plan, [])
        self.assertTrue(any("Roman Space Telescope" in phrase for phrase in phrases))
        self.assertTrue(any("precision" in phrase.casefold() and "sync" in phrase.casefold() for phrase in phrases))

    def test_timeline_discovery_id_is_rebound_to_verified_publisher_article(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "timeline": [
                {
                    "event": "Instruments on NASA's Roman Space Telescope get in sync for science",
                    "date": "2026-11-13",
                    "status": "ongoing",
                    "source_ids": ["SRC_DISCOVERY_ONLY"],
                }
            ],
        }
        verified = [
            {
                "source_id": "SRC_NASA_VERIFIED",
                "title": "Instruments on NASA's Roman Space Telescope Get in Sync for Science",
                "url": "https://science.nasa.gov/missions/roman-space-telescope/instruments-in-sync/",
                "publisher_domain": "science.nasa.gov",
                "publisher_name": "NASA Science",
                "evidence_text": (
                    "NASA's Roman Space Telescope has brought its instruments into alignment. "
                    "The precision instruments now operate in sync for scientific observations. "
                    "Engineers verified that the Wide Field Instrument and telescope systems "
                    "are aligned for the next stage of commissioning and science operations."
                ),
            }
        ]
        evidence = pipeline.validate_and_bind_timeline_sources(plan, verified)
        self.assertEqual(
            plan["timeline"][0]["source_ids"],
            ["SRC_NASA_VERIFIED"],
        )
        self.assertEqual(evidence[0]["verified_source_ids"], ["SRC_NASA_VERIFIED"])
        self.assertEqual(evidence[0]["verified_publisher_families"], ["nasa.gov"])

    def test_timeline_claim_without_matching_verified_article_is_blocked(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "timeline": [
                {
                    "event": "Instruments on NASA's Roman Space Telescope get in sync for science",
                    "date": "2026-11-13",
                    "status": "ongoing",
                    "source_ids": ["SRC_DISCOVERY_ONLY"],
                }
            ],
        }
        unrelated = [
            {
                "source_id": "SRC_MUSIC",
                "title": "Music in space",
                "url": "https://example.org/music-in-space",
                "publisher_domain": "example.org",
                "evidence_text": (
                    "Astronauts have played music in space using guitars, harmonicas, and other "
                    "instruments during missions aboard orbital spacecraft."
                ),
            }
        ]
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "timeline event .* cannot be linked",
        ):
            pipeline.validate_and_bind_timeline_sources(plan, unrelated)

    def test_run33_generic_space_music_sources_do_not_support_roman_telescope_claim(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "narration_script": (
                "Can instruments play in deep space? The Roman Space Telescope utilizes "
                "advanced tools to observe the vast cosmos. These precision instruments "
                "must operate in perfect rhythmic and technical sync."
            ),
        }
        self.assertIn({"roman", "telescope"}, pipeline.story_primary_entity_groups(plan))

        sources = [
            {
                "title": "Innovation in Focus: Space for Music - ISS National Lab",
                "url": "https://issnationallab.org/iss360/innovation-in-focus-space-for-music/",
                "publisher_domain": "issnationallab.org",
                "publisher_name": "ISS National Lab",
                "evidence_text": (
                    "This photo essay explores a profound connection between music and the universe. "
                    "From astronauts playing instruments in space to musical moments inspired by the "
                    "International Space Station, music and space continue to inspire new discoveries."
                ),
            },
            {
                "title": "How do you take a violin to space? The story of astronaut Sarah Gillis",
                "url": "https://www.thestrad.com/lutherie/how-do-you-take-a-violin-to-space/18772.article",
                "publisher_domain": "thestrad.com",
                "publisher_name": "The Strad",
                "evidence_text": (
                    "Taking a violin into space is no simple task. Astronaut Sarah Gillis selected "
                    "the instrument for her mission and worked with a violin shop to prepare it for "
                    "its journey aboard the Polaris Dawn capsule."
                ),
            },
            {
                "title": "Music in space",
                "url": "https://en.wikipedia.org/wiki/Music_in_space",
                "publisher_domain": "en.wikipedia.org",
                "publisher_name": "Wikipedia",
                "evidence_text": (
                    "Music in space is music played in or broadcast from a spacecraft. Astronauts "
                    "have carried small instruments aboard spacecraft, and music has been played "
                    "during several missions."
                ),
            },
            {
                "title": "Musical Innovation: Techniques and History",
                "url": "https://www.studysmarter.co.uk/explanations/music/music-composition/musical-innovation/",
                "publisher_domain": "studysmarter.co.uk",
                "publisher_name": "StudySmarter",
                "evidence_text": (
                    "Musical innovation refers to creative advancements in composition, performance, "
                    "and production, often incorporating new technologies and diverse cultural influences."
                ),
            },
        ]
        for source in sources:
            self.assertFalse(
                pipeline.source_supports_story(plan, source),
                source["publisher_domain"] + " does not support the Roman Space Telescope claim",
            )
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "only 0 relevant direct publisher source",
        ):
            _select_verified_test_sources(plan, sources, minimum_sources=2)

    def test_roman_telescope_description_is_included_in_story_search_queries(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
        }
        phrases = pipeline.story_search_phrases(plan, [])
        self.assertTrue(any("Roman Space Telescope" in phrase for phrase in phrases))
        self.assertTrue(any(
            "precision" in phrase.casefold() and "sync" in phrase.casefold()
            for phrase in phrases
        ))

    def test_timeline_discovery_id_is_rebound_to_verified_publisher_article(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "timeline": [
                {
                    "event": "Instruments on NASA's Roman Space Telescope get in sync for science",
                    "date": "2026-11-13",
                    "status": "ongoing",
                    "source_ids": ["SRC_DISCOVERY_ONLY"],
                }
            ],
        }
        verified = [
            {
                "source_id": "SRC_NASA_VERIFIED",
                "title": "Instruments on NASA's Roman Space Telescope Get in Sync for Science",
                "url": "https://science.nasa.gov/missions/roman-space-telescope/instruments-in-sync/",
                "publisher_domain": "science.nasa.gov",
                "publisher_name": "NASA Science",
                "evidence_text": (
                    "NASA's Roman Space Telescope has brought its instruments into alignment. "
                    "The precision instruments now operate in sync for scientific observations. "
                    "Engineers verified that the Wide Field Instrument and telescope systems "
                    "are aligned for the next stage of commissioning and science operations."
                ),
            }
        ]
        evidence = pipeline.validate_and_bind_timeline_sources(plan, verified)
        self.assertEqual(plan["timeline"][0]["source_ids"], ["SRC_NASA_VERIFIED"])
        self.assertEqual(evidence[0]["verified_source_ids"], ["SRC_NASA_VERIFIED"])
        self.assertEqual(evidence[0]["verified_publisher_families"], ["nasa.gov"])

    def test_timeline_claim_without_matching_verified_article_is_blocked(self):
        plan = {
            "topic": "Musical Innovation in Space",
            "title": "Violins in Orbit",
            "description": (
                "Exploring how NASA's Roman Space Telescope uses precision instruments "
                "to sync for scientific discovery."
            ),
            "timeline": [
                {
                    "event": "Instruments on NASA's Roman Space Telescope get in sync for science",
                    "date": "2026-11-13",
                    "status": "ongoing",
                    "source_ids": ["SRC_DISCOVERY_ONLY"],
                }
            ],
        }
        unrelated = [
            {
                "source_id": "SRC_MUSIC",
                "title": "Music in space",
                "url": "https://example.org/music-in-space",
                "publisher_domain": "example.org",
                "evidence_text": (
                    "Astronauts have played music in space using guitars, harmonicas, and other "
                    "instruments during missions aboard orbital spacecraft."
                ),
            }
        ]
        with self.assertRaisesRegex(
            pipeline.PipelineError,
            "timeline event .* cannot be linked",
        ):
            pipeline.validate_and_bind_timeline_sources(plan, unrelated)

    def test_unrelated_plan_does_not_get_random_source(self):
        plan = {
            "topic": "A deep ocean fossil discovery",
            "title": "Ancient fossils beneath the sea",
            "hook": "What is hidden under oceans?",
            "sources": [],
        }
        selected = pipeline.resolve_plan_sources(plan, self.compact)
        self.assertEqual(selected, [])


class SingleWordSectionIdentityTests(unittest.TestCase):
    def test_single_word_section_is_verified_only_by_exact_heading_and_matching_slug(self):
        item = {"title": "Motive"}
        metadata = {
            "headline": "",
            "page_title": "Music Theory for the 21st-Century Classroom",
            "visible_headings": ["Chapter 11", "Section 11.1 Motive"],
            "structured_article": False,
            "has_publication_metadata": False,
        }
        self.assertTrue(pipeline._article_page_verified(
            item,
            "https://musictheory.pugetsound.edu/mt21c/MotiveSection.html",
            "<html><body><h2>Section 11.1 Motive</h2></body></html>",
            metadata,
        ))

    def test_single_word_section_does_not_verify_when_heading_or_slug_disagrees(self):
        metadata = {
            "headline": "",
            "page_title": "Music Theory for the 21st-Century Classroom",
            "visible_headings": ["Section 11.1 Melody"],
            "structured_article": False,
            "has_publication_metadata": False,
        }
        self.assertFalse(pipeline._article_page_verified(
            {"title": "Motive"},
            "https://musictheory.pugetsound.edu/mt21c/MotiveSection.html",
            "<html><body><h2>Section 11.1 Melody</h2></body></html>",
            metadata,
        ))
        metadata["visible_headings"] = ["Section 11.1 Motive"]
        self.assertFalse(pipeline._article_page_verified(
            {"title": "Motive"},
            "https://musictheory.pugetsound.edu/mt21c/GeneralMusic.html",
            "<html><body><h2>Section 11.1 Motive</h2></body></html>",
            metadata,
        ))
        self.assertFalse(pipeline._article_page_verified(
            {"title": "Home"},
            "https://example.edu/music/HomePage.html",
            "<html><body><h2>Home</h2></body></html>",
            {
                "headline": "",
                "page_title": "Home",
                "visible_headings": ["Home"],
                "structured_article": False,
                "has_publication_metadata": False,
            },
        ))

    def test_motive_course_section_resolves_to_direct_readable_article(self):
        article_url = "https://musictheory.pugetsound.edu/mt21c/MotiveSection.html"
        body = (
            "A motive or motif is the smallest identifiable melodic idea in music. "
            "Later in the movement, composers may extract motives from a phrase and "
            "develop them through sequences. This section explains melodic motives "
            "with examples from Beethoven's Symphony No. 1."
        )
        html = (
            "<html><head><title>Music Theory for the 21st-Century Classroom</title>"
            '<meta property="og:type" content="article"></head><body>'
            "<h2>Section 11.1 Motive</h2><p>" + body + "</p></body></html>"
        )

        class FakeResponse:
            url = article_url
            status_code = 200
            headers = {"Content-Type": "text/html; charset=utf-8"}
            text = html

        with unittest.mock.patch.object(pipeline.requests, "get", return_value=FakeResponse()):
            results = pipeline.enrich_source_evidence([{
                "title": "Motive",
                "url": article_url,
                "publisher_name": "University of Puget Sound",
                "publisher_domain": "musictheory.pugetsound.edu",
                "source_feed": "curated evergreen reference",
                "link_type": "publisher_article",
            }])

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["article_page_verified"])
        self.assertIn("smallest identifiable melodic idea", results[0]["evidence_text"])


if __name__ == "__main__":
    unittest.main()
