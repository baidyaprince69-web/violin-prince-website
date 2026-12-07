"""Resolve the production date for Global Director batch preparation."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

TIMEZONE_NAME = "Asia/Kolkata"
TIMEZONE = ZoneInfo(TIMEZONE_NAME)


def resolve_production_date(
    *,
    requested_date: str | None = None,
    event_name: str = "workflow_dispatch",
    now: datetime | None = None,
) -> str:
    """Resolve an explicit date, or today/manual vs tomorrow/scheduled in IST.

    The scheduled batch runs the evening before its production date so that
    research and validation have a substantial buffer before the 05:30 slot.
    Manual runs with no date continue to target the current IST calendar day.
    """
    requested = str(requested_date or "").strip()
    if requested:
        try:
            parsed = date.fromisoformat(requested)
        except ValueError as exc:
            raise ValueError("production_date must use YYYY-MM-DD.") from exc
        if parsed.isoformat() != requested:
            raise ValueError("production_date must use canonical YYYY-MM-DD.")
        return parsed.isoformat()

    current = now or datetime.now(TIMEZONE)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TIMEZONE)
    else:
        current = current.astimezone(TIMEZONE)

    target_date = current.date()
    if event_name == "schedule":
        target_date += timedelta(days=1)
    return target_date.isoformat()


def resolve_push_trigger_date(
    request: Any,
    *,
    now: datetime | None = None,
) -> str:
    """Resolve and validate an explicit one-shot push request for a dated batch."""
    if not isinstance(request, dict):
        raise ValueError("Global Director push trigger must be one JSON object.")
    if request.get("schema_version") != 1:
        raise ValueError("Global Director push trigger schema_version must be 1.")
    if request.get("status") != "requested":
        raise ValueError("Global Director push trigger status must be requested.")
    if request.get("mode") != "prepare_daily_batch":
        raise ValueError("Global Director push trigger mode must be prepare_daily_batch.")
    if not str(request.get("request_id") or "").strip():
        raise ValueError("Global Director push trigger request_id is required.")

    resolved = resolve_production_date(
        requested_date=str(request.get("production_date") or "").strip(),
        event_name="workflow_dispatch",
        now=now,
    )
    current = now or datetime.now(TIMEZONE)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TIMEZONE)
    else:
        current = current.astimezone(TIMEZONE)
    if date.fromisoformat(resolved) < current.date():
        raise ValueError("Global Director push trigger production_date must not be in the past.")
    return resolved
