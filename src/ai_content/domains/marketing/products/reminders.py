"""In-app reminders from the Today board: at most one notification per kind per day.

The notification id holds the kind and the day, so asking again the same day saves nothing new.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .today import measure_items

PLAN_SOON = timedelta(hours=1)
SAMPLE_DAYS = 2


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def due_reminders(
    *,
    now: datetime,
    today: date,
    described: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    titles: dict[str, str],
) -> list[dict[str, str]]:
    """What deserves a nudge now: kind, title, detail and the page that handles it."""
    found = []
    measure = measure_items(described, now, titles)
    if measure:
        found.append(
            {
                "kind": "measure_due",
                "title": f"{_count(len(measure), 'post')} to measure",
                "detail": measure[0]["title"] + (" and more" if len(measure) > 1 else ""),
                "action_path": "/results",
            }
        )
    due = [p for p in plans if p["status"] == "planned" and p["planned_at"] <= now + PLAN_SOON]
    if due:
        overdue = sum(p["planned_at"] <= now for p in due)
        found.append(
            {
                "kind": "plan_due",
                "title": f"{_count(len(due), 'planned post')} due within the hour or overdue",
                "detail": f"{overdue} already past its time. Post it yourself, then paste the link.",
                "action_path": "/today",
            }
        )
    soon = [
        s
        for s in samples
        if s["status"] == "received"
        and s["post_by"] is not None
        and (s["post_by"] - today).days <= SAMPLE_DAYS
    ]
    if soon:
        first = min(soon, key=lambda s: s["post_by"])
        found.append(
            {
                "kind": "sample_deadline",
                "title": f"{_count(len(soon), 'sample deadline')} within {SAMPLE_DAYS} days",
                "detail": f"First: {first['product_title'] or first['product_id']}, "
                f"post by {first['post_by'].isoformat()}.",
                "action_path": "/samples",
            }
        )
    return found


def notification_id(kind: str, today: date) -> str:
    return f"today-{kind}-{today.isoformat()}"
