"""Generic, tool-free FreeLLMAPI adapter for evidence-first story planning.

Only the ephemeral keyless-only gateway configured by freellmapi_director_provider
is accepted. Research and source verification remain deterministic runner code;
the model receives already-collected evidence and cannot browse or write files.
"""
from __future__ import annotations

from typing import Any

from freellmapi_director_provider import (
    ALLOWED_PLATFORMS,
    DEFAULT_MAX_TOKENS,
    EXPANDED_MAX_TOKENS,
    FreeLLMAPIError,
    _load_runtime,
    _post_chat_completion,
)

MAX_PROMPT_CHARACTERS = 60_000
MAX_RESPONSE_CHARACTERS = 30_000


class FreeLLMAPITextError(FreeLLMAPIError):
    """Raised when FreeLLMAPI cannot safely complete a text-planning request."""


def _validate_payload(payload: dict[str, Any]) -> tuple[list[dict[str, str]], int, float, dict[str, Any]]:
    if not isinstance(payload, dict):
        raise FreeLLMAPITextError("Text-planning payload must be a JSON object.")
    for forbidden in ("tools", "tool_choice", "functions", "function_call"):
        if payload.get(forbidden):
            raise FreeLLMAPITextError("Tool-enabled model requests are not permitted in the daily planner.")

    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise FreeLLMAPITextError("Text-planning payload must contain messages.")

    normalized: list[dict[str, str]] = []
    prompt_characters = 0
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise FreeLLMAPITextError(f"Message {index + 1} must be an object.")
        role = str(message.get("role") or "").strip().casefold()
        content = message.get("content")
        if role not in {"system", "user", "assistant"} or not isinstance(content, str) or not content.strip():
            raise FreeLLMAPITextError(f"Message {index + 1} must have a supported role and non-empty text.")
        prompt_characters += len(content)
        normalized.append({"role": role, "content": content})
    if prompt_characters > MAX_PROMPT_CHARACTERS:
        raise FreeLLMAPITextError("Text-planning prompt exceeds the 60,000-character safety limit.")

    token_value = payload.get("max_completion_tokens", payload.get("max_tokens", DEFAULT_MAX_TOKENS))
    if isinstance(token_value, bool) or not isinstance(token_value, int) or token_value < 1:
        raise FreeLLMAPITextError("Text-planning max token count must be a positive integer.")
    max_tokens = min(token_value, EXPANDED_MAX_TOKENS)

    temperature_value = payload.get("temperature", 0.35)
    if isinstance(temperature_value, bool) or not isinstance(temperature_value, (int, float)):
        raise FreeLLMAPITextError("Text-planning temperature must be numeric.")
    temperature = max(0.0, min(1.0, float(temperature_value)))

    extra: dict[str, Any] = {}
    template_options = payload.get("chat_template_kwargs")
    if isinstance(template_options, dict):
        allowed = {"enable_thinking", "clear_thinking"}
        extra["chat_template_kwargs"] = {
            key: value for key, value in template_options.items()
            if key in allowed and isinstance(value, bool)
        }
        if not extra["chat_template_kwargs"]:
            extra.clear()
    return normalized, max_tokens, temperature, extra


def _assistant_text(data: dict[str, Any]) -> tuple[str, str]:
    choices = data.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(
            part if isinstance(part, str) else str(part.get("text") or "")
            for part in content if isinstance(part, (str, dict))
        )
    return (content if isinstance(content, str) else "", str(choice.get("finish_reason") or ""))


def generate_text_completion(
    payload: dict[str, Any],
    *,
    timeout_seconds: int = 180,
) -> str:
    """Return model text from an allowlisted anonymous route, without tool access."""
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or timeout_seconds < 1:
        raise FreeLLMAPITextError("Text-planning timeout must be a positive integer.")
    messages, max_tokens, temperature, extra = _validate_payload(payload)

    base_url, model_candidates, api_key = _load_runtime()
    failures: list[str] = []
    for model_id in model_candidates:
        current_limit = max_tokens
        expanded_retry_used = False
        while True:
            request = {
                "model": model_id,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": current_limit,
                "stream": False,
                **extra,
            }
            try:
                status, data, headers = _post_chat_completion(
                    base_url, api_key, request, timeout_seconds
                )
            except FreeLLMAPIError as exc:
                failures.append(model_id + ": transport error: " + str(exc)[:180])
                break

            route = str(headers.get("x-routed-via") or "").strip().casefold()
            if status < 200 or status >= 300:
                message = str((data.get("error") or {}).get("message") or "HTTP " + str(status))
                failures.append(model_id + ": HTTP " + str(status) + " " + message[:160])
                if status in {401, 403}:
                    raise FreeLLMAPITextError(
                        "FreeLLMAPI rejected the temporary key or keyless provider configuration."
                    )
                break
            if route not in ALLOWED_PLATFORMS:
                failures.append(model_id + ": missing or unapproved routed-provider header")
                break

            content, finish_reason = _assistant_text(data)
            if finish_reason == "length":
                if not expanded_retry_used:
                    current_limit = min(EXPANDED_MAX_TOKENS, max(current_limit + 1, current_limit * 2))
                    expanded_retry_used = True
                    continue
                failures.append(model_id + ": response remained truncated after one same-model retry")
                break
            if finish_reason == "tool_calls":
                failures.append(model_id + ": tool-call response is not allowed")
                break
            content = content.strip()
            if not content:
                failures.append(model_id + ": empty assistant response")
                break
            if len(content) > MAX_RESPONSE_CHARACTERS:
                raise FreeLLMAPITextError("Text-planning response exceeded the 30,000-character safety limit.")
            return content

    detail = "; ".join(failures[-8:]) or "No allowlisted model returned a usable response."
    raise FreeLLMAPITextError("All keyless FreeLLMAPI text candidates failed safely: " + detail[:1200])
