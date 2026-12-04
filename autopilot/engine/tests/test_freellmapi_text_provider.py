"""Offline routing and cost-policy tests for the FreeLLMAPI text planner."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import freellmapi_text_provider as provider  # noqa: E402
from freellmapi_text_provider import FreeLLMAPITextError, generate_text_completion  # noqa: E402


class FreeLLMAPITextProviderTests(unittest.TestCase):
    def setUp(self):
        self.runtime = (
            "http://127.0.0.1:3001",
            ["example/model-a:free", "example/model-b:free", "kilo-auto/free"],
            "freellmapi-test-key",
        )
        self.payload = {
            "messages": [
                {"role": "system", "content": "Return JSON only."},
                {"role": "user", "content": "Write one sourced music-fact script."},
            ],
            "max_completion_tokens": 1800,
            "temperature": 0.35,
            "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
        }

    def test_sends_only_text_messages_to_approved_anonymous_route(self):
        calls = []

        def fake_post(base_url, api_key, payload, timeout):
            calls.append((base_url, api_key, payload, timeout))
            return (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": "{\"title\":\"Verified\"}"}}]},
                {"x-routed-via": "kilo"},
            )

        with patch.object(provider, "_load_runtime", return_value=self.runtime), patch.object(
            provider, "_post_chat_completion", side_effect=fake_post
        ):
            result = generate_text_completion(self.payload, timeout_seconds=77)

        self.assertEqual(result, "{\"title\":\"Verified\"}")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], self.runtime[0])
        self.assertEqual(calls[0][1], self.runtime[2])
        self.assertEqual(calls[0][2]["model"], "example/model-a:free")
        self.assertEqual(calls[0][2]["max_tokens"], 1800)
        self.assertFalse(calls[0][2]["stream"])
        self.assertNotIn("tools", calls[0][2])
        self.assertEqual(calls[0][3], 77)

    def test_refuses_tool_enabled_payload(self):
        payload = {**self.payload, "tools": [{"type": "function"}]}
        with self.assertRaisesRegex(FreeLLMAPITextError, "Tool-enabled"):
            generate_text_completion(payload)

    def test_retries_truncated_response_on_the_same_model_once(self):
        calls = []

        def fake_post(base_url, api_key, payload, timeout):
            calls.append(payload)
            if len(calls) == 1:
                return (
                    200,
                    {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]},
                    {"x-routed-via": "kilo"},
                )
            return (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": "{\"ok\":true}"}}]},
                {"x-routed-via": "kilo"},
            )

        with patch.object(provider, "_load_runtime", return_value=self.runtime), patch.object(
            provider, "_post_chat_completion", side_effect=fake_post
        ):
            result = generate_text_completion(self.payload)

        self.assertEqual(result, "{\"ok\":true}")
        self.assertEqual([item["model"] for item in calls], [
            "example/model-a:free", "example/model-a:free",
        ])
        self.assertEqual([item["max_tokens"] for item in calls], [1800, 3600])

    def test_falls_back_only_to_another_allowlisted_route(self):
        calls = []

        def fake_post(base_url, api_key, payload, timeout):
            calls.append(payload["model"])
            if len(calls) == 1:
                return (
                    200,
                    {"choices": [{"finish_reason": "stop", "message": {"content": "untrusted"}}]},
                    {"x-routed-via": "google"},
                )
            return (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": "{\"ok\":true}"}}]},
                {"x-routed-via": "ovh"},
            )

        with patch.object(provider, "_load_runtime", return_value=self.runtime), patch.object(
            provider, "_post_chat_completion", side_effect=fake_post
        ):
            result = generate_text_completion(self.payload)

        self.assertEqual(result, "{\"ok\":true}")
        self.assertEqual(calls, ["example/model-a:free", "example/model-b:free"])

    def test_refuses_when_every_provider_route_is_missing_or_unapproved(self):
        def fake_post(base_url, api_key, payload, timeout):
            return (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": "not trusted"}}]},
                {"x-routed-via": "unapproved"},
            )

        with patch.object(provider, "_load_runtime", return_value=self.runtime), patch.object(
            provider, "_post_chat_completion", side_effect=fake_post
        ):
            with self.assertRaisesRegex(FreeLLMAPITextError, "failed safely"):
                generate_text_completion(self.payload)

    def test_refuses_invalid_message_or_oversized_prompt(self):
        with self.assertRaisesRegex(FreeLLMAPITextError, "supported role"):
            generate_text_completion({"messages": [{"role": "system", "content": ""}]})
        oversized = {
            "messages": [{"role": "user", "content": "x" * 60_001}],
        }
        with self.assertRaisesRegex(FreeLLMAPITextError, "60,000-character"):
            generate_text_completion(oversized)


if __name__ == "__main__":
    unittest.main()
