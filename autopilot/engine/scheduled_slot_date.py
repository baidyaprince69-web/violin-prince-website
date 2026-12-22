#!/usr/bin/env python3
"""Resolve the intended Asia/Kolkata batch date for a delayed scheduled run.

GitHub's schedule event exposes the cron expression, not the original scheduled
timestamp. Each cron expression identifies one slot and recurs once per local
day. A small, date-scoped override file may change the slot selected for a
specific production date; malformed overrides fail closed.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TIMEZONE = "Asia/Kolkata"
IST = ZoneInfo(TIMEZONE)
MAX_UNAMBIGUOUS_DELAY = timedelta(days=1)
EARLY_TRIGGER_GRACE = timedelta(minutes=2)
OVERRIDE_PATH = Path(".autopilot/scheduled-slot-overrides.json")
CRON_TO_IST_SLOT = {
    "30 5 * * *": time(5, 30),
    "30 11 * * *": time(11, 30),
    "30 17 * * *": time(17, 30),
    "30 23 * * *": time(23, 30),
}

# Normal daily order: Music Secrets, Melody Stories, Production Tech,
# then Real Performance. A date-scoped override can safely skip a blocked slot.
CRON_TO_SLOT_ID = {
    "30 5 * * *": "music-secrets",
    "30 11 * * *": "melody-stories",
    "30 17 * * *": "production-tech",
    "30 23 * * *": "real-performance",
}
SUPPORTED_SLOT_IDS = frozenset(CRON_TO_SLOT_ID.values())


def _validate_schedule_overrides(value: object) -> dict:
    """Validate the complete date/cron/slot override map before using any entry."""
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("Schedule override file must be a schema_version=1 object.")
    overrides = value.get("overrides")
    if not isinstance(overrides, dict):
        raise ValueError("Schedule override file must contain an overrides object.")
    for production_date, cron_map in overrides.items():
        try:
            parsed_date = date.fromisoformat(str(production_date))
        except ValueError as exc:
            raise ValueError("Schedule override dates must use canonical YYYY-MM-DD.") from exc
        if parsed_date.isoformat() != production_date:
            raise ValueError("Schedule override dates must use canonical YYYY-MM-DD.")
        if not isinstance(cron_map, dict):
            raise ValueError("Each date's schedule overrides must be an object.")
        for cron, entry in cron_map.items():
            if cron not in CRON_TO_SLOT_ID:
                raise ValueError(f"Unsupported override cron expression: {cron!r}.")
            if not isinstance(entry, dict) or set(entry) != {"slot_id", "reason"}:
                raise ValueError("Each schedule override must contain only slot_id and reason.")
            if str(entry.get("slot_id") or "") not in SUPPORTED_SLOT_IDS:
                raise ValueError(f"Schedule override for {cron!r} has an unsupported slot_id.")
            reason = str(entry.get("reason") or "").strip()
            if not reason or len(reason) > 300 or "\n" in reason or "\r" in reason:
                raise ValueError("Each schedule override requires a single-line reason (1–300 characters).")
    return overrides


def load_schedule_overrides(path: str | Path = OVERRIDE_PATH) -> dict | None:
    """Load overrides when present; absence preserves the normal schedule."""
    source = Path(path)
    if not source.is_file():
        return None
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Schedule override file is unreadable or invalid JSON: {source}") from exc
    _validate_schedule_overrides(value)
    return value


def resolve_scheduled_production_date(
    schedule_cron: str,
    *,
    now: datetime | None = None,
    schedule_overrides: dict | None = None,
) -> dict[str, str | int | bool]:
    """Resolve the most recent daily occurrence of the exact cron expression."""
    cron = " ".join(str(schedule_cron or "").split())
    slot_time = CRON_TO_IST_SLOT.get(cron)
    if slot_time is None:
        raise ValueError(
            "Unsupported GitHub schedule cron expression; refusing to guess a production date."
        )

    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")

    local_now = instant.astimezone(IST)
    scheduled_local = datetime.combine(local_now.date(), slot_time, tzinfo=IST)
    if scheduled_local > local_now:
        early_by = scheduled_local - local_now
        if early_by > EARLY_TRIGGER_GRACE:
            scheduled_local -= timedelta(days=1)

    # A small negative offset is allowed only to absorb observed scheduler jitter.
    delay = max(timedelta(0), local_now - scheduled_local)
    if delay >= MAX_UNAMBIGUOUS_DELAY:
        raise ValueError(
            f"Scheduled slot {cron!r} is at least one daily recurrence old "
            f"({int(delay.total_seconds() // 60)} minutes late). "
            "The original occurrence cannot be distinguished from a newer daily event."
        )

    production_date = scheduled_local.date().isoformat()
    slot_id = CRON_TO_SLOT_ID[cron]
    override_applied = False
    override_reason = ""
    if schedule_overrides is not None:
        date_overrides = _validate_schedule_overrides(schedule_overrides)
        entry = date_overrides.get(production_date, {}).get(cron)
        if entry is not None:
            slot_id = str(entry["slot_id"])
            override_reason = str(entry["reason"]).strip()
            override_applied = True

    return {
        "production_date": production_date,
        "scheduled_slot_ist": scheduled_local.strftime("%Y-%m-%d %H:%M %Z"),
        "delay_minutes": int(delay.total_seconds() // 60),
        "schedule_cron": cron,
        "slot_id": slot_id,
        "timezone": TIMEZONE,
        "override_applied": override_applied,
        "override_reason": override_reason,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cron", required=True, help="Exact value of github.event.schedule.")
    parser.add_argument(
        "--now",
        default=None,
        help="Optional timezone-aware ISO timestamp for deterministic tests.",
    )
    parser.add_argument(
        "--overrides",
        default=str(OVERRIDE_PATH),
        help="Optional date-scoped schedule override JSON file.",
    )
    args = parser.parse_args(argv)

    now = datetime.fromisoformat(args.now) if args.now else None
    overrides = load_schedule_overrides(args.overrides)
    result = resolve_scheduled_production_date(
        args.cron,
        now=now,
        schedule_overrides=overrides,
    )

    output_path = os.environ.get("GITHUB_OUTPUT", "").strip()
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            for key, value in result.items():
                output.write(f"{key}={value}\n")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write(
                "## Scheduled slot date resolution\n\n"
                f"- **Cron:** {result['schedule_cron']}\n"
                f"- **Intended IST slot:** {result['scheduled_slot_ist']}\n"
                f"- **Production batch date:** {result['production_date']}\n"
                f"- **Selected content slot:** {result['slot_id']}\n"
                f"- **Delay:** {result['delay_minutes']} minutes\n"
                f"- **Date-scoped override:** {'yes' if result['override_applied'] else 'no'}\n"
            )
            if result["override_reason"]:
                summary.write(f"- **Override reason:** {result['override_reason']}\n")
            summary.write("- The selector is pinned to this exact date and cannot fall forward.\n")

    print(
        f"Resolved {result['schedule_cron']} to {result['scheduled_slot_ist']} "
        f"(batch {result['production_date']}; slot {result['slot_id']}; "
        f"{result['delay_minutes']} minutes late; override={result['override_applied']})."
    )
    if result["override_reason"]:
        print("Override reason: " + result["override_reason"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
