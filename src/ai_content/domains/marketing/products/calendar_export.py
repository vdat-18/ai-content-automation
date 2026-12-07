"""The posting calendar as an iCalendar file (RFC 5545), so a phone calendar can remind the user.

The file only holds reminders: the tool never posts anything.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

LINE_OCTETS = 75
EVENT_LENGTH = timedelta(minutes=15)
ALARM_BEFORE = "-PT30M"
NOTE = "The tool does not post for you: post it yourself, then paste the link on the Today page."


def escape(text: str) -> str:
    """Escape a TEXT value: backslash, semicolon, comma and line breaks."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold(line: str) -> str:
    """Break a line into pieces of at most 75 octets, each continuation starting with a space,
    without cutting a UTF-8 character in two."""
    pieces: list[str] = []
    current, size, limit = "", 0, LINE_OCTETS
    for char in line:
        width = len(char.encode())
        if size + width > limit:
            pieces.append(current)
            current, size, limit = "", 0, LINE_OCTETS - 1
        current += char
        size += width
    pieces.append(current)
    return "\r\n ".join(pieces)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _event(plan: dict[str, Any], now: datetime, today_url: str) -> list[str]:
    label = plan["account_label"]
    where = f"{label} ({plan['platform_name']})" if label else plan["platform_name"]
    title = f"Post {plan['name']} on {where}"
    start = plan["planned_at"]
    description = f"{plan['name']} on {where}.\n{NOTE}\nOpen the Today page: {today_url}"
    return [
        "BEGIN:VEVENT",
        f"UID:{plan['plan_id']}@ai-content-automation",
        f"DTSTAMP:{_stamp(now)}",
        f"DTSTART:{_stamp(start)}",
        f"DTEND:{_stamp(start + EVENT_LENGTH)}",
        f"SUMMARY:{escape(title)}",
        f"DESCRIPTION:{escape(description)}",
        f"URL:{today_url}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{escape(title)}",
        f"TRIGGER:{ALARM_BEFORE}",
        "END:VALARM",
        "END:VEVENT",
    ]


def build_ics(plans: list[dict[str, Any]], now: datetime, today_url: str) -> str:
    """One VEVENT per plan still to do; `plans` are the described plans of the Today service."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ai-content-automation//posting calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Posting calendar",
    ]
    for plan in plans:
        if plan["status"] != "planned":
            continue
        try:
            lines += _event(plan, now, today_url)
        except OverflowError:
            logger.warning("Plan {} has a date outside the calendar range; skipped", plan["plan_id"])
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)
