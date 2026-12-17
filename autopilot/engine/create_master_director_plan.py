"""Source-verified Master Creative Director job for GitHub Actions.

This command validates one ready queue story with the same publisher and
narration gates used by scheduled production, then asks the selected AI provider for
the v3 director plan. It writes a director plan and a per-shot procedural
brief only; it never renders or publishes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from copilot_director_provider import (  # noqa: E402
    CopilotDirectorError,
    generate_director_plan,
    write_director_plan,
)
from run_daily_plan import validate_and_enrich_plan  # noqa: E402
from slot_registry import SLOT_CATALOG, SlotContractError, load_daily_batch  # noqa: E402


class DirectorJobError(RuntimeError):
    """Raised when the verified story cannot receive a production-ready plan."""


def _read_ready_story(batch_path: Path, slot_id: str) -> tuple[dict[str, Any], list[dict[str, Any]], str, str]:
    if slot_id not in SLOT_CATALOG:
        raise DirectorJobError(f"Unknown canonical slot ID: {slot_id!r}.")
    try:
        batch_bytes = batch_path.read_bytes()
        payload = json.loads(batch_bytes.decode("utf-8"))
        batch_date = str(payload.get("production_date") or "")
        plans = load_daily_batch(batch_path, expected_date=batch_date)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SlotContractError, AttributeError) as exc:
        raise DirectorJobError("Daily batch could not be validated: " + str(exc)) from exc

    selected = next((dict(item) for item in plans if item.get("slot_id") == slot_id), None)
    if selected is None:
        raise DirectorJobError(f"Batch does not contain slot {slot_id!r}.")
    if str(selected.get("slot_status") or "ready").strip().casefold() != "ready":
        reason = str(selected.get("blocked_reason") or "the slot is marked blocked.")
        raise DirectorJobError("Selected story is blocked: " + reason[:500])
    batch_sha256 = hashlib.sha256(batch_bytes).hexdigest()
    return selected, plans, batch_date, batch_sha256


def _build_procedural_stagecraft_brief(
    director_plan: dict[str, Any],
    *,
    batch_date: str,
    slot_id: str,
    batch_sha256: str,
) -> dict[str, Any]:
    """Summarize the executable scene instructions; request no generated image assets."""
    shots = []
    for shot in director_plan["storyboard"]["shots"]:
        shots.append({
            "shot_id": shot["id"],
            "start_seconds": shot["start_seconds"],
            "end_seconds": shot["end_seconds"],
            "purpose": shot["purpose"],
            "setting": shot["setting"],
            "visual_subject": shot["visual_subject"],
            "camera": dict(shot["camera"]),
            "environment": dict(shot["procedural_scene"]),
            "character_action": dict(shot["character_action"]),
            "graphic_data": dict(shot["graphic_data"]) if shot.get("graphic_data") else None,
            "animation": dict(shot["animation"]),
            "transition_to_next": shot["transition_to_next"],
            "narration_cue": shot["narration_cue"],
            "music_cue": shot["music_cue"],
        })
    return {
        "schema_version": 2,
        "status": "procedural_scene_plan_ready",
        "production_date": batch_date,
        "slot_id": slot_id,
        "batch_sha256": batch_sha256,
        "director_contract_version": director_plan.get("_director_provider", {}).get("contract_version"),
        "render_mode": "procedural_2d",
        "visual_concept": director_plan["visual_concept"],
        "shot_count": len(shots),
        "shots": shots,
        "asset_policy": {
            "mode": "procedural_vectors_and_articulated_rig",
            "generated_scene_images": 0,
            "generated_transparent_cutouts": 0,
            "environment_renderer": "procedural SVG + Motion",
            "character_renderer": "source-aligned full-body articulated Violin Prince rig with six leg segments, two arm chains, four three-joint finger chains, and attached violin/bow props",
            "static_image_fallback_allowed": False,
        },
        "note": (
            "The shot instructions are executed directly by Motion + HyperFrames. "
            "No image-generation provider or generated background/cutout pictures are required."
        ),
    }


def create_master_director_plan(
    batch_path: str | Path,
    slot_id: str,
    output_dir: str | Path,
    *,
    preferences: dict[str, Any] | None = None,
    provider: str = "copilot",
) -> dict[str, Any]:
    """Verify one rolling queue story, generate its director plan, and save artifacts."""
    selected, _plans, batch_date, batch_sha256 = _read_ready_story(
        Path(batch_path).expanduser(),
        slot_id,
    )
    try:
        verified_plan, verified_sources = validate_and_enrich_plan(selected)
    except Exception as exc:
        raise DirectorJobError(
            "The selected story did not pass the existing source, exact-quote, narration and coherence checks: "
            + str(exc)[:900]
        ) from exc

    source_context = {
        "topic": str(verified_plan.get("topic") or verified_plan.get("core_claim") or ""),
        "title": str(verified_plan.get("title") or ""),
        "hook": str(verified_plan.get("hook") or ""),
        "core_claim": str(verified_plan.get("core_claim") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
        "verified_sources": verified_sources,
        "evidence_mode": str(verified_plan.get("evidence_mode") or "news"),
        "content_origin": str(verified_plan.get("content_origin") or "source_verified_current_story"),
        "target_duration_seconds": verified_plan.get("target_duration_seconds"),
        "rendering_intent": "scheduled_public_production",
    }
    selected_provider = str(provider or "copilot").strip().casefold()
    if selected_provider == "copilot":
        generate_provider = generate_director_plan
        provider_error = CopilotDirectorError
        provider_label = "GitHub Copilot"
    elif selected_provider == "freellmapi":
        from freellmapi_director_provider import (  # noqa: E402
            FreeLLMAPIError,
            generate_director_plan as generate_freellmapi_director_plan,
        )
        generate_provider = generate_freellmapi_director_plan
        provider_error = FreeLLMAPIError
        provider_label = "FreeLLMAPI"
    else:
        raise DirectorJobError("Unsupported Master Director provider: " + selected_provider)

    try:
        director_plan = generate_provider(
            source_context,
            creator_preferences=preferences,
        )
    except provider_error as exc:
        raise DirectorJobError(provider_label + " Master Director failed: " + str(exc)) from exc

    provider_metadata = director_plan.get("_director_provider")
    contract_version = str((provider_metadata or {}).get("contract_version") or "")
    if contract_version != "violin-prince-master-director-v3":
        raise DirectorJobError(
            provider_label + " returned a director plan from an unexpected contract version; expected v3."
        )

    if director_plan.get("render_mode") != "procedural_2d":
        raise DirectorJobError(
            provider_label + " Master Director v3 must return render_mode='procedural_2d'; "
            "image-layer plans are not accepted by this renderer."
        )

    director_plan["production_context"] = {
        "production_date": batch_date,
        "slot_id": slot_id,
        "production_identity": batch_date + ":" + slot_id,
        "batch_sha256": batch_sha256,
        "original_title": str(verified_plan.get("title") or ""),
        "topic": str(verified_plan.get("topic") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
        "source_ids": [str(source.get("source_id") or "") for source in verified_sources],
        "source_publishers": sorted({
            str(source.get("publisher_domain") or "")
            for source in verified_sources
            if source.get("publisher_domain")
        }),
        "evidence_mode": str(verified_plan.get("evidence_mode") or "news"),
        "content_origin": str(verified_plan.get("content_origin") or "source_verified_current_story"),
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "research_gate": (
            "passed_existing_authoritative_evergreen_reference_quote_narration_and_story_coherence_checks"
            if verified_plan.get("evidence_mode") == "evergreen_reference"
            and verified_plan.get("content_origin") == "ai_original_evergreen_explainer"
            else "passed_existing_two_publisher_quote_narration_and_story_coherence_checks"
        ),
    }

    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    plan_path = write_director_plan(
        director_plan,
        destination / "master-director-plan.json",
    )
    brief = _build_procedural_stagecraft_brief(
        director_plan,
        batch_date=batch_date,
        slot_id=slot_id,
        batch_sha256=batch_sha256,
    )
    brief_path = destination / "procedural-stagecraft-brief.json"
    temporary = brief_path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(brief, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(brief_path)

    summary = {
        "status": "director_plan_created",
        "production_date": batch_date,
        "slot_id": slot_id,
        "title": str(verified_plan.get("title") or ""),
        "storyboard_duration_seconds": director_plan["storyboard"]["duration_seconds"],
        "shot_count": len(director_plan["storyboard"]["shots"]),
        "visual_concept": director_plan["visual_concept"]["concept_name"],
        "director_provider": (director_plan.get("_director_provider") or {}).get("provider", selected_provider),
        "director_model": (director_plan.get("_director_provider") or {}).get("model"),
        "palette": director_plan["visual_concept"]["palette"],
        "source_count": len(verified_sources),
        "master_director_plan": str(plan_path),
        "procedural_stagecraft_brief": str(brief_path),
        "rendered": False,
        "published": False,
        "next_dependency": "render_and_inspect_procedural_preview_then_obtain_creator_approval",
    }
    print("MASTER_DIRECTOR_RESULT=" + json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a source-verified procedural Master Creative Director v3 plan with a selected AI provider."
    )
    parser.add_argument("--batch", required=True, help="Path to the immutable four-slot daily batch JSON.")
    parser.add_argument("--slot-id", required=True, choices=tuple(SLOT_CATALOG))
    parser.add_argument("--output-dir", default="work/master-director")
    parser.add_argument(
        "--provider",
        choices=("copilot", "freellmapi"),
        default=os.environ.get("MASTER_DIRECTOR_PROVIDER", "copilot").strip().casefold(),
        help="AI provider for the Director plan; defaults to the existing Copilot route.",
    )
    args = parser.parse_args()
    try:
        create_master_director_plan(
            args.batch,
            args.slot_id,
            args.output_dir,
            provider=args.provider,
        )
        return 0
    except Exception as exc:
        print("Master Creative Director stopped safely: " + str(exc)[:1200], file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
