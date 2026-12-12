"""Offline tests for the guarded FreeLLMAPI text and director providers."""
from __future__ import annotations

import json
import sys
import unittest
from unittest.mock import patch

ENGINE = __import__("pathlib").Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as engine  # noqa: E402
import freellmapi_director_provider as provider  # noqa: E402
from freellmapi_director_provider import FreeLLMAPIError  # noqa: E402


class FreeLLMAPITextProviderTests(unittest.TestCase):
    def test_text_route_order_prefers_aggregated_free_pool_before_direct_fallbacks(self):
        model_ids = [
            "meta/muse-ember-1.1:free",
            "recursive/flint-v1.1:free",
            "reflection/beam-contributor",
            "liquid/lfm-3-1.7b:free",
            "particle-ai/particle-1:free",
            "kilo-auto/free",
        ]
        self.assertEqual(
            provider._model_candidates(model_ids, text_planning=True),
            [
                "kilo-auto/free",
                "meta/muse-ember-1.1:free",
                "recursive/flint-v1.1:free",
                "auto",
            ],
        )
        # The Master Director also exhausts every catalog-verified direct route.
        self.assertEqual(
            provider._model_candidates(model_ids),
            [
                "kilo-auto/free",
                "meta/muse-ember-1.1:free",
                "recursive/flint-v1.1:free",
                "reflection/beam-contributor",
                "liquid/lfm-3-1.7b:free",
                "particle-ai/particle-1:free",
                "auto",
            ],
        )

    def _payload(self):
        return {
            "messages": [
                {"role": "system", "content": "Return a tightly structured result."},
                {"role": "user", "content": "Correct the supplied sentences."},
            ],
            "tools": [{
                "type": "function",
                "function": {
                    "name": "submit_corrections",
                    "description": "Return the exact requested word arrays.",
                    "parameters": {
                        "type": "object",
                        "properties": {"sentence_1_words": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 5,
                            "maxItems": 5,
                        }},
                        "required": ["sentence_1_words"],
                        "additionalProperties": False,
                    },
                },
            }],
            "tool_choice": {"type": "function", "function": {"name": "submit_corrections"}},
            "parallel_tool_calls": False,
            "max_completion_tokens": 650,
            "temperature": 0.2,
        }

    def test_structured_tool_schema_is_converted_to_json_instruction(self):
        calls = []

        def response(base, key, payload, timeout):
            calls.append(payload)
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"sentence_1_words":["Music","can","travel","through","air."]}'},
                }]},
                {"x-routed-via": "kilo/sample/free-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["kilo-auto/free", "sample/free-model"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            result = provider.generate_text_completion(self._payload())

        parsed = json.loads(result)
        self.assertEqual(parsed["sentence_1_words"][-1], "air.")
        posted = calls[0]
        self.assertNotIn("tools", posted)
        self.assertNotIn("tool_choice", posted)
        self.assertNotIn("parallel_tool_calls", posted)
        self.assertEqual(posted["model"], "kilo-auto/free")
        self.assertEqual(posted["max_tokens"], 650)
        self.assertIn("submit_corrections", posted["messages"][0]["content"])
        self.assertIn("additionalProperties", posted["messages"][0]["content"])

    def test_story_planner_reserves_output_tokens_for_three_scene_plan(self):
        item = {
            "title": "An introduction to digital audio sampling",
            "url": "https://example.com/audio-sampling",
            "publisher_domain": "example.com",
            "evidence_text": "A readable article about digital audio sampling and frequency representation.",
        }
        with patch.object(
            engine, "ai", return_value={"response": '{"skip":true}'}
        ) as request:
            with self.assertRaisesRegex(engine.PipelineError, "Editorial agent skipped"):
                engine.make_plan(
                    [item],
                    allowed_story_types=("music_technology",),
                    evidence_mode="evergreen_reference",
                )
        self.assertEqual(request.call_args.args[1]["max_completion_tokens"], 3200)

    def test_text_completion_expands_story_plan_budget_after_truncation(self):
        calls = []

        def response(base, key, payload, timeout):
            calls.append(payload["max_tokens"])
            if len(calls) == 1:
                return (
                    200,
                    {"choices": [{
                        "finish_reason": "length",
                        "message": {"content": '{"incomplete":'},
                    }]},
                    {"x-routed-via": "kilo/sample/free-model"},
                )
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"ok":true}'},
                }]},
                {"x-routed-via": "kilo/sample/free-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["kilo-auto/free"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            result = provider.generate_text_completion({
                "messages": [{"role": "user", "content": "Return one JSON object only."}],
                "max_completion_tokens": 3200,
            })

        self.assertEqual(json.loads(result), {"ok": True})
        self.assertEqual(calls, [3200, 6400])

    def test_retries_transient_502_once_before_accepting_same_free_route(self):
        calls = []

        def response(base, key, payload, timeout):
            calls.append(payload["model"])
            if len(calls) == 1:
                return (
                    502,
                    {"error": {"message": "upstream provider timeout"}},
                    {},
                )
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"ok":true}'},
                }]},
                {"x-routed-via": "kilo/sample/free-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["kilo-auto/free", "sample/free-model"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response), \
             patch.object(provider.time, "sleep") as sleep:
            result = provider.generate_text_completion({
                "messages": [{"role": "user", "content": "Return a tiny JSON object."}],
                "max_completion_tokens": 64,
            })

        self.assertEqual(json.loads(result), {"ok": True})
        self.assertEqual(calls, ["kilo-auto/free", "kilo-auto/free"])
        sleep.assert_called_once_with(provider.TRANSIENT_RETRY_DELAY_SECONDS)

    def test_rate_limit_skips_to_next_model_without_repeating_same_route(self):
        calls = []

        def response(base, key, payload, timeout):
            calls.append(payload["model"])
            if payload["model"] == "kilo-auto/free":
                return (
                    429,
                    {"error": {"message": "rate limited"}},
                    {},
                )
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"ok":true}'},
                }]},
                {"x-routed-via": "kilo/sample/free-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["kilo-auto/free", "sample/free-model"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response), \
             patch.object(provider.time, "sleep") as sleep:
            result = provider.generate_text_completion({
                "messages": [{"role": "user", "content": "Return a tiny JSON object."}],
                "max_completion_tokens": 64,
            })

        self.assertEqual(json.loads(result), {"ok": True})
        self.assertEqual(calls, ["kilo-auto/free", "sample/free-model"])
        sleep.assert_not_called()

    def test_non_json_safety_status_falls_through_to_next_free_model(self):
        calls = []

        def response(base, key, payload, timeout):
            calls.append(payload["model"])
            if payload["model"] == "direct/model-one":
                return (
                    200,
                    {"choices": [{
                        "finish_reason": "stop",
                        "message": {"content": "Safety: Safe Categories: None"},
                    }]},
                    {"x-routed-via": "kilo/model-one"},
                )
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"ok":true}'},
                }]},
                {"x-routed-via": "kilo/model-two"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001",
            ["direct/model-one", "direct/model-two"],
            "temporary-local-key",
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            result = provider.generate_text_completion({
                "messages": [
                    {"role": "system", "content": "Return one JSON object only."},
                    {"role": "user", "content": "Return one JSON object with ok=true."},
                ],
                "max_completion_tokens": 64,
            })

        self.assertEqual(json.loads(result), {"ok": True})
        self.assertEqual(calls, ["direct/model-one", "direct/model-two"])

    def test_non_json_response_is_accepted_for_plain_text_prompt(self):
        def response(base, key, payload, timeout):
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": "A plain spoken sentence."},
                }]},
                {"x-routed-via": "kilo/plain-text-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["direct/plain-text"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            result = provider.generate_text_completion({
                "messages": [{"role": "user", "content": "Write one plain spoken sentence."}],
                "max_completion_tokens": 64,
            })

        self.assertEqual(result, "A plain spoken sentence.")

    def test_text_request_budget_is_shared_across_live_free_fallbacks(self):
        candidates = [
            "direct/free-one",
            "direct/free-two",
            "direct/free-three",
            "direct/free-four",
            "kilo-auto/free",
            "auto",
        ]
        calls = []

        def response(base, key, payload, timeout):
            calls.append((payload["model"], timeout))
            if payload["model"] != "auto":
                return 429, {"error": {"message": "temporarily unavailable"}}, {}
            return (
                200,
                {"choices": [{
                    "finish_reason": "stop",
                    "message": {"content": '{"ok":true}'},
                }]},
                {"x-routed-via": "kilo/final-free-model"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", candidates, "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            result = provider.generate_text_completion({
                "messages": [{"role": "user", "content": "Return a tiny JSON object."}],
                "max_completion_tokens": 64,
            })

        self.assertEqual(json.loads(result), {"ok": True})
        self.assertEqual([model for model, _ in calls], candidates)
        self.assertEqual(provider.TEXT_TOTAL_TIMEOUT_SECONDS, 360)
        self.assertEqual(provider.TEXT_REQUEST_TIMEOUT_SECONDS, 60)
        self.assertTrue(all(
            1 <= timeout <= provider.TEXT_REQUEST_TIMEOUT_SECONDS
            for _, timeout in calls
        ))

    def test_rejects_provider_route_outside_keyless_allowlist(self):
        def response(base, key, payload, timeout):
            return (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}]},
                {"x-routed-via": "google/gemini-pro"},
            )

        with patch.object(provider, "_load_runtime", return_value=(
            "http://127.0.0.1:3001", ["model-a", "model-b"], "temporary-local-key"
        )), patch.object(provider, "_post_chat_completion", side_effect=response):
            with self.assertRaisesRegex(FreeLLMAPIError, "failed safely"):
                provider.generate_text_completion(self._payload())

    def test_rejects_oversized_prompt_before_inference(self):
        payload = {
            "messages": [{"role": "user", "content": "x" * 61000}],
        }
        with patch.object(provider, "_load_runtime") as runtime:
            with self.assertRaisesRegex(FreeLLMAPIError, "60,000-character"):
                provider.generate_text_completion(payload)
        runtime.assert_not_called()

    def test_run_ai_dispatches_to_freellmapi_without_checking_copilot_credentials(self):
        with (
            patch.dict("os.environ", {"AUTOPILOT_TEXT_PROVIDER": "freellmapi"}, clear=True),
            patch.object(provider, "generate_text_completion", return_value='{"ok":true}') as generate,
        ):
            result = engine.ai("text-generation", self._payload())
        self.assertEqual(result, {"response": '{"ok":true}'})
        generate.assert_called_once_with(self._payload())

    def test_run_ai_forwards_an_explicit_timeout(self):
        with (
            patch.dict("os.environ", {"AUTOPILOT_TEXT_PROVIDER": "freellmapi"}, clear=True),
            patch.object(provider, "generate_text_completion", return_value='{"ok":true}') as generate,
        ):
            result = engine.ai("text-generation", self._payload(), timeout=75)
        self.assertEqual(result, {"response": '{"ok":true}'})
        generate.assert_called_once_with(self._payload(), timeout_seconds=75)

    def test_run_ai_rejects_unknown_provider_instead_of_falling_back(self):
        with patch.dict("os.environ", {"AUTOPILOT_TEXT_PROVIDER": "unknown"}, clear=True):
            with self.assertRaisesRegex(engine.PipelineError, "Unsupported text-planning provider"):
                engine.ai("text-generation", self._payload())


if __name__ == "__main__":
    unittest.main()
