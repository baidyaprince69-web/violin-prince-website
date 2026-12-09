#!/usr/bin/env python3
"""Build one unattended, evidence-first four-slot Global Director batch.

This job prepares plans only. It never renders, publishes, or changes approval
records. Research is collected once, each slot uses a distinct verified source
group, and each ready story receives a validated procedural Master Director plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import run as engine  # noqa: E402
from freellmapi_director_provider import generate_director_plan  # noqa: E402
from master_creative_director import DIRECTOR_CONTRACT_VERSION  # noqa: E402
from run_daily_plan import validate_and_enrich_plan  # noqa: E402
from scheduled_story_builder import SLOT_STORY_TYPES, _build_ready_plan, _performance_recording_path  # noqa: E402
from slot_registry import SLOT_CATALOG, SlotContractError, load_daily_batch  # noqa: E402

TIMEZONE = "Asia/Kolkata"

SLOT_GROUP_ANCHORS = {
    "music-secrets": (
        "violin", "viola", "cello", "fiddle", "soundpost", "acoustic",
        "acoustics", "instrument", "resonance", "vibration", "string",
        "timbre", "luthier", "bridge", "bow",
    ),
    "production-tech": (
        "audio", "djay", "tracksense", "sampling", "sample rate",
        "digital audio", "plugin", "daw", "recording", "production",
        "mixing", "mastering", "sound design", "music technology",
    ),
    "melody-stories": (
        "melody", "melodic", "contour", "composition", "composer",
        "harmony", "harmonic", "chord", "phrase", "motif", "songwriting",
        "arrangement", "pitch", "interval", "cadence", "counterpoint",
        "music theory", "musical theme",
    ),
}


def story_group_matches_slot(slot_id: str, group: dict[str, Any]) -> bool:
    """Keep verified story groups aligned with the editorial purpose of each slot."""
    anchors = SLOT_GROUP_ANCHORS.get(str(slot_id))
    if not anchors:
        return True
    text_parts = [str(group.get("topic_hint") or "")]
    for source in group.get("sources", []):
        if isinstance(source, dict):
            text_parts.append(str(source.get("title") or ""))
    searchable = " ".join(text_parts).casefold()
    return any(anchor in searchable for anchor in anchors)


class GlobalDirectorBatchError(RuntimeError):
    """Raised when the batch cannot be created without risking a duplicate."""


def _blocked_plan(production_date: str, slot_id: str, reason: str) -> dict[str, Any]:
    return {
        "production_date": production_date,
        "slot_id": slot_id,
        "slot_status": "blocked",
        "blocked_reason": str(reason).strip()[:1200]
        or "Global Director could not complete this slot safely.",
    }


def _empty_batch(production_date: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "production_date": production_date,
        "generation_mode": "unattended_global_director",
        "plans": [
            _blocked_plan(
                production_date,
                slot_id,
                "Global Director batch generation has not completed; this slot is not eligible to publish.",
            )
            for slot_id in SLOT_CATALOG
        ],
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _commit_paths(root: Path, paths: list[Path], message: str, *, dry_run: bool) -> None:
    """Persist a durable claim before network research, then persist the final batch."""
    if dry_run:
        return
    relative_paths = [str(path.relative_to(root)) for path in paths]
    subprocess.run(["git", "add", "--", *relative_paths], cwd=root, check=True)
    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=root,
        check=False,
    )
    if staged.returncode == 0:
        return
    if staged.returncode != 1:
        raise GlobalDirectorBatchError("Could not inspect staged Global Director records.")
    subprocess.run(
        [
            "git", "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", message,
        ],
        cwd=root,
        check=True,
    )
    last_error = ""
    for _attempt in range(3):
        subprocess.run(["git", "fetch", "origin", "main"], cwd=root, check=True)
        rebased = subprocess.run(
            [
                "git",
                "-c", "user.name=github-actions[bot]",
                "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "rebase", "origin/main",
            ],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        )
        if rebased.returncode != 0:
            subprocess.run(["git", "rebase", "--abort"], cwd=root, check=False)
            raise GlobalDirectorBatchError(
                "Could not rebase Global Director records: " + (rebased.stderr or "")[-1000:]
            )
        pushed = subprocess.run(
            ["git", "push", "origin", "HEAD:main"],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        )
        if pushed.returncode == 0:
            return
        last_error = pushed.stderr or pushed.stdout
    raise GlobalDirectorBatchError(
        "Could not push Global Director records after three attempts: " + str(last_error)[-1000:]
    )


def _director_for_plan(
    plan: dict[str, Any],
    *,
    production_date: str,
    slot_id: str,
) -> dict[str, Any]:
    verified_plan, verified_sources = validate_and_enrich_plan(plan)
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
        "slot_id": slot_id,
        "content_category": SLOT_CATALOG[slot_id],
    }
    director = generate_director_plan(source_context)
    if director.get("render_mode") != "procedural_2d":
        raise GlobalDirectorBatchError(
            "Master Director must return render_mode='procedural_2d'; static-image plans are not accepted."
        )
    provider = director.get("_director_provider")
    if not isinstance(provider, dict) or provider.get("provider") != "freellmapi":
        raise GlobalDirectorBatchError("Master Director provider provenance is missing or unexpected.")
    if str(provider.get("contract_version") or "") != DIRECTOR_CONTRACT_VERSION:
        raise GlobalDirectorBatchError("Master Director contract version does not match the renderer.")

    director["production_binding"] = {
        "production_date": production_date,
        "slot_id": slot_id,
        "title": str(verified_plan.get("title") or ""),
        "topic": str(verified_plan.get("topic") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
    }
    # The caller marks the daily slot as Global Director-authored; the renderer
    # assigns its own trusted provider marker rather than trusting model output.
    return director


def mark_interrupted_batch(
    root: str | Path,
    *,
    production_date: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Make an unfinished run safely resumable without discarding ready slots."""
    root = Path(root).resolve()
    try:
        if datetime.strptime(production_date, "%Y-%m-%d").date().isoformat() != production_date:
            raise ValueError("not canonical")
    except ValueError as exc:
        raise GlobalDirectorBatchError("production_date must use canonical YYYY-MM-DD.") from exc

    batch_path = root / ".autopilot" / "daily-batches" / f"{production_date}.json"
    run_path = root / ".autopilot" / "global-director-runs" / f"{production_date}.json"
    if not run_path.is_file():
        return {"status": "no_active_run", "production_date": production_date}
    try:
        run_record = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GlobalDirectorBatchError("Could not read the Global Director run ledger safely: " + str(exc)) from exc
    if not isinstance(run_record, dict):
        raise GlobalDirectorBatchError("The Global Director run ledger must contain one JSON object.")
    if str(run_record.get("status") or "") != "researching":
        return {
            "status": "unchanged",
            "production_date": production_date,
            "reason": "The run ledger is no longer marked researching.",
        }

    plans = load_daily_batch(batch_path, expected_date=production_date)
    completed_slots = {
        str(value) for value in run_record.get("completed_slot_ids", [])
        if str(value) in SLOT_CATALOG
    }
    ready_slots = [
        str(plan["slot_id"]) for plan in plans
        if plan.get("slot_status") == "ready"
    ]
    blocked_slots = [
        str(plan["slot_id"]) for plan in plans
        if plan.get("slot_status") != "ready"
    ]
    for plan in plans:
        slot_id = str(plan.get("slot_id") or "")
        if slot_id in blocked_slots and slot_id not in completed_slots:
            plan["blocked_reason"] = (
                "This slot had not completed before the previous generation attempt ended; "
                "it is eligible for the next recovery attempt."
            )

    batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
    batch_payload["plans"] = plans
    _write_json(batch_path, batch_payload)

    run_record.update({
        "status": "interrupted",
        "interrupted_at": datetime.now(ZoneInfo("UTC")).isoformat(),
        "interruption_reason": (
            "The generation step ended before all four slots completed. "
            "Ready slot plans are preserved; unfinished slots may be retried."
        ),
        "ready_slots": ready_slots,
        "blocked_slots": blocked_slots,
        "completed_slot_ids": sorted(completed_slots),
        "uncompleted_slot_ids": [slot for slot in SLOT_CATALOG if slot not in completed_slots],
        "batch_sha256": hashlib.sha256(batch_path.read_bytes()).hexdigest(),
        "rendered": False,
        "published": False,
    })
    _write_json(run_path, run_record)
    _commit_paths(
        root,
        [batch_path, run_path],
        f"Mark Global Director batch {production_date} interrupted and resumable",
        dry_run=dry_run,
    )
    return {
        "status": "interrupted",
        "production_date": production_date,
        "ready_slots": len(ready_slots),
        "blocked_slots": blocked_slots,
        "resumable": True,
    }


def build_global_director_batch(
    root: str | Path,
    *,
    production_date: str,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    root = Path(root).resolve()
    try:
        if datetime.strptime(production_date, "%Y-%m-%d").date().isoformat() != production_date:
            raise ValueError("not canonical")
    except ValueError as exc:
        raise GlobalDirectorBatchError("production_date must use canonical YYYY-MM-DD.") from exc

    if os.environ.get("AUTOPILOT_TEXT_PROVIDER", "").strip().casefold() != "freellmapi":
        raise GlobalDirectorBatchError(
            "Global Director batch requires AUTOPILOT_TEXT_PROVIDER=freellmapi; Copilot is not used."
        )
    if os.environ.get("MASTER_DIRECTOR_PROVIDER", "").strip().casefold() not in {"", "freellmapi"}:
        raise GlobalDirectorBatchError("Global Director batch does not permit a non-FreeLLMAPI Director provider.")

    batch_path = root / ".autopilot" / "daily-batches" / f"{production_date}.json"
    run_path = root / ".autopilot" / "global-director-runs" / f"{production_date}.json"
    previous_run_record: dict[str, Any] = {}
    existing_plans: list[dict[str, Any]] = []
    recovery_reason = ""

    if batch_path.exists():
        try:
            existing_batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
            if not isinstance(existing_batch_payload, dict):
                raise SlotContractError("Existing daily batch must be one JSON object.")
            existing_plans = load_daily_batch(batch_path, expected_date=production_date)
        except (SlotContractError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {
                "status": "invalid_batch_preserved",
                "production_date": production_date,
                "ready_slots": 0,
                "reason": "The existing batch failed its contract and was preserved for manual reconciliation: " + str(exc)[:500],
            }

        ready_count = sum(1 for item in existing_plans if item.get("slot_status", "ready") == "ready")
        blocked_count = len(SLOT_CATALOG) - ready_count
        if ready_count == len(SLOT_CATALOG):
            return {
                "status": "existing_batch_preserved",
                "production_date": production_date,
                "ready_slots": ready_count,
                "reason": "All four slots already contain valid ready plans; the generator will not replace them.",
            }

        if run_path.exists():
            try:
                previous_run_record = json.loads(run_path.read_text(encoding="utf-8"))
                if not isinstance(previous_run_record, dict):
                    raise ValueError("run record must be one JSON object")
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "The existing run ledger could not be read safely; refusing to repeat research: " + str(exc)[:500],
                }

            previous_status = str(previous_run_record.get("status") or "")
            if previous_status == "researching":
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "A previous durable run claim is still marked researching; inspect its ledger before retrying.",
                }
            if previous_status not in {"completed_with_blocked_slots", "interrupted"}:
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "The existing run ledger is not a completed or safely interrupted attempt; refusing to replace its batch.",
                }
            recovery_reason = (
                "Retry only unfinished slots from an interrupted Global Director attempt; existing ready slots are retained."
                if previous_status == "interrupted"
                else "Retry only blocked slots from a completed Global Director attempt; existing ready slots are retained."
            )
        elif ready_count:
            return {
                "status": "existing_batch_preserved",
                "production_date": production_date,
                "ready_slots": ready_count,
                "reason": "The batch contains ready plans but has no matching run ledger; it is preserved rather than partially replaced.",
            }
        else:
            recovery_reason = "The existing batch contains no ready slots and has no run ledger; retrying its blocked slots with fresh research."

        batch = existing_batch_payload
    else:
        if run_path.exists():
            return {
                "status": "reconciliation_required",
                "production_date": production_date,
                "reason": "A durable Global Director run claim exists without its daily batch; refusing to repeat research or generation.",
            }
        batch = _empty_batch(production_date)

    now = now or datetime.now(ZoneInfo(TIMEZONE))
    attempt_history = previous_run_record.get("attempt_history", [])
    if not isinstance(attempt_history, list):
        attempt_history = []
    if previous_run_record:
        attempt_history.append({
            "attempt_number": previous_run_record.get("attempt_number", 1),
            "status": previous_run_record.get("status"),
            "started_at": previous_run_record.get("started_at"),
            "completed_at": previous_run_record.get("completed_at"),
            "blocked_slots": previous_run_record.get("blocked_slots", []),
            "batch_sha256": previous_run_record.get("batch_sha256", ""),
        })
    attempt_number = int(previous_run_record.get("attempt_number", 0) or 0) + 1
    run_record: dict[str, Any] = {
        "schema_version": 1,
        "production_date": production_date,
        "status": "researching",
        "attempt_number": attempt_number,
        "started_at": now.isoformat(),
        "generation_mode": "unattended_global_director",
        "text_provider": "freellmapi",
        "master_director_provider": "freellmapi",
        "cost_policy": "anonymous_keyless_providers_only_live_zero_price_catalog",
        "copilot_dependency": False,
        "publishing_enabled": False,
    }
    if attempt_history:
        run_record["attempt_history"] = attempt_history[-10:]
    if recovery_reason:
        run_record["recovery_reason"] = recovery_reason

    _write_json(batch_path, batch)
    _write_json(run_path, run_record)
    _commit_paths(
        root, [batch_path, run_path],
        f"Claim Global Director batch {production_date} attempt {attempt_number}",
        dry_run=dry_run,
    )

    workspace = root / "work" / "global-director" / production_date
    engine.WORK = workspace / "work"
    engine.OUT = workspace / "output"
    engine.IMAGES = workspace / "images"
    engine.WORK.mkdir(parents=True, exist_ok=True)

    all_topics = engine.all_researched_topics()
    recent_topics = list(all_topics[-12:])
    if previous_run_record:
        # A discovered or source-verified group is not a used story until its
        # slot reaches ready. Director failures must not permanently consume
        # evergreen topics that can be retried on the next batch attempt.
        ready_group_ids = {
            str(slot.get("source_group_id") or "").strip()
            for slot in previous_run_record.get("slots", [])
            if isinstance(slot, dict)
            and str(slot.get("status") or "").casefold() in {"ready", "published"}
            and str(slot.get("source_group_id") or "").strip()
        }
        for group in previous_run_record.get("story_groups", []):
            if not isinstance(group, dict):
                continue
            group_id = str(group.get("group_id") or "").strip()
            prior_hint = str(group.get("topic_hint") or "").strip()
            if group_id in ready_group_ids and prior_hint:
                recent_topics.append(prior_hint)
    for existing_plan in existing_plans:
        if existing_plan.get("slot_status", "ready") == "ready":
            for field in ("topic", "core_claim", "title"):
                value = str(existing_plan.get(field) or "").strip()
                if value:
                    recent_topics.append(value)
    recent_topics = list(dict.fromkeys(recent_topics))
    run_record["existing_topic_count"] = len(all_topics)
    run_record["excluded_recent_topic_count"] = len(recent_topics)
    raw_research: list[dict[str, Any]] = []
    research_items: list[dict[str, Any]] = []
    story_groups: list[dict[str, Any]] = []
    discovery_error = ""

    try:
        engine.reset_gdelt_rate_limit_state()
        engine.log(f"Global Director research started for {production_date}.")
        raw_research = engine.research()
        from select_public_queue import _same_story_topic

        for item in raw_research:
            if not isinstance(item, dict):
                continue
            headline = str(item.get("title") or item.get("headline") or "").strip()
            if headline and any(_same_story_topic(headline, old) for old in recent_topics):
                continue
            research_items.append(item)

        discovered = engine.discover_source_first_story_groups(
            research_items,
            max_seed_queries=5,
            max_phrases=5,
            as_of=now,
        )
        for group in discovered:
            topic_hint = str(group.get("topic_hint") or "").strip()
            if topic_hint and any(_same_story_topic(topic_hint, old) for old in all_topics):
                continue
            story_groups.append(group)
        if not story_groups:
            discovery_error = (
                "Current-news research found no eligible story groups; the original evergreen AI explainer "
                "fallback will be considered separately for each non-performance slot."
            )
            engine.log(discovery_error)
    except Exception as exc:
        discovery_error = str(exc).strip()[:1000] or exc.__class__.__name__
        engine.log("Current-news discovery failed; trying the evergreen AI explainer path where permitted: " + discovery_error)

    def history_group_record(group: dict[str, Any]) -> dict[str, Any]:
        return {
            "group_id": group.get("group_id"),
            "topic_hint": group.get("topic_hint"),
            "evidence_mode": group.get("evidence_mode", "news"),
            "source_ids": group.get("source_ids", []),
            "publisher_families": group.get("publisher_families", []),
            "sources": [
                {
                    "title": source.get("title"),
                    "url": source.get("url"),
                    "publisher_domain": source.get("publisher_domain"),
                    "published_at": source.get("published_at") or source.get("date"),
                }
                for source in group.get("sources", [])
            ],
        }

    history_groups = [history_group_record(group) for group in story_groups]
    used_group_ids: set[str] = {
        str((item.get("source_group") or {}).get("group_id"))
        for item in existing_plans
        if item.get("slot_status", "ready") == "ready"
        and isinstance(item.get("source_group"), dict)
        and (item.get("source_group") or {}).get("group_id")
    }
    slot_results: list[dict[str, Any]] = []
    checkpoint_commit_errors: list[str] = []

    def persist_slot_progress() -> None:
        """Publish each completed slot immediately so later work cannot hide it."""
        completed_slot_ids = [item["slot_id"] for item in slot_results]
        ready_slot_ids = [item["slot_id"] for item in slot_results if item["status"] == "ready"]
        blocked_slot_ids = [item["slot_id"] for item in slot_results if item["status"] != "ready"]
        run_record.update({
            "status": "researching",
            "progress_updated_at": datetime.now(ZoneInfo("UTC")).isoformat(),
            "research_item_count": len(raw_research),
            "eligible_research_item_count": len(research_items),
            "evergreen_ai_story_count": sum(
                1 for item in slot_results if item.get("evidence_mode") == "evergreen_reference"
            ),
            "current_news_discovery_note": discovery_error,
            "verified_story_group_count": len(story_groups),
            "selected_story_group_ids": sorted(used_group_ids),
            "completed_slot_ids": completed_slot_ids,
            "ready_slots": ready_slot_ids,
            "blocked_slots": blocked_slot_ids,
            "research_items": [
                {
                    "title": item.get("title") or item.get("headline") or "",
                    "url": item.get("url") or item.get("link") or "",
                    "publisher_domain": item.get("publisher_domain") or item.get("domain") or "",
                    "published_at": item.get("published_at") or item.get("published") or item.get("date") or "",
                }
                for item in research_items if isinstance(item, dict)
            ],
            "story_groups": history_groups,
            "slots": slot_results,
            "rendered": False,
            "published": False,
        })
        _write_json(batch_path, batch)
        run_record["batch_sha256"] = hashlib.sha256(batch_path.read_bytes()).hexdigest()
        if checkpoint_commit_errors:
            run_record["checkpoint_commit_errors"] = list(checkpoint_commit_errors[-4:])
        else:
            run_record.pop("checkpoint_commit_errors", None)
        _write_json(run_path, run_record)
        try:
            _commit_paths(
                root,
                [batch_path, run_path],
                f"Checkpoint Global Director batch {production_date} after {slot_results[-1]['slot_id']}",
                dry_run=dry_run,
            )
        except Exception as exc:
            error = str(exc).strip() or exc.__class__.__name__
            checkpoint_commit_errors.append(error[:700])
            run_record["checkpoint_commit_errors"] = list(checkpoint_commit_errors[-4:])
            _write_json(run_path, run_record)
            engine.log(
                "Slot checkpoint was written locally but could not yet be pushed; "
                "remaining slots will continue: " + error[:220]
            )


    for slot_id in SLOT_CATALOG:
        existing_plan = next(
            (item for item in batch.get("plans", []) if item.get("slot_id") == slot_id),
            None,
        )
        if existing_plan and existing_plan.get("slot_status", "ready") == "ready":
            slot_results.append({
                "slot_id": slot_id,
                "status": "ready",
                "title": str(existing_plan.get("title") or ""),
                "source_group_id": str((existing_plan.get("source_group") or {}).get("group_id") or ""),
                "source_count": len(existing_plan.get("sources", [])),
                "preserved_existing_plan": True,
            })
            persist_slot_progress()
            continue

        slot_workspace = workspace / slot_id
        engine.WORK = slot_workspace / "work"
        engine.OUT = slot_workspace / "output"
        engine.IMAGES = slot_workspace / "images"
        engine.WORK.mkdir(parents=True, exist_ok=True)
        available_groups = [
            group for group in story_groups
            if str(group.get("group_id") or "") not in used_group_ids
            and story_group_matches_slot(slot_id, group)
        ]
        evidence_mode = "news"
        slot_research_items = research_items
        allowed_story_types = SLOT_STORY_TYPES[slot_id]
        news_plan_error = ""

        def build_evergreen_fallback_plan() -> dict[str, Any]:
            nonlocal slot_research_items, evidence_mode, allowed_story_types, available_groups

            # Try repository-prepared source-backed topics before spending a
            # model request inventing a topic with no references attached.
            seed_candidates: list[dict[str, Any]] = engine.curated_evergreen_story_seeds(
                slot_id,
                recent_topics=recent_topics,
            )
            if not seed_candidates:
                try:
                    generated_seed = engine.generate_evergreen_story_seed(
                        slot_id,
                        allowed_story_types,
                        recent_topics=recent_topics,
                    )
                    seed_candidates.append(generated_seed)
                except Exception as seed_error:
                    engine.log(
                        f"AI evergreen seed unavailable for {slot_id}; no curated topic remained: "
                        + str(seed_error)[:220]
                    )

            # These are topic leads only: every article page and every factual
            # narration sentence still has to pass the local evidence checks.
            if not seed_candidates:
                raise GlobalDirectorBatchError(
                    f"No distinct curated evergreen reference topic remains for {slot_id}."
                )

            candidate_failures: list[str] = []
            for seed in seed_candidates:
                try:
                    reference_leads = [
                        {
                            "title": str(reference.get("title") or ""),
                            "url": str(reference.get("url") or ""),
                            "source_feed": "curated evergreen reference",
                            "link_type": "discovery_lead",
                        }
                        for reference in seed.get("reference_urls", [])
                        if isinstance(reference, dict)
                        and str(reference.get("url") or "").startswith(("https://", "http://"))
                    ]
                    if reference_leads:
                        expanded_references = engine.enrich_source_evidence(reference_leads)
                    else:
                        expanded_references = engine.research_story_sources(
                            seed,
                            [],
                            max_phrases=4,
                        )

                    try:
                        evergreen_group = engine.build_evergreen_reference_story_group(
                            seed["topic"],
                            expanded_references,
                            as_of=now,
                        )
                    except Exception as first_group_error:
                        # A failed direct-page verification gets one bounded search
                        # expansion. Already verified pages are retained and deduped.
                        expanded = engine.research_story_sources(
                            seed,
                            expanded_references,
                            max_phrases=2,
                        )
                        seen_urls = {
                            str(item.get("url") or "").strip()
                            for item in expanded_references
                            if isinstance(item, dict)
                        }
                        expanded_references.extend(
                            item for item in expanded
                            if isinstance(item, dict)
                            and str(item.get("url") or "").strip()
                            and str(item.get("url") or "").strip() not in seen_urls
                        )
                        evergreen_group = engine.build_evergreen_reference_story_group(
                            seed["topic"],
                            expanded_references,
                            as_of=now,
                        )

                    plan = _build_ready_plan(
                        slot_id,
                        production_date,
                        expanded_references,
                        [evergreen_group],
                        recent_topics,
                        now,
                        evidence_mode="evergreen_reference",
                        allowed_story_types_override=(str(seed["story_type"]),),
                    )
                    available_groups = [evergreen_group]
                    story_groups.append(evergreen_group)
                    history_groups.append(history_group_record(evergreen_group))
                    slot_research_items = expanded_references
                    evidence_mode = "evergreen_reference"
                    allowed_story_types = (str(seed["story_type"]),)
                    research_items.extend(
                        item for item in expanded_references
                        if isinstance(item, dict)
                        and not any(
                            str(existing.get("url") or "") == str(item.get("url") or "")
                            for existing in research_items
                        )
                    )
                    engine.log(
                        f"Using source-verified AI-original evergreen explainer for {slot_id}: "
                        f"{seed['topic']} ({len(evergreen_group.get('sources', []))} verified reference page(s))"
                    )
                    return plan
                except Exception as candidate_error:
                    message = str(candidate_error).strip() or candidate_error.__class__.__name__
                    candidate_failures.append(message[:420])
                    engine.log(
                        f"Evergreen reference candidate rejected for {slot_id}: {message[:220]}"
                    )

            raise GlobalDirectorBatchError(
                "No evergreen reference candidate passed for " + slot_id + ": "
                + " | ".join(candidate_failures[-3:])
            )

        try:
            if slot_id == "real-performance":
                recording = _performance_recording_path()
                if not recording.is_file():
                    raise GlobalDirectorBatchError(
                        "Real Performance remains creator-recording-only. Add the actual PCM violin take; "
                        "AI-generated narration or artwork cannot substitute for your performance."
                    )
                engine._validate_creator_violin_recording(recording)

            if not available_groups:
                plan = build_evergreen_fallback_plan()
            else:
                try:
                    plan = _build_ready_plan(
                        slot_id,
                        production_date,
                        slot_research_items,
                        available_groups,
                        recent_topics,
                        now,
                    )
                except Exception as current_news_exc:
                    news_plan_error = (
                        str(current_news_exc).strip()
                        or current_news_exc.__class__.__name__
                    )
                    engine.log(
                        f"Current-news plan was not accepted for {slot_id}; "
                        "trying an AI-original evergreen explainer: " + news_plan_error[:220]
                    )
                    plan = build_evergreen_fallback_plan()
            group_id = str((plan.get("source_group") or {}).get("group_id") or "")
            if not group_id or group_id not in {str(item.get("group_id") or "") for item in available_groups}:
                raise GlobalDirectorBatchError("Story planner did not bind the story to a remaining verified source group.")
            used_group_ids.add(group_id)
            topic = str(plan.get("topic") or plan.get("core_claim") or "").strip()
            title = str(plan.get("title") or "").strip()
            if not topic or not title:
                raise GlobalDirectorBatchError("Story planner returned an empty topic or title.")
            if any(
                _same_story_topic(topic, previous)
                for previous in recent_topics
            ):
                raise GlobalDirectorBatchError("Story topic duplicates a prior batch or another slot.")
            director = _director_for_plan(
                plan,
                production_date=production_date,
                slot_id=slot_id,
            )
            plan["director_origin"] = "unattended_global_director"
            plan["master_director_plan"] = director
            plan["slot_status"] = "ready"
            plan.pop("blocked_reason", None)
            batch["plans"] = [
                plan if item["slot_id"] == slot_id else item
                for item in batch["plans"]
            ]
            recent_topics.extend([topic, title])
            slot_results.append({
                "slot_id": slot_id,
                "status": "ready",
                "title": title,
                "source_group_id": group_id,
                "source_count": len(plan.get("sources", [])),
                "evidence_mode": evidence_mode,
                "content_origin": plan.get("content_origin", "source_verified_current_story"),
                "director_shot_count": len(director.get("storyboard", {}).get("shots") or []),
                "director_model": (director.get("_director_provider") or {}).get("model"),
                "director_route": (director.get("_director_provider") or {}).get("routed_via"),
            })
        except Exception as exc:
            reason = str(exc).strip() or exc.__class__.__name__
            if news_plan_error:
                reason = (
                    "Current-news planning failed: " + news_plan_error[:420]
                    + ". Evergreen fallback failed: " + reason[:540]
                )
            batch["plans"] = [
                _blocked_plan(production_date, slot_id, reason)
                if item["slot_id"] == slot_id else item
                for item in batch["plans"]
            ]
            slot_results.append({
                "slot_id": slot_id,
                "status": "blocked",
                "reason": reason[:1000],
            })

        persist_slot_progress()

    # Validate the complete date/slot contract before it is made visible to cron.
    _write_json(batch_path, batch)
    try:
        load_daily_batch(batch_path, expected_date=production_date)
    except SlotContractError as exc:
        raise GlobalDirectorBatchError("Generated four-slot batch failed the shared contract: " + str(exc)) from exc

    ready_count = sum(1 for item in batch["plans"] if item.get("slot_status") == "ready")
    run_record.update({
        "status": "completed" if ready_count == 4 else "completed_with_blocked_slots",
        "completed_at": datetime.now(ZoneInfo("UTC")).isoformat(),
        "research_item_count": len(raw_research),
        "eligible_research_item_count": len(research_items),
        "evergreen_ai_story_count": sum(
            1 for item in slot_results
            if item.get("evidence_mode") == "evergreen_reference"
        ),
        "current_news_discovery_note": discovery_error,
        "verified_story_group_count": len(story_groups),
        "selected_story_group_ids": sorted(used_group_ids),
        "research_items": [
            {
                "title": item.get("title") or item.get("headline") or "",
                "url": item.get("url") or item.get("link") or "",
                "publisher_domain": item.get("publisher_domain") or item.get("domain") or "",
                "published_at": item.get("published_at") or item.get("published") or item.get("date") or "",
            }
            for item in research_items if isinstance(item, dict)
        ],
        "story_groups": history_groups,
        "slots": slot_results,
        "completed_slot_ids": [item["slot_id"] for item in slot_results],
        "ready_slots": [item["slot_id"] for item in slot_results if item["status"] == "ready"],
        "blocked_slots": [item["slot_id"] for item in slot_results if item["status"] != "ready"],
        "checkpoint_commit_errors": checkpoint_commit_errors[-4:],
        "batch_sha256": hashlib.sha256(batch_path.read_bytes()).hexdigest(),
        "rendered": False,
        "published": False,
    })
    _write_json(run_path, run_record)
    _commit_paths(
        root, [batch_path, run_path],
        f"Complete Global Director batch {production_date}",
        dry_run=dry_run,
    )
    return {
        "status": run_record["status"],
        "production_date": production_date,
        "ready_slots": ready_count,
        "blocked_slots": run_record["blocked_slots"],
        "batch_path": str(batch_path.relative_to(root)),
        "run_record_path": str(run_path.relative_to(root)),
        "publishing_enabled": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--production-date", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--mark-interrupted", action="store_true",
                        help="Mark an unfinished run as resumable after the generation step ends.")
    args = parser.parse_args(argv)
    production_date = args.production_date.strip() or datetime.now(ZoneInfo(TIMEZONE)).date().isoformat()
    try:
        if args.mark_interrupted:
            result = mark_interrupted_batch(
                args.root,
                production_date=production_date,
                dry_run=args.dry_run,
            )
        else:
            result = build_global_director_batch(
                args.root,
                production_date=production_date,
                dry_run=args.dry_run,
            )
    except Exception as exc:
        print("GLOBAL_DIRECTOR_BATCH_ERROR=" + str(exc)[:1400], file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
