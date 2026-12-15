#!/usr/bin/env python3
"""Validate an explicit same-day recovery request for one prepared Autopilot slot."""
from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

TIMEZONE = "Asia/Kolkata"
IST = ZoneInfo(TIMEZONE)
VALID_SLOT_IDS = frozenset(
    {"music-secrets", "production-tech", "melody-stories", "real-performance"}
)


def resolve_manual_slot_context(
    production_date: str,
    slot_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, str]:
    """Accept only a canonical slot for today's IST batch; reject stale/future requests."""
    raw_date = str(production_date or "").strip()
    try:
        selected_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise ValueError("Production date must use YYYY-MM-DD format.") from exc
    if selected_date.isoformat() != raw_date:
        raise ValueError("Production date must use YYYY-MM-DD format.")
    if slot_id not in VALID_SLOT_IDS:
        raise ValueError("A canonical Autopilot slot ID is required.")

    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")
    today_ist = instant.astimezone(IST).date()
    if selected_date != today_ist:
        raise ValueError(
            f"Manual slot recovery is limited to today's Asia/Kolkata batch ({today_ist.isoformat()})."
        )

    return {
        "production_date": selected_date.isoformat(),
        "slot_id": slot_id,
        "timezone": TIMEZONE,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production-date", required=True)
    parser.add_argument("--slot-id", required=True)
    parser.add_argument(
        "--now",
        default=None,
        help="Optional timezone-aware ISO timestamp for deterministic tests.",
    )
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None
    result = resolve_manual_slot_context(args.production_date, args.slot_id, now=now)

    output_path = os.environ.get("GITHUB_OUTPUT", "").strip()
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(f"production_date={result['production_date']}\n")
            output.write(f"slot_id={result['slot_id']}\n")

    print(
        f"Validated manual recovery for {result['slot_id']} "
        f"in the {result['production_date']} {TIMEZONE} batch."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
