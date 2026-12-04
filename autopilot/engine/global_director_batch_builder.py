"""Prepare one complete four-slot Global Director batch without Copilot.

The story builder commits a durable per-slot research claim before discovery.
This orchestrator keeps the daily-batches JSON outside the checkout while the
four slots are researched, creates a validated v3 Master Director plan for
each eligible story, and publishes the completed four-slot batch in one commit.
It never renders or uploads media.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from scheduled_story_builder import _empty_batch, build_scheduled_batch  # noqa: E402
from slot_registry import SLOT_CATALOG, SlotContractError, load_daily_batch  # noqa: E402


class GlobalDirectorBatchError(RuntimeError):
    """Raised when the four-slot batch cannot be validated or safely committed."""


def _read_batch(path: Path, production_date: str) -> dict[str, Any]:
    if not path.is_file():
        return _empty_batch(production_date)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        plans = load_daily_batch(path, expected_date=production_date)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SlotContractError) as exc:
        raise GlobalDirectorBatchError("Existing daily batch is invalid: " + str(exc)) from exc
    return {
        **payload,
        "schema_version": 1,
        "production_date": production_date,
        "plans": [dict(plan) for plan in plans],
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _slot_plan(batch: dict[str, Any], slot_id: str) -> dict[str, Any]:
    return next(plan for plan in batch["plans"] if plan.get("slot_id") == slot_id)


def _has_story_package(plan: dict[str, Any]) -> bool:
    sources = plan.get("sources")
    return (
        bool(str(plan.get("title") or "").strip())
        and bool(str(plan.get("topic") or plan.get("core_claim") or "").strip())
        and bool(str(plan.get("narration_script") or "").strip())
        and isinstance(sources, list)
        and len(sources) >= 2
    )


def _director_binding(plan: dict[str, Any]) -> dict[str, str]:
    return {
        "production_date": str(plan.get("production_date") or ""),
        "slot_id": str(plan.get("slot_id") or ""),
        "title": str(plan.get("title") or ""),
        "topic": str(plan.get("topic") or ""),
        "narration_script": str(plan.get("narration_script") or ""),
    }


def _existing_director_is_valid(plan: dict[str, Any]) -> bool:
    supplied = plan.get("master_director_plan")
    if not isinstance(supplied, dict):
        return False
    if supplied.get("production_binding") != _director_binding(plan):
        return False
    try:
        from master_creative_director import require_valid_director_plan
        require_valid_director_plan(supplied)
    except (ImportError, ValueError, RuntimeError):
        return False
    return supplied.get("render_mode") == "procedural_2d"


def _is_terminal_batch(batch: dict[str, Any]) -> bool:
    """True only when every slot is already directed or safely terminal-blocked."""
    for plan in batch.get("plans", []):
        if _existing_director_is_valid(plan):
            continue
        reason = str(plan.get("blocked_reason") or "").strip()
        placeholder = "has not run yet" in reason.casefold()
        if plan.get("slot_status") == "blocked" and reason and not placeholder and not _has_story_package(plan):
            continue
        return False
    return len(batch.get("plans", [])) == len(SLOT_CATALOG)


def _recover_story_from_history(root: Path, production_date: str, slot_id: str) -> dict[str, Any] | None:
    history_path = (
        root / ".autopilot" / "research-history"
        / f"{production_date}-{slot_id}.json"
    )
    if not history_path.is_file():
        return None
    try:
        history = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    selected = history.get("selected_plan") if isinstance(history, dict) else None
    if not isinstance(selected, dict):
        return None
    if selected.get("production_date") != production_date or selected.get("slot_id") != slot_id:
        return None
    if not _has_story_package(selected):
        return None
    restored = dict(selected)
    restored["slot_status"] = "ready"
    restored.pop("blocked_reason", None)
    return restored


def _make_director_plan(
    plan: dict[str, Any],
    production_date: str,
    slot_id: str,
    *,
    director_generator: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Revalidate the selected sources, then bind a v3 plan to this exact slot."""
    from run_daily_plan import validate_and_enrich_plan
    from master_creative_director import (
        DIRECTOR_CONTRACT_VERSION,
        require_valid_director_plan,
    )
    if director_generator is None:
        from freellmapi_director_provider import generate_director_plan
        director_generator = generate_director_plan

    verified_plan, verified_sources = validate_and_enrich_plan(dict(plan))
    story_context = {
        "topic": str(verified_plan.get("topic") or verified_plan.get("core_claim") or ""),
        "title": str(verified_plan.get("title") or ""),
        "hook": str(verified_plan.get("hook") or ""),
        "core_claim": str(verified_plan.get("core_claim") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
        "verified_sources": verified_sources,
        "target_duration_seconds": verified_plan.get("target_duration_seconds"),
        "slot_id": slot_id,
        "content_category": SLOT_CATALOG[slot_id],
    }
    director_plan = director_generator(story_context)
    if not isinstance(director_plan, dict):
        raise GlobalDirectorBatchError("Master Director provider returned a non-object plan.")
    provider_info = director_plan.get("_director_provider")
    if not isinstance(provider_info, dict) or provider_info.get("contract_version") != DIRECTOR_CONTRACT_VERSION:
        raise GlobalDirectorBatchError("Master Director provider did not return the active v3 contract.")
    if director_plan.get("render_mode") != "procedural_2d":
        raise GlobalDirectorBatchError("Master Director must return render_mode='procedural_2d'.")

    director_plan["production_binding"] = {
        "production_date": production_date,
        "slot_id": slot_id,
        "title": str(verified_plan.get("title") or ""),
        "topic": str(verified_plan.get("topic") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
    }
    require_valid_director_plan(director_plan)

    verified_plan["sources"] = verified_sources
    verified_plan["production_date"] = production_date
    verified_plan["slot_id"] = slot_id
    verified_plan["master_director_plan"] = director_plan
    verified_plan["master_director_generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    verified_plan["master_director_provider"] = {
        "provider": "freellmapi",
        "contract_version": DIRECTOR_CONTRACT_VERSION,
        "tool_access": "disabled",
        "cost_policy": "anonymous-keyless-providers-only",
    }
    verified_plan["slot_status"] = "ready"
    verified_plan.pop("blocked_reason", None)
    return verified_plan


def _blocked(plan: dict[str, Any], reason: str) -> dict[str, Any]:
    result = dict(plan)
    result["slot_status"] = "blocked"
    result["blocked_reason"] = (str(reason).strip() or "Daily preparation did not pass its checks.")[:1200]
    return result


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise GlobalDirectorBatchError(
            "Git command failed: git " + " ".join(args)
            + " — " + (result.stderr or result.stdout)[-1200:]
        )
    return result


def _publish_batch(root: Path, batch_path: Path, production_date: str) -> bool:
    """Commit only the completed batch, then safely rebase/push main."""
    branch = _git(root, "branch", "--show-current").stdout.strip()
    if branch != "main":
        raise GlobalDirectorBatchError(
            "Daily batch publication must run from the main checkout; got branch " + repr(branch)
        )
    relative = str(batch_path.relative_to(root))
    _git(root, "add", "--", relative)
    staged = _git(root, "diff", "--cached", "--name-only").stdout.splitlines()
    if staged != [relative]:
        raise GlobalDirectorBatchError(
            "Refusing to publish a daily batch while unrelated paths are staged: "
            + ", ".join(staged)
        )
    if _git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return False

    _git(
        root,
        "-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-m", f"Prepare Global Director four-slot batch {production_date}",
    )
    last_error = ""
    for _attempt in range(3):
        _git(root, "fetch", "origin", "main")
        rebased = _git(root, "rebase", "origin/main", check=False)
        if rebased.returncode != 0:
            _git(root, "rebase", "--abort", check=False)
            raise GlobalDirectorBatchError(
                "Could not rebase the completed batch onto main: "
                + (rebased.stderr or rebased.stdout)[-1200:]
            )
        pushed = _git(root, "push", "origin", "HEAD:main", check=False)
        if pushed.returncode == 0:
            return True
        last_error = pushed.stderr or pushed.stdout
    raise GlobalDirectorBatchError(
        "Could not push the completed four-slot batch after three attempts: " + last_error[-1200:]
    )


def prepare_daily_batch(
    root: str | Path,
    production_date: str,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    slot_builder: Callable[..., dict[str, Any]] | None = None,
    director_generator: Callable[..., dict[str, Any]] | None = None,
    batch_publisher: Callable[[Path, Path, str], bool] | None = None,
) -> dict[str, Any]:
    """Research all four slots, generate v3 Director plans, and publish one batch."""
    root = Path(root).resolve()
    try:
        if date.fromisoformat(production_date).isoformat() != production_date:
            raise ValueError("not canonical")
    except ValueError as exc:
        raise GlobalDirectorBatchError("production_date must use canonical YYYY-MM-DD.") from exc
    now = now or datetime.now(timezone.utc)
    final_path = root / ".autopilot" / "daily-batches" / f"{production_date}.json"
    builder = slot_builder or build_scheduled_batch

    with tempfile.TemporaryDirectory(prefix="violin-prince-global-director-") as temporary:
        work_batch_path = Path(temporary) / f"{production_date}.json"
        if final_path.is_file():
            work_batch_path.write_bytes(final_path.read_bytes())
        else:
            _write_json(work_batch_path, _empty_batch(production_date))
        batch = _read_batch(work_batch_path, production_date)

        # Reconcile legacy batches whose editorial/director content is complete
        # but whose slot flag was incorrectly set blocked by production approval
        # gates. The existing daily_readiness job remains the approval authority.
        normalized_existing = False
        for existing_plan in batch["plans"]:
            if _existing_director_is_valid(existing_plan) and existing_plan.get("slot_status") == "blocked":
                existing_plan["slot_status"] = "ready"
                existing_plan.pop("blocked_reason", None)
                normalized_existing = True

        if _is_terminal_batch(batch):
            if normalized_existing:
                _write_json(final_path, batch)
                if not dry_run:
                    publisher = batch_publisher or _publish_batch
                    changed = publisher(root, final_path, production_date)
                else:
                    changed = False
                return {
                    "status": "reconciled_existing_batch",
                    "production_date": production_date,
                    "path": str(final_path.relative_to(root)),
                    "slot_count": 4,
                    "director_plans_ready": sum(
                        1 for item in batch["plans"] if _existing_director_is_valid(item)
                    ),
                    "blocked_slots": sum(1 for item in batch["plans"] if item.get("slot_status") == "blocked"),
                    "publishing_enabled": False,
                    "batch_changed": bool(changed),
                }
            return {
                "status": "already_complete",
                "production_date": production_date,
                "path": str(final_path.relative_to(root)),
                "slot_count": 4,
                "director_plans_ready": sum(
                    1 for item in batch["plans"] if _existing_director_is_valid(item)
                ),
                "blocked_slots": sum(1 for item in batch["plans"] if item.get("slot_status") == "blocked"),
                "publishing_enabled": False,
            }

        completed_director_count = 0
        blocked_count = 0
        researched_count = 0
        for slot_id in SLOT_CATALOG:
            # Research builder reads/writes the temporary batch path. Persist the
            # previous slot's in-memory Director result there before the next
            # slot starts, or its reload would discard the earlier storyboard.
            _write_json(work_batch_path, batch)
            current = _slot_plan(batch, slot_id)
            if _existing_director_is_valid(current):
                # A plan previously marked blocked only because production gates
                # were closed can be editorially ready; daily_readiness rechecks
                # approvals before any rendering.
                current["slot_status"] = "ready"
                current.pop("blocked_reason", None)
                completed_director_count += 1
                continue

            if not _has_story_package(current):
                reason = str(current.get("blocked_reason") or "")
                placeholder = "has not run yet" in reason.casefold()
                history_path = root / ".autopilot" / "research-history" / f"{production_date}-{slot_id}.json"
                recovered = _recover_story_from_history(root, production_date, slot_id)
                if recovered is not None:
                    batch["plans"] = [
                        recovered if item.get("slot_id") == slot_id else item
                        for item in batch["plans"]
                    ]
                    current = recovered
                elif history_path.is_file():
                    try:
                        history = json.loads(history_path.read_text(encoding="utf-8"))
                        ledger_status = str(history.get("status") or "unknown")
                        ledger_reason = str(history.get("reason") or "")
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                        ledger_status, ledger_reason = "invalid", "The durable research ledger could not be read."
                    current = _blocked(
                        current,
                        "Research identity requires reconciliation; it was not repeated. "
                        + f"Ledger status: {ledger_status}. " + ledger_reason,
                    )
                    batch["plans"] = [
                        current if item.get("slot_id") == slot_id else item
                        for item in batch["plans"]
                    ]
                    blocked_count += 1
                    continue
                elif current.get("slot_status") == "blocked" and reason and not placeholder:
                    blocked_count += 1
                    continue
                else:
                    try:
                        result = builder(
                            root,
                            production_date=production_date,
                            slot_id=slot_id,
                            now=now,
                            dry_run=dry_run,
                            batch_work_path=work_batch_path,
                            defer_batch_publish=True,
                        )
                        researched_count += 1
                        batch = _read_batch(work_batch_path, production_date)
                        current = _slot_plan(batch, slot_id)
                        if result.get("status") in {"terminal", "reconciliation_required"}:
                            current = _blocked(
                                current,
                                str(result.get("reason") or "This slot requires reconciliation before new research."),
                            )
                            batch["plans"] = [
                                current if item.get("slot_id") == slot_id else item
                                for item in batch["plans"]
                            ]
                            blocked_count += 1
                            continue
                    except Exception as exc:
                        current = _blocked(current, "Story research stopped safely: " + str(exc)[:900])
                        batch["plans"] = [
                            current if item.get("slot_id") == slot_id else item
                            for item in batch["plans"]
                        ]
                        blocked_count += 1
                        continue

            if not _has_story_package(current):
                if current.get("slot_status") != "blocked":
                    current = _blocked(current, "Story research did not produce a complete verified plan.")
                batch["plans"] = [
                    current if item.get("slot_id") == slot_id else item
                    for item in batch["plans"]
                ]
                blocked_count += 1
                continue

            try:
                directed = _make_director_plan(
                    current,
                    production_date,
                    slot_id,
                    director_generator=director_generator,
                )
                batch["plans"] = [
                    directed if item.get("slot_id") == slot_id else item
                    for item in batch["plans"]
                ]
                completed_director_count += 1
            except Exception as exc:
                blocked = _blocked(
                    current,
                    "Master Director v3 generation or source revalidation failed: " + str(exc)[:1000],
                )
                batch["plans"] = [
                    blocked if item.get("slot_id") == slot_id else item
                    for item in batch["plans"]
                ]
                blocked_count += 1

        # Enforce the exact four-slot schema and the renderer's date/slot/story
        # binding before exposing the batch to any scheduled production selector.
        ordered = load_daily_batch_from_payload(batch, production_date)
        for plan in ordered:
            if plan.get("slot_status") == "ready" and not _existing_director_is_valid(plan):
                raise GlobalDirectorBatchError(
                    "Ready slot " + str(plan.get("slot_id")) + " has no valid date-bound Master Director plan."
                )
        batch["plans"] = ordered
        batch["global_director"] = {
            "status": "prepared",
            "provider": "freellmapi",
            "model_policy": "live zero-price catalog; anonymous keyless routes only",
            "research_mode": "fresh independent publisher evidence",
            "copilot_dependency": False,
            "tool_access": "disabled",
            "production_date": production_date,
            "generated_at_utc": now.astimezone(timezone.utc).isoformat(),
            "story_slots_researched": researched_count,
            "director_plans_ready": completed_director_count,
            "blocked_slots": blocked_count,
            "publishing_enabled": False,
        }
        _write_json(final_path, batch)
        # Re-read from the actual repository path using the same strict reader
        # used by the production selector; do not publish malformed JSON.
        load_daily_batch(final_path, expected_date=production_date)
        changed = False
        if not dry_run:
            publisher = batch_publisher or _publish_batch
            changed = publisher(root, final_path, production_date)

    return {
        "status": "published_batch" if changed else "validated_batch",
        "production_date": production_date,
        "path": str(final_path.relative_to(root)),
        "slot_count": 4,
        "director_plans_ready": completed_director_count,
        "blocked_slots": blocked_count,
        "story_slots_researched": researched_count,
        "publishing_enabled": False,
    }


def load_daily_batch_from_payload(batch: dict[str, Any], production_date: str) -> list[dict[str, Any]]:
    """Validate in-memory data through the shared contract without a temp JSON file."""
    with tempfile.TemporaryDirectory(prefix="violin-prince-batch-validate-") as temporary:
        path = Path(temporary) / f"{production_date}.json"
        _write_json(path, batch)
        try:
            return load_daily_batch(path, expected_date=production_date)
        except SlotContractError as exc:
            raise GlobalDirectorBatchError("Four-slot batch contract failed: " + str(exc)) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--production-date", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        today_ist = datetime.now(timezone.utc).astimezone(
            __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
        ).date().isoformat()
        if args.production_date != today_ist:
            raise GlobalDirectorBatchError(
                "Scheduled batch preparation must target today's Asia/Kolkata date; "
                f"expected {today_ist}, received {args.production_date}."
            )
        result = prepare_daily_batch(
            args.root,
            args.production_date,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print("GLOBAL_DIRECTOR_BATCH_ERROR=" + str(exc)[:1400], file=sys.stderr, flush=True)
        return 2
    print("GLOBAL_DIRECTOR_BATCH_RESULT=" + json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
