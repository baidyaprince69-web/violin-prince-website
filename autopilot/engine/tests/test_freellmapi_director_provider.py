"""Offline safety and routing tests for the FreeLLMAPI Master Director adapter."""
# CI retrigger: validate FreeLLMAPI platform/model route parsing on this PR head.
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import freellmapi_director_provider as provider  # noqa: E402
from freellmapi_director_provider import FreeLLMAPIError, generate_director_plan  # noqa: E402


class FreeLLMAPIProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime_path = self.root / "runtime.json"
        self.config_path = self.root / "config.json"
        self.key_path = self.root / "api-key.txt"
        self.direct_ids = ["example/model-a:free", "example/model-b:free", "kilo-auto/free"]
        self.runtime_path.write_text(json.dumps({"costPolicy": {
            "mode": "keyless-only",
            "personalProviderKeysIncluded": False,
            "allowedPlatforms": ["kilo", "ovh", "aihorde"],
            "allowedKiloModels": self.direct_ids,
        }}), encoding="utf-8")
        self.config_path.write_text(json.dumps({
            "keys": [
                {"platform": "kilo", "label": "anonymous"},
                {"platform": "ovh", "label": "anonymous"},
                {"platform": "aihorde", "label": "anonymous"},
            ],
            "models": [
                {"platform": "kilo", "modelId": value, "fallbackEnabled": True}
                for value in self.direct_ids
            ],
        }), encoding="utf-8")
        self.key_path.write_text("freellmapi-test-inference-key", encoding="utf-8")
        self.env = patch.dict(os.environ, {
            "FREELLMAPI_RUNTIME_FILE": str(self.runtime_path),
            "FREELLMAPI_CONFIG_FILE": str(self.config_path),
            "FREELLMAPI_API_KEY_FILE": str(self.key_path),
            "FREELLMAPI_BASE_URL": "http://127.0.0.1:3001",
        }, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)

    def _plan(self):
        return {
            "schema_version": 2,
            "render_mode": "procedural_2d",
            "storyboard": {"duration_seconds": 32, "shots": []},
            "visual_concept": {"concept_name": "test", "palette": {}},
        }

    def _mock_request(self, model_responses):
        calls = []

        def call(base_url, api_key, payload, timeout):
            calls.append(payload)
            response = model_responses.pop(0)
            return response[0], response[1], response[2]

        return calls, call

    def test_prefers_kilo_auto_free_then_validates_plan(self):
        calls, mocked = self._mock_request([
            (200, {"choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(self._plan())},
            }]}, {"x-routed-via": "kilo/example/model-a:free"}),
        ])
        with patch.object(provider, "_post_chat_completion", side_effect=mocked), \
             patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}), \
             patch.object(provider, "require_valid_director_plan", side_effect=lambda value: value):
            result = generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})
        self.assertEqual(calls[0]["model"], "kilo-auto/free")
        self.assertEqual(result["_director_provider"]["provider"], "freellmapi")
        self.assertEqual(result["_director_provider"]["routed_via"], "kilo/example/model-a:free")

    def test_parses_documented_platform_model_route_and_percent_encoding(self):
        self.assertEqual(
            provider._verified_routed_via("KILO/example/model-a%3Afree"),
            "kilo/example/model-a:free",
        )
        self.assertEqual(provider._verified_routed_via("kilo"), "")
        self.assertEqual(provider._verified_routed_via("kilo/"), "")
        self.assertEqual(provider._verified_routed_via("google/gemini-pro"), "")

    def test_retries_same_model_once_with_larger_token_limit_after_truncation(self):
        plan_text = json.dumps(self._plan())
        calls, mocked = self._mock_request([
            (200, {"choices": [{
                "finish_reason": "length",
                "message": {"content": "{"},
            }]}, {"x-routed-via": "kilo/example/model-a:free"}),
            (200, {"choices": [{
                "finish_reason": "stop",
                "message": {"content": plan_text},
            }]}, {"x-routed-via": "kilo/example/model-a:free"}),
        ])
        with patch.object(provider, "_post_chat_completion", side_effect=mocked), \
             patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}), \
             patch.object(provider, "require_valid_director_plan", side_effect=lambda value: value):
            result = generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})
        self.assertEqual([call["model"] for call in calls], [
            "kilo-auto/free", "kilo-auto/free",
        ])
        self.assertEqual([call["max_tokens"] for call in calls], [5200, 8000])
        self.assertEqual(result["_director_provider"]["model"], "kilo-auto/free")

    def test_refuses_unapproved_provider_response_route(self):
        response = (200, {"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps(self._plan())},
        }]}, {"x-routed-via": "google/gemini-pro"})
        calls, mocked = self._mock_request([response, response, response, response])
        with patch.object(provider, "_post_chat_completion", side_effect=mocked), \
             patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}):
            with self.assertRaisesRegex(FreeLLMAPIError, "All FreeLLMAPI Director model candidates"):
                generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})
        self.assertEqual(len(calls), 4)

    def test_refuses_provider_credentials_in_gateway_configuration(self):
        config = json.loads(self.config_path.read_text(encoding="utf-8"))
        config["keys"][0]["key"] = "must-not-exist"
        self.config_path.write_text(json.dumps(config), encoding="utf-8")
        with patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}):
            with self.assertRaisesRegex(FreeLLMAPIError, "provider credential"):
                generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})

    def test_refuses_non_loopback_gateway_url(self):
        os.environ["FREELLMAPI_BASE_URL"] = "https://example.com"
        with patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}):
            with self.assertRaisesRegex(FreeLLMAPIError, "loopback"):
                generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})


    def test_director_tries_next_direct_free_model_after_rate_limit_and_empty_response(self):
        plan_text = json.dumps(self._plan())
        responses = [
            (429, {"error": {"message": "rate limited"}}, {}),
            (200, {"choices": [{
                "finish_reason": "stop",
                "message": {"content": ""},
            }]}, {"x-routed-via": "kilo/example/model-a:free"}),
            (200, {"choices": [{
                "finish_reason": "stop",
                "message": {"content": plan_text},
            }]}, {"x-routed-via": "kilo/example/model-b:free"}),
        ]
        calls, mocked = self._mock_request(responses)
        with patch.object(provider, "_post_chat_completion", side_effect=mocked), \
             patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}), \
             patch.object(provider, "require_valid_director_plan", side_effect=lambda value: value):
            result = generate_director_plan({"topic": "test", "title": "test", "narration_script": "test"})

        self.assertEqual(
            [call["model"] for call in calls],
            ["kilo-auto/free", "example/model-a:free", "example/model-b:free"],
        )
        self.assertEqual(result["_director_provider"]["model"], "example/model-b:free")
        self.assertEqual(result["_director_provider"]["routed_via"], "kilo/example/model-b:free")

    def test_director_uses_one_shared_deadline_across_all_fallback_models(self):
        responses = [
            (429, {"error": {"message": "rate limited"}}, {}),
            (429, {"error": {"message": "rate limited"}}, {}),
        ]
        with (
            patch.object(provider, "_load_runtime", return_value=(
                "http://127.0.0.1:3001",
                ["kilo-auto/free", "fallback/model-a:free", "auto"],
                "temporary-key",
            )),
            patch.object(provider, "build_director_request", return_value={"system": "system", "user": "user"}),
            patch.object(provider, "_post_chat_completion_with_retry", side_effect=responses) as post,
            patch.object(provider.time, "monotonic", side_effect=[0.0, 0.0, 9.0, 10.0]),
        ):
            with self.assertRaisesRegex(FreeLLMAPIError, "overall Director time budget expired"):
                generate_director_plan(
                    {"topic": "test", "title": "test", "narration_script": "test"},
                    timeout_seconds=10,
                )
        self.assertEqual(post.call_count, 2)
        self.assertEqual([call.args[3] for call in post.call_args_list], [10, 1])

    def test_default_budgets_bound_each_story_and_director_call(self):
        self.assertEqual(provider.REQUEST_TIMEOUT_SECONDS, 75)
        self.assertEqual(provider.DIRECTOR_TOTAL_TIMEOUT_SECONDS, 240)
        self.assertEqual(provider.TEXT_TOTAL_TIMEOUT_SECONDS, 360)
        self.assertEqual(provider.TEXT_REQUEST_TIMEOUT_SECONDS, 60)


if __name__ == "__main__":
    unittest.main()
