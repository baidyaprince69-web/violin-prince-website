"""FreeLLMAPI-backed, keyless-only adapter for the Master Creative Director.

The gateway runs temporarily on the same GitHub Actions runner. This adapter
accepts only loopback URLs, verifies the ephemeral keyless provider/model
allowlist, checks X-Routed-Via on every accepted result, and validates the
shared Master Director v3 contract before returning a plan.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from master_creative_director import (
    DIRECTOR_CONTRACT_VERSION,
    DirectorPlanError,
    build_director_request,
    normalize_director_plan,
    require_valid_director_plan,
)


class FreeLLMAPIError(RuntimeError):
    """Raised when the ephemeral FreeLLMAPI Director call cannot be trusted."""


ALLOWED_PLATFORMS = {"kilo", "ovh", "aihorde"}
REQUIRED_KILO_MODEL = "kilo-auto/free"
DEFAULT_MAX_TOKENS = 5200
EXPANDED_MAX_TOKENS = 8000
REQUEST_TIMEOUT_SECONDS = 75
DIRECTOR_TOTAL_TIMEOUT_SECONDS = 240
TEXT_TOTAL_TIMEOUT_SECONDS = 360
TEXT_REQUEST_TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 2_000_000
TRANSIENT_HTTP_STATUSES = frozenset({500, 502, 503, 504})
TRANSIENT_RETRY_COUNT = 1
TRANSIENT_RETRY_DELAY_SECONDS = 0.75


def _verified_routed_via(value: Any) -> str:
    """Parse FreeLLMAPI's documented '<platform>/<model>' route header safely."""
    route = unquote(str(value or "").strip())
    platform, separator, model = route.partition("/")
    platform = platform.strip().casefold()
    model = model.strip()
    if not separator or platform not in ALLOWED_PLATFORMS or not model:
        return ""
    return f"{platform}/{model}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not forward a local gateway inference key to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read_json_file(path_value: str, label: str) -> dict[str, Any]:
    if not path_value:
        raise FreeLLMAPIError(f"{label} path is not configured.")
    try:
        payload = json.loads(Path(path_value).expanduser().read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FreeLLMAPIError(f"Could not read {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise FreeLLMAPIError(f"{label} must contain one JSON object.")
    return payload


def _model_candidates(model_ids: list[str], *, text_planning: bool = False) -> list[str]:
    """Return catalog-verified free routes plus the existing gateway fallback."""
    direct = [
        value for value in model_ids
        if value not in {REQUIRED_KILO_MODEL, "auto"}
    ]
    if text_planning:
        # Try the aggregated zero-price Kilo pool first. Keep only two pinned
        # direct fallbacks so each route receives a useful share of the shared
        # deadline; the aggregated route already covers the live free catalogue.
        return [REQUIRED_KILO_MODEL, *direct[:2], "auto"]
    # Try every live-catalog-verified zero-priced direct route before the
    # gateway's final auto alias. The caller's single shared deadline still
    # bounds the complete sequence, so extra fallbacks cannot extend a run.
    return [REQUIRED_KILO_MODEL, *direct, "auto"]


def _load_runtime(*, text_planning: bool = False) -> tuple[str, list[str], str]:
    """Load and cross-check the ephemeral config, policy and inference key."""
    runtime = _read_json_file(os.environ.get("FREELLMAPI_RUNTIME_FILE", ""), "runtime policy")
    config = _read_json_file(os.environ.get("FREELLMAPI_CONFIG_FILE", ""), "gateway config")
    policy = runtime.get("costPolicy")
    if (
        not isinstance(policy, dict)
        or policy.get("mode") != "keyless-only"
        or policy.get("personalProviderKeysIncluded") is not False
    ):
        raise FreeLLMAPIError("The keyless-only cost policy is missing or invalid.")

    platforms = policy.get("allowedPlatforms")
    if (
        not isinstance(platforms, list)
        or any(not isinstance(value, str) for value in platforms)
        or set(platforms) != ALLOWED_PLATFORMS
        or len(platforms) != len(ALLOWED_PLATFORMS)
    ):
        raise FreeLLMAPIError("The runtime policy contains an unapproved provider platform.")

    configured_keys = config.get("keys")
    if not isinstance(configured_keys, list):
        raise FreeLLMAPIError("The gateway provider-key list is missing.")
    configured_platforms: list[str] = []
    for entry in configured_keys:
        if not isinstance(entry, dict):
            raise FreeLLMAPIError("The gateway contains an invalid provider-key entry.")
        if any(key in entry for key in ("key", "apiKey", "api_key", "token", "accessToken")):
            raise FreeLLMAPIError("A provider credential was found; only anonymous keyless routes are allowed.")
        configured_platforms.append(str(entry.get("platform") or ""))
    if (
        set(configured_platforms) != ALLOWED_PLATFORMS
        or len(configured_platforms) != len(ALLOWED_PLATFORMS)
    ):
        raise FreeLLMAPIError("The gateway provider list does not match the approved anonymous platforms.")

    model_ids = policy.get("allowedKiloModels")
    configured_models = config.get("models")
    if (
        not isinstance(model_ids, list)
        or not model_ids
        or any(not isinstance(value, str) or not value.strip() for value in model_ids)
        or len(model_ids) != len(set(model_ids))
        or REQUIRED_KILO_MODEL not in model_ids
        or not isinstance(configured_models, list)
        or len(configured_models) != len(model_ids)
    ):
        raise FreeLLMAPIError("The live zero-priced Kilo model allowlist is missing or inconsistent.")
    configured_ids: list[str] = []
    for model in configured_models:
        if (
            not isinstance(model, dict)
            or model.get("platform") != "kilo"
            or model.get("fallbackEnabled") is not True
        ):
            raise FreeLLMAPIError("The gateway model list contains an unapproved route.")
        model_id = model.get("modelId")
        if not isinstance(model_id, str) or not model_id.strip():
            raise FreeLLMAPIError("The gateway model list contains an invalid model ID.")
        configured_ids.append(model_id)
    if set(configured_ids) != set(model_ids):
        raise FreeLLMAPIError("The gateway model rows do not match the live zero-price allowlist.")

    api_key_path = os.environ.get("FREELLMAPI_API_KEY_FILE", "")
    try:
        api_key = Path(api_key_path).expanduser().read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise FreeLLMAPIError("Could not read the temporary FreeLLMAPI inference key.") from exc
    if not api_key.startswith("freellmapi-"):
        raise FreeLLMAPIError("The temporary FreeLLMAPI inference key is missing or malformed.")

    base_url = os.environ.get("FREELLMAPI_BASE_URL", "http://127.0.0.1:3001").rstrip("/")
    parsed = urlparse(base_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.path not in {"", "/"}
    ):
        raise FreeLLMAPIError("FreeLLMAPI must use a local loopback HTTP address; remote gateways are refused.")

    candidates = _model_candidates(model_ids, text_planning=text_planning)
    return base_url, candidates, api_key


def _post_chat_completion(
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout: int,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base_url + "/v1/chat/completions",
        data=body,
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        response = opener.open(request, timeout=timeout)
        status = int(response.status)
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        headers = {str(key).casefold(): str(value) for key, value in response.headers.items()}
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        raw = exc.read(MAX_RESPONSE_BYTES + 1)
        headers = {str(key).casefold(): str(value) for key, value in exc.headers.items()}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FreeLLMAPIError(f"Local FreeLLMAPI request failed: {exc}") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise FreeLLMAPIError("FreeLLMAPI response exceeded the 2 MB safety limit.")
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = {"error": {"message": "gateway returned a non-JSON response"}}
    if not isinstance(data, dict):
        data = {"error": {"message": "gateway response was not a JSON object"}}
    return status, data, headers



def _post_chat_completion_with_retry(
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout: int,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """Retry once within one shared request budget; do not reset the timeout."""
    deadline = time.monotonic() + max(1, timeout)
    for attempt in range(TRANSIENT_RETRY_COUNT + 1):
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            raise FreeLLMAPIError("FreeLLMAPI request time budget expired.")
        try:
            result = _post_chat_completion(base_url, api_key, payload, remaining)
        except FreeLLMAPIError as exc:
            transient_transport_error = str(exc).startswith(
                "Local FreeLLMAPI request failed:"
            )
            if attempt < TRANSIENT_RETRY_COUNT and transient_transport_error:
                pause = min(TRANSIENT_RETRY_DELAY_SECONDS, max(0.0, deadline - time.monotonic()))
                if pause:
                    time.sleep(pause)
                    continue
            raise

        status = result[0]
        if attempt < TRANSIENT_RETRY_COUNT and status in TRANSIENT_HTTP_STATUSES:
            pause = min(TRANSIENT_RETRY_DELAY_SECONDS, max(0.0, deadline - time.monotonic()))
            if pause:
                time.sleep(pause)
                continue
        return result

    raise FreeLLMAPIError("Transient FreeLLMAPI retry ended without a response.")


def _decode_plan(value: str, *, story_context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = str(value or "").strip()
    fence_token = chr(96) * 3
    if text.startswith(fence_token):
        lines = text.splitlines()
        if len(lines) < 3 or lines[-1].strip() != fence_token:
            raise FreeLLMAPIError("Director returned an incomplete JSON code fence.")
        fence = lines[0].strip().casefold()
        if fence not in {fence_token, fence_token + "json"}:
            raise FreeLLMAPIError("Director returned an unsupported code-fence format.")
        text = "\n".join(lines[1:-1]).strip()
    try:
        plan = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FreeLLMAPIError(
            f"Director response was not strict JSON: {exc.msg} at character {exc.pos}."
        ) from exc
    if not isinstance(plan, dict):
        raise FreeLLMAPIError("Director response must be a JSON object.")
    try:
        return require_valid_director_plan(normalize_director_plan(plan, story_context=story_context))
    except DirectorPlanError as exc:
        raise FreeLLMAPIError("Director response failed the shared v3 schema: " + str(exc)) from exc


def generate_director_plan(
    story_context: dict[str, Any],
    *,
    creator_preferences: dict[str, Any] | None = None,
    timeout_seconds: int = DIRECTOR_TOTAL_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Generate a validated v3 plan through the temporary keyless gateway."""
    if not isinstance(timeout_seconds, int) or timeout_seconds < 1:
        raise FreeLLMAPIError("Director timeout must be a positive integer.")
    try:
        request = build_director_request(story_context, creator_preferences=creator_preferences)
    except DirectorPlanError as exc:
        raise FreeLLMAPIError("Story context is not ready for the Master Director: " + str(exc)) from exc

    base_url, candidates, api_key = _load_runtime()
    system = request["system"] + (
        "\n\nYou have no external tools. Do not claim to browse or verify anything "
        "beyond supplied sources. Return only the requested JSON object."
    )
    failures: list[str] = []
    attempts: list[dict[str, Any]] = []
    deadline = time.monotonic() + timeout_seconds

    for model_id in candidates:
        max_tokens = DEFAULT_MAX_TOKENS
        expanded_retry_used = False
        while True:
            remaining = int(deadline - time.monotonic())
            if remaining < 1:
                failures.append("overall Director time budget expired")
                break
            payload = {
                "model": model_id,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": request["user"]},
                ],
                "temperature": 0.45,
                "max_tokens": max_tokens,
                "stream": False,
            }
            try:
                status, data, headers = _post_chat_completion_with_retry(
                    base_url, api_key, payload, min(REQUEST_TIMEOUT_SECONDS, remaining)
                )
            except FreeLLMAPIError as exc:
                failures.append(model_id + ": " + str(exc)[:220])
                attempts.append({"model": model_id, "status": "transport_error"})
                break

            route = _verified_routed_via(headers.get("x-routed-via"))
            if status < 200 or status >= 300:
                message = str((data.get("error") or {}).get("message") or "HTTP " + str(status))
                failures.append(model_id + ": HTTP " + str(status) + " " + message[:180])
                attempts.append({
                    "model": model_id,
                    "status": "http_error",
                    "http_status": status,
                    "routed_via": route or None,
                })
                if status in {401, 403}:
                    raise FreeLLMAPIError(
                        "FreeLLMAPI rejected the temporary inference key or provider configuration."
                    )
                break

            if not route:
                failures.append(model_id + ": response route was missing or not on the anonymous allowlist")
                attempts.append({
                    "model": model_id,
                    "status": "unapproved_route",
                    "routed_via": route or None,
                })
                break

            choices = data.get("choices")
            choice = (
                choices[0]
                if isinstance(choices, list) and choices and isinstance(choices[0], dict)
                else {}
            )
            message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            content = message.get("content")
            if isinstance(content, list):
                content = "\n".join(
                    part if isinstance(part, str) else str(part.get("text") or "")
                    for part in content
                    if isinstance(part, (str, dict))
                )
            finish_reason = str(choice.get("finish_reason") or "")
            if finish_reason == "length":
                attempts.append({
                    "model": model_id,
                    "status": "truncated",
                    "max_tokens": max_tokens,
                    "routed_via": route,
                })
                if not expanded_retry_used:
                    max_tokens = min(EXPANDED_MAX_TOKENS, max_tokens * 2)
                    expanded_retry_used = True
                    continue
                failures.append(
                    model_id + ": response remained truncated after the same-model expanded-token retry"
                )
                break
            if not isinstance(content, str) or not content.strip():
                failures.append(model_id + ": response contained no assistant text")
                attempts.append({"model": model_id, "status": "empty_response", "routed_via": route})
                break

            try:
                plan = _decode_plan(content, story_context=story_context)
            except FreeLLMAPIError as exc:
                failures.append(model_id + ": " + str(exc)[:260])
                attempts.append({"model": model_id, "status": "invalid_plan", "routed_via": route})
                break

            attempts.append({"model": model_id, "status": "accepted", "routed_via": route})
            plan["_director_provider"] = {
                "provider": "freellmapi",
                "model_selection": "live-kilo-zero-price-catalog-with-keyless-fallback",
                "model": model_id,
                "routed_via": route,
                "fallback_attempts": headers.get("x-fallback-attempts"),
                "fallback_trail": headers.get("x-fallback-trail"),
                "attempts": attempts,
                "contract_version": DIRECTOR_CONTRACT_VERSION,
                "tool_access": "disabled",
                "cost_policy": "anonymous-keyless-providers-only",
            }
            return plan

    detail = "; ".join(failures[-8:]) or "No model produced a response."
    raise FreeLLMAPIError("All FreeLLMAPI Director model candidates failed safely: " + detail[:1400])

def _expects_json_response(payload: dict[str, Any], *, has_tools: bool) -> bool:
    """Detect the structured-output contract used by the daily story planner."""
    if has_tools:
        return True
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return False
    prompt = " ".join(
        str(item.get("content") or "")
        for item in messages
        if isinstance(item, dict)
    ).casefold()
    return any(marker in prompt for marker in (
        "return json only",
        "return one json object",
        "return exactly one json object",
        "return a json object",
    ))


def _is_json_object_response(value: str) -> bool:
    """Accept the planner's JSON object (or its explicit skip sentinel), not status text."""
    text_value = str(value or "").strip()
    if text_value.casefold() == "skip":
        return True
    fence = chr(96) * 3
    if text_value.startswith(fence):
        text_value = text_value.split("\n", 1)[-1]
        if text_value.rstrip().endswith(fence):
            text_value = text_value.rstrip()[:-3].strip()
    start = text_value.find("{")
    if start < 0:
        return False
    try:
        decoded, _end = json.JSONDecoder().raw_decode(text_value[start:])
    except json.JSONDecodeError:
        return False
    return isinstance(decoded, dict)


def generate_text_completion(
    payload: dict[str, Any],
    *,
    timeout_seconds: int = TEXT_TOTAL_TIMEOUT_SECONDS,
) -> str:
    """Generate plain JSON/text through the same verified anonymous-only gateway.

    The legacy planner's function-call contract is translated into a JSON-schema
    instruction so anonymous routes do not need tool/function-call support.
    Research and source verification remain in the local evidence-first engine;
    this adapter has no browser, search, shell, or external tool access.
    """
    if not isinstance(payload, dict):
        raise FreeLLMAPIError("Text-planning payload must be an object.")
    if not isinstance(timeout_seconds, int) or timeout_seconds < 1:
        raise FreeLLMAPIError("Text-planning timeout must be a positive integer.")

    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise FreeLLMAPIError("Text-planning payload must contain messages.")
    if any(not isinstance(item, dict) for item in messages):
        raise FreeLLMAPIError("Text-planning messages must be JSON objects.")

    # Re-encode to make a bounded JSON-safe copy without sharing caller state.
    try:
        request_payload = json.loads(json.dumps(payload, ensure_ascii=False))
    except (TypeError, ValueError) as exc:
        raise FreeLLMAPIError("Text-planning payload is not JSON serializable.") from exc

    tools = request_payload.pop("tools", [])
    expects_json = _expects_json_response(request_payload, has_tools=bool(tools))
    tool_choice = request_payload.pop("tool_choice", None)
    request_payload.pop("parallel_tool_calls", None)
    if tools:
        if not isinstance(tools, list) or len(tools) != 1 or not isinstance(tools[0], dict):
            raise FreeLLMAPIError("Only one explicit structured function schema is supported.")
        function = tools[0].get("function")
        if not isinstance(function, dict) or not isinstance(function.get("parameters"), dict):
            raise FreeLLMAPIError("The requested function schema is missing or invalid.")
        chosen_name = (
            tool_choice.get("function", {}).get("name")
            if isinstance(tool_choice, dict)
            else ""
        )
        if chosen_name and chosen_name != function.get("name"):
            raise FreeLLMAPIError("The forced function name does not match the supplied schema.")
        schema_instruction = (
            "The caller requires one structured JSON object for function "
            + str(function.get("name") or "response")
            + ". Function description: "
            + str(function.get("description") or "")
            + ". Return a JSON object matching this schema exactly. Do not return "
            "a function call, markdown fence, explanation, or extra properties.\n"
            + json.dumps(function["parameters"], ensure_ascii=False, separators=(",", ":"))
        )
        first = request_payload["messages"][0]
        if str(first.get("role") or "").casefold() == "system":
            first["content"] = str(first.get("content") or "") + "\n\n" + schema_instruction
        else:
            request_payload["messages"].insert(
                0, {"role": "system", "content": schema_instruction}
            )

    prompt_size = len(json.dumps(request_payload, ensure_ascii=False))
    if prompt_size > 60000:
        raise FreeLLMAPIError("Text-planning prompt exceeded the 60,000-character safety limit.")

    requested_tokens = request_payload.pop(
        "max_completion_tokens",
        request_payload.get("max_tokens", 2000),
    )
    if isinstance(requested_tokens, bool) or not isinstance(requested_tokens, int) or requested_tokens < 1:
        raise FreeLLMAPIError("Text-planning token limit must be a positive integer.")
    requested_tokens = min(requested_tokens, EXPANDED_MAX_TOKENS)
    base_url, candidates, api_key = _load_runtime(text_planning=True)
    failures: list[str] = []
    deadline = time.monotonic() + timeout_seconds

    for model_index, model_id in enumerate(candidates):
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            failures.append("overall text-planning time budget expired")
            break
        remaining_candidates = max(1, len(candidates) - model_index)
        candidate_budget = max(1, remaining // remaining_candidates)
        candidate_deadline = min(deadline, time.monotonic() + candidate_budget)
        max_tokens = requested_tokens
        expanded_retry_used = False
        while True:
            candidate_remaining = int(candidate_deadline - time.monotonic())
            if candidate_remaining < 1:
                failures.append(model_id + ": per-model text-planning time budget expired")
                break
            call_payload = dict(request_payload)
            call_payload["model"] = model_id
            call_payload["max_tokens"] = max_tokens
            try:
                status, data, headers = _post_chat_completion_with_retry(
                    base_url, api_key, call_payload,
                    min(TEXT_REQUEST_TIMEOUT_SECONDS, candidate_remaining)
                )
            except FreeLLMAPIError as exc:
                failures.append(model_id + ": " + str(exc)[:220])
                break

            route = _verified_routed_via(headers.get("x-routed-via"))
            if status < 200 or status >= 300:
                message = str((data.get("error") or {}).get("message") or "HTTP " + str(status))
                failures.append(model_id + ": HTTP " + str(status) + " " + message[:180])
                if status in {401, 403}:
                    raise FreeLLMAPIError(
                        "FreeLLMAPI rejected the temporary inference key or provider configuration."
                    )
                break
            if not route:
                failures.append(model_id + ": response route was missing or not on the anonymous allowlist")
                break

            choices = data.get("choices")
            choice = (
                choices[0]
                if isinstance(choices, list) and choices and isinstance(choices[0], dict)
                else {}
            )
            message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            content = message.get("content")
            if isinstance(content, list):
                content = "\n".join(
                    part if isinstance(part, str) else str(part.get("text") or "")
                    for part in content
                    if isinstance(part, (str, dict))
                )
            if str(choice.get("finish_reason") or "") == "length":
                if not expanded_retry_used and max_tokens < EXPANDED_MAX_TOKENS:
                    max_tokens = min(EXPANDED_MAX_TOKENS, max_tokens * 2)
                    expanded_retry_used = True
                    continue
                failures.append(model_id + ": text response remained truncated")
                break
            if isinstance(content, str) and content.strip():
                content = content.strip()
                if expects_json and not _is_json_object_response(content):
                    preview = " ".join(content.split())[:140]
                    failures.append(
                        model_id + ": response was not the required JSON object"
                        + (" (preview: " + preview + ")" if preview else "")
                    )
                    break
                return content
            failures.append(model_id + ": response contained no assistant text")
            break

    detail = "; ".join(failures[-8:]) or "No model produced a response."
    raise FreeLLMAPIError(
        "All FreeLLMAPI text-planning model candidates failed safely: " + detail[:1400]
    )

