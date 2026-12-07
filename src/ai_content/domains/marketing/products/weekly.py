"""The weekly review ("Tuần này"): the last 7 days per account, in plain code and from the ledgers.

Per account (per platform for posts without an account): posts made against 2-5 a week, the best
and the worst measured post against the account's baseline. Across them: the video format and hook
type with the best median ratio, the questions waiting in comments, the samples due, and a short
list of next actions that each come from a number shown above. Nothing is guessed: when there is
too little data the review says so.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from .briefing import HOOK_TYPES, VIDEO_FORMATS
from .comments import analyse as analyse_comments
from .results import FEW_POSTS, KIND_LABELS, group_key
from .samples import deadline_state
from .today import (
    PLATFORMS,
    WEEK,
    WEEKLY_MAX,
    WEEKLY_MIN,
    cadence,
    measure_items,
    output_key,
    output_name,
    sample_items,
    source_link,
)

# Comments under posts older than this are not asked about any more
COMMENT_WINDOW = timedelta(days=14)
# A format or hook type needs this many measured posts of the week before it is compared
MIN_COMPARED = 2
MAX_ACTIONS = 5
MAX_QUESTIONS = 3
# Outputs a reply video can answer a comment under (they belong to a studio project)
_PROJECT_KINDS = frozenset({"video", "hook", "carousel", "reply", "silent"})


def _action(key: str, kind: str, title: str, why: str, link: str) -> dict[str, str]:
    return {"id": f"{kind}:{key}", "kind": kind, "title": title, "why": why, "link": link}


def _summary(post: dict[str, Any], titles: dict[str, str]) -> dict[str, Any]:
    return {
        "post_id": post["post_id"],
        "name": output_name(post["source_kind"], post["source_id"], post["variant_id"], titles),
        "kind": KIND_LABELS[post["source_kind"]],
        "ratio": post["ratio"],
        "views": post["reference_views"],
        "posted_at": post["posted_at"],
        "video_format": VIDEO_FORMATS.get(post["video_format"]),
        "hook_type": HOOK_TYPES.get(post["hook_type"]),
        "hook_text": post["hook_text"] or None,
        "music": post["music"],
    }


def _group(
    row: dict[str, Any],
    described: list[dict[str, Any]],
    baselines: dict[str, dict[str, Any]],
    now: datetime,
    titles: dict[str, str],
) -> dict[str, Any]:
    key = row.get("account_id") or row["platform"]
    mine = [p for p in described if group_key(p) == key]
    week = [p for p in mine if now - WEEK < p["posted_at"] <= now]
    measured = sorted((p for p in week if p["ratio"] is not None), key=lambda p: -p["ratio"])
    last = max((p["posted_at"] for p in mine if p["posted_at"] <= now), default=None)
    base = baselines.get(key)
    posted = len(week)
    return {
        "key": key,
        "platform": row["platform"],
        "account_id": row.get("account_id"),
        "label": (
            f"{row['account_label']} ({PLATFORMS[row['platform']]})"
            if "account_id" in row
            else PLATFORMS[row["platform"]]
        ),
        "posted_7d": posted,
        "planned_7d": row["planned_7d"],
        "state": "low" if posted < WEEKLY_MIN else "high" if posted > WEEKLY_MAX else "on_track",
        "days_since_last": None if last is None else round((now - last).total_seconds() / 86400, 1),
        "unmeasured": posted - len(measured),
        "best": _summary(measured[0], titles) if measured else None,
        "worst": _summary(measured[-1], titles) if len(measured) > 1 else None,
        "baseline": base
        and {
            "median_views": base["median_views"],
            "posts": base["posts"],
            "few": base["posts"] < FEW_POSTS,
        },
    }


def _best_group(week: list[dict[str, Any]], attribute: str, names: dict[str, str]) -> Any:
    """The format or hook type with the highest median ratio among those with at least
    MIN_COMPARED measured posts this week."""
    ratios: dict[str, list[float]] = defaultdict(list)
    for post in week:
        if post["ratio"] is not None and post[attribute]:
            ratios[post[attribute]].append(post["ratio"])
    rows = [
        {
            "value": names.get(value, value),
            "posts": len(found),
            "median_ratio": round(statistics.median(found), 2),
            "few": len(found) < FEW_POSTS,
        }
        for value, found in ratios.items()
        if len(found) >= MIN_COMPARED
    ]
    return max(rows, key=lambda r: (r["median_ratio"], r["posts"]), default=None)


def _questions(
    described: list[dict[str, Any]],
    comments: list[dict[str, Any]],
    now: datetime,
    titles: dict[str, str],
) -> dict[str, Any]:
    """Unanswered questions under the posts of the last 14 days, the most liked first."""
    by_post: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for comment in comments:
        by_post[comment["post_id"]].append(comment)
    total, top = 0, []
    for post in described:
        if now - post["posted_at"] > COMMENT_WINDOW or post["post_id"] not in by_post:
            continue
        found = analyse_comments(by_post[post["post_id"]])
        total += found["unanswered_questions"]
        name = output_name(post["source_kind"], post["source_id"], post["variant_id"], titles)
        top += [
            {**q, "post_id": post["post_id"], "post_name": name} for q in found["top_unanswered"]
        ]
    top.sort(key=lambda q: -(q["likes"] or 0))
    return {"unanswered": total, "top": top[:MAX_QUESTIONS]}


def _silent_waiting(
    described: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    finished: list[dict[str, Any]],
    titles: dict[str, str],
) -> dict[str, Any] | None:
    """A finished silent version whose main video is posted while the silent one is neither posted
    nor planned; the project whose main video went out last."""
    taken = {output_key(p["source_kind"], p["source_id"], p["variant_id"]) for p in described}
    taken |= {
        output_key(p["source_kind"], p["source_id"], p["variant_id"])
        for p in plans
        if p["status"] == "planned"
    }
    main = {}
    for post in described:
        if post["source_kind"] == "video":
            main[post["source_id"]] = max(
                post["posted_at"], main.get(post["source_id"], post["posted_at"])
            )
    waiting = [
        o
        for o in finished
        if o["source_kind"] == "silent"
        and o["source_id"] in main
        and output_key("silent", o["source_id"], None) not in taken
    ]
    if not waiting:
        return None
    last = max(waiting, key=lambda o: main[o["source_id"]])
    return {
        "source_id": last["source_id"],
        "title": titles.get(last["source_id"]) or last["source_id"],
        "main_posted_at": main[last["source_id"]],
    }


def build_week(
    *,
    now: datetime,
    today: date,
    described: list[dict[str, Any]],
    baselines: dict[str, dict[str, Any]],
    accounts: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    finished: list[dict[str, Any]],
    comments: list[dict[str, Any]],
    titles: dict[str, str],
) -> dict[str, Any]:
    rows = cadence(described, plans, now, accounts)
    groups = [_group(row, described, baselines, now, titles) for row in rows]
    week = [p for p in described if now - WEEK < p["posted_at"] <= now]
    measured = [p for p in week if p["ratio"] is not None]
    formats = {
        "video_format": _best_group(measured, "video_format", VIDEO_FORMATS),
        "hook_type": _best_group(measured, "hook_type", HOOK_TYPES),
    }
    questions = _questions(described, comments, now, titles)
    due_samples = [s for s in samples if deadline_state(s, today)]
    to_measure = measure_items(described, now, titles)

    notes = []
    if not week:
        notes.append("No post in the last 7 days, so there is nothing to compare yet.")
    elif len(measured) < len(week):
        notes.append(
            f"{len(week) - len(measured)} of {len(week)} posts of the week have no numbers from "
            "24 hours after posting yet, so they are not compared."
        )
    if week and len(measured) < MIN_COMPARED:
        notes.append("Fewer than 2 posts of the week have numbers: best and worst are not shown.")
    if any(g["baseline"] and g["baseline"]["few"] for g in groups):
        notes.append(
            f"A usual-views baseline built on fewer than {FEW_POSTS} posts is a rough guide only."
        )
    if measured and not any(formats.values()):
        notes.append(
            f"No video format or hook type has {MIN_COMPARED} measured posts this week, so none "
            "is compared. A group needs 5 or more posts before it is a result."
        )
    elif any(formats.values()):
        notes.append(
            "Formats and hook types are compared on the posts of one week: with fewer than "
            f"{FEW_POSTS} posts in a group it is a hint, not a result."
        )

    actions = []
    if due_samples:
        actions += sample_items(samples, today)[:1]
    if to_measure:
        shown = ", ".join(item["title"].removeprefix("Add the ") for item in to_measure[:2])
        actions.append(
            _action(
                "numbers",
                "measure",
                f"Add the numbers of {len(to_measure)} "
                f"{'post' if len(to_measure) == 1 else 'posts'}",
                f"{shown}. Without them a post cannot be compared with your usual views.",
                "/results",
            )
        )
    for group in [g for g in groups if g["state"] == "low"][:2]:
        gap = group["days_since_last"]
        since = "has no post yet" if gap is None else f"no post for {gap:g} days"
        need = WEEKLY_MIN - group["posted_7d"]
        actions.append(
            _action(
                group["key"],
                "cadence",
                f"{group['label']}: {since}",
                f"{group['posted_7d']} {'post' if group['posted_7d'] == 1 else 'posts'} in the "
                f"last 7 days; {WEEKLY_MIN}-{WEEKLY_MAX} a week is the aim. Plan {need} more.",
                "/today",
            )
        )
    if questions["top"]:
        top = questions["top"][0]
        post = next(p for p in described if p["post_id"] == top["post_id"])
        link = (
            source_link(post["source_kind"], post["source_id"])
            if post["source_kind"] in _PROJECT_KINDS
            else "/results"
        )
        actions.append(
            _action(
                top["comment_id"],
                "reply",
                f"Make a reply video for the top unanswered question: “{top['text'][:80]}”",
                f"Under {top['post_name']}"
                + (f" ({top['likes']} likes)" if top["likes"] else "")
                + ". A reply video sends viewers back to that post.",
                link,
            )
        )
    silent = _silent_waiting(described, plans, finished, titles)
    if silent:
        actions.append(
            _action(
                silent["source_id"],
                "silent",
                f"Post the silent version of “{silent['title']}” on a different day",
                f"The main video went out on {silent['main_posted_at'].date().isoformat()}. The "
                "silent version uses the same clips: leave at least a day between them.",
                f"/studio/{silent['source_id']}",
            )
        )
    flagged = next((p for p in described if p["flag"]), None)
    if flagged:
        name = output_name(
            flagged["source_kind"], flagged["source_id"], flagged["variant_id"], titles
        )
        actions.append(
            _action(
                flagged["post_id"],
                "refresh",
                f"Refresh {name}",
                flagged["flag"]["advice"],
                "/results",
            )
        )
    return {
        "since": now - WEEK,
        "until": now,
        "target": {"min": WEEKLY_MIN, "max": WEEKLY_MAX},
        "groups": groups,
        "formats": formats,
        "questions": questions,
        "samples": [
            {
                "sample_id": s["sample_id"],
                "name": s["product_title"] or s["product_id"],
                "state": deadline_state(s, today),
                "post_by": s["post_by"],
            }
            for s in due_samples
        ],
        "to_measure": len(to_measure),
        "actions": actions[:MAX_ACTIONS],
        "notes": notes,
    }
