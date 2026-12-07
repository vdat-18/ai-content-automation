"""The Today board: what to do next, from the data the other ledgers already hold.

Each rule reads one ledger and gives to-do items (kind, title, why, link):

- `sample`: a free sample whose posting deadline is near or passed (sample ledger);
- `planned`: a post of the posting calendar that is due, or overdue and neither done nor skipped;
- `measure`: a post with no numbers near 24 hours, 3 days or 7 days after posting (results ledger);
- `refresh`: a post the results ledger flags, with its cheapest way to try again;
- `cadence`: how many posts went out in the last 7 days per account (per platform for posts
  without an account) against 2-5 a week;
- `post`: a finished output (a LIVE clip included) that is not posted anywhere and not planned;
- `series`: the next part of a numbered series;
- `trend`: a top-scoring trend product that has no video yet.

Posting more than 5 a week adds little, so at that point nothing new is suggested. The same output is
never suggested twice, and a plan that breaks the rhythm, repeats an output or puts near-identical
outputs close together gets a warning (never a block, like the originality guard).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .originality import NEAR, SAME, compare, display_name, percent
from .preflight import FAIL, WARN
from .projects import product_of
from .results import group_key
from .samples import deadline_state, vietnam_date
from .series import part_label, series_parts

WEEKLY_MIN = 2
WEEKLY_MAX = 5
WEEK = timedelta(days=7)
# Plans and posts of one product closer than this are compared for repeats
CLOSE = timedelta(days=3)
# The silent version and the main video go out on different days
APART = timedelta(hours=24)
# A plan this close to now (or already past) is shown as due
PLAN_LOOKAHEAD = timedelta(hours=24)
# Hours after posting: when a measurement is due, from when a snapshot counts for it, and when the
# window closes (the next one takes over)
MEASURE_WINDOWS = ((24, 24, 68, "24 hours"), (72, 68, 164, "3 days"), (168, 164, 336, "7 days"))
MAX_READY = 8
# Posts per day per account: a hint, never a block (2-5 a week is the healthy rhythm)
DAILY_DEFAULT, DAILY_MIN, DAILY_MAX = 1, 1, 5
MAX_TRENDS = 3
MIN_TREND_SCORE = 50.0

PLATFORMS = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube",
}
# Lower comes first
PRIORITY = {
    "sample_overdue": 0,
    "planned_overdue": 1,
    "sample_due_soon": 2,
    "planned_soon": 3,
    "measure": 4,
    "refresh": 5,
    "cadence": 6,
    "post": 7,
    "series": 8,
    "trend": 9,
}
_RANK = {"video": 0, "carousel": 1, "hook": 2, "reply": 3, "silent": 4, "live": 5}


def output_key(kind: str, source_id: str, variant: str | None) -> tuple[str, str, str]:
    return kind, source_id, variant or ""


def fingerprint_id(kind: str, source_id: str, variant: str | None) -> str:
    """The id the originality guard keeps this output under."""
    if kind == "carousel":
        return f"photos:{source_id}"
    if kind == "dub":
        return f"dub:{source_id}"
    if kind == "live":
        return f"live:{source_id}/{variant}"
    return f"video:{source_id}" + (
        f"/{variant}" if variant else "/silent" if kind == "silent" else ""
    )


def output_name(kind: str, source_id: str, variant: str | None, titles: dict[str, str]) -> str:
    title = titles.get(source_id) or source_id
    number = (variant or "").rpartition("_")[2]
    return {
        "video": f"Video “{title}”",
        "hook": f"Hook {number} of “{title}”",
        "reply": f"Reply video {number} of “{title}”",
        "silent": f"Silent version of “{title}”",
        "carousel": f"Photo post “{title}”",
        "dub": f"Dubbed video “{title}”",
        "live": f"LIVE clip {number} of “{title}”",
    }[kind]


def source_link(kind: str, source_id: str) -> str:
    if kind == "live":
        return f"/live/{source_id}"
    return f"/dub/{source_id}" if kind == "dub" else f"/studio/{source_id}"


def _item(
    kind: str, key: str, priority: str, title: str, why: str, link: str, **extra: Any
) -> dict[str, Any]:
    return {
        "id": f"{kind}:{key}",
        "kind": kind,
        "priority": PRIORITY[priority],
        "title": title,
        "why": why,
        "link": link,
        **extra,
    }


def account_names(accounts: list[dict[str, Any]] | None) -> dict[str, str]:
    return {a["account_id"]: a["label"] for a in accounts or []}


def where(item: dict[str, Any], names: dict[str, str] | None = None) -> str:
    """The platform of a post or plan, with its account's label when it has one."""
    label = item.get("account_label") or (names or {}).get(item.get("account_id") or "")
    platform = PLATFORMS[item["platform"]]
    return f"{label} ({platform})" if label else platform


def _hours(delta: timedelta) -> float:
    return delta.total_seconds() / 3600


def sample_items(samples: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    items = []
    for sample in sorted(samples, key=lambda s: s["post_by"] or today):
        state = deadline_state(sample, today)
        if state is None:
            continue
        days = (sample["post_by"] - today).days
        name = sample["product_title"] or sample["product_id"]
        when = f"{-days} {'day' if days == -1 else 'days'} ago" if days < 0 else f"in {days}d"
        items.append(
            _item(
                "sample",
                sample["sample_id"],
                f"sample_{state}",
                f"Post the sample video for “{name}”"
                + (" (overdue)" if state == "overdue" else ""),
                f"The deadline is {sample['post_by'].isoformat()} ({when}). Missing it lowers "
                "the chance of getting the next sample.",
                "/samples",
            )
        )
    return items


def plan_items(
    plans: list[dict[str, Any]],
    now: datetime,
    titles: dict[str, str],
    names: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    items = []
    for plan in plans:
        if plan["status"] != "planned" or plan["planned_at"] > now + PLAN_LOOKAHEAD:
            continue
        overdue = plan["planned_at"] <= now
        name = output_name(plan["source_kind"], plan["source_id"], plan["variant_id"], titles)
        platform = where(plan, names)
        items.append(
            _item(
                "planned",
                plan["plan_id"],
                "planned_overdue" if overdue else "planned_soon",
                f"Post {name} on {platform}" + (" (the time has passed)" if overdue else ""),
                "Post it yourself, then paste its link in the calendar to mark it done, or skip it.",
                "/today",
            )
        )
    return items


def measure_items(
    described: list[dict[str, Any]], now: datetime, titles: dict[str, str]
) -> list[dict[str, Any]]:
    """Posts with no snapshot near 24 hours, 3 days or 7 days; the window closing soonest first."""
    due = []
    for post in described:
        age = _hours(now - post["posted_at"])
        ages = [_hours(s["captured_at"] - post["posted_at"]) for s in post["snapshots"]]
        for hour, start, end, label in MEASURE_WINDOWS:
            if hour <= age < end and not any(start <= seen < end for seen in ages):
                name = output_name(
                    post["source_kind"], post["source_id"], post["variant_id"], titles
                )
                due.append(
                    (
                        end - age,
                        _item(
                            "measure",
                            f"{post['post_id']}:{hour}",
                            "measure",
                            f"Add the {label} numbers of {name} on {where(post)}",
                            "Read them in TikTok Studio (or the platform's analytics) and add "
                            "them in Results. They are compared with your usual views.",
                            "/results",
                        ),
                    )
                )
                break
    return [item for _, item in sorted(due, key=lambda pair: pair[0])]


def refresh_items(described: list[dict[str, Any]], titles: dict[str, str]) -> list[dict[str, Any]]:
    items = []
    for post in described:
        flag = post["flag"]
        if not flag:
            continue
        name = output_name(post["source_kind"], post["source_id"], post["variant_id"], titles)
        reason = "falling views" if flag["reason"] == "falling" else "weak views"
        link = (
            source_link(post["source_kind"], post["source_id"])
            if flag["action"] in ("new_hook", "reply_video")
            else "/results"
        )
        items.append(
            _item(
                "refresh",
                post["post_id"],
                "refresh",
                f"Refresh {name}: {reason}",
                flag["advice"],
                link,
            )
        )
    return items


def cadence(
    described: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    now: datetime,
    accounts: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Posts of the last 7 days and plans of the next 7 days per account, and per platform for
    those without an account, TikTok first. Every account is listed, even with no post; a platform
    only when in use (TikTok always, unless an account of it is listed)."""
    posted = [group_key(p) for p in described if now - WEEK < p["posted_at"] <= now]
    planned = [
        group_key(p)
        for p in plans
        if p["status"] == "planned" and now <= p["planned_at"] < now + WEEK
    ]
    by_id = {a["account_id"]: a for a in accounts or []}
    used = {*by_id, *posted, *planned}
    if not any(a["platform"] == "tiktok" for a in by_id.values()):
        used.add("tiktok")
    rows = []
    for platform in PLATFORMS:
        groups = [
            platform,
            *sorted(
                (k for k, a in by_id.items() if a["platform"] == platform),
                key=lambda k: by_id[k]["label"],
            ),
        ]
        for key in groups:
            if key not in used:
                continue
            load = posted.count(key) + planned.count(key)
            account = by_id.get(key)
            rows.append(
                {
                    "platform": platform,
                    **({"account_id": key, "account_label": account["label"]} if account else {}),
                    "posted_7d": posted.count(key),
                    "planned_7d": planned.count(key),
                    "state": "low"
                    if load < WEEKLY_MIN
                    else "full"
                    if load >= WEEKLY_MAX
                    else "on_track",
                }
            )
    return rows


def cadence_items(rows: list[dict[str, Any]], has_ready: bool) -> list[dict[str, Any]]:
    items = []
    for row in rows:
        name = (
            f"{row['account_label']} ({PLATFORMS[row['platform']]})"
            if "account_id" in row
            else PLATFORMS[row["platform"]]
        )
        posted = row["posted_7d"]
        load = posted + row["planned_7d"]
        if row["state"] == "low":
            items.append(
                _item(
                    "cadence",
                    row.get("account_id") or row["platform"],
                    "cadence",
                    f"{name}: {posted} {'post' if posted == 1 else 'posts'} in the last 7 days"
                    + (f", {row['planned_7d']} planned" if row["planned_7d"] else ""),
                    f"Posting {WEEKLY_MIN}-{WEEKLY_MAX} times a week gets about 17% more views per "
                    "post than once a week, because more posts give more chances of a breakout. "
                    f"Plan {WEEKLY_MIN - load} more this week"
                    + ("." if has_ready else " (make a video first)."),
                    "/videos" if has_ready else "/products",
                )
            )
        elif row["state"] == "full":
            items.append(
                _item(
                    "cadence",
                    row.get("account_id") or row["platform"],
                    "cadence",
                    f"{name}: {load} posts this week, enough",
                    f"More than {WEEKLY_MAX} a week adds little. Use the time to add numbers and "
                    "see what worked.",
                    "/results",
                )
            )
    return items


def ready_items(
    finished: list[dict[str, Any]],
    taken: set[tuple[str, str, str]],
    titles: dict[str, str],
) -> list[dict[str, Any]]:
    """Finished outputs with no post and no plan, the main video of a project before its variants."""
    left = [
        o
        for o in finished
        if output_key(o["source_kind"], o["source_id"], o["variant_id"]) not in taken
    ]
    left.sort(key=lambda o: (o["source_id"], _RANK[o["source_kind"]], o["variant_id"] or ""))
    items = []
    for output in left[:MAX_READY]:
        kind, source_id, variant = output["source_kind"], output["source_id"], output["variant_id"]
        notes = {
            "silent": " Post it on a different day than the main video.",
            "hook": " It reuses the main video's clips: post it a few days after the main video.",
            "reply": " Post it as a reply to the comment, a few days after the main video.",
        }
        items.append(
            _item(
                "post",
                ":".join(output_key(kind, source_id, variant)),
                "post",
                f"Post {output_name(kind, source_id, variant, titles)}",
                "Finished and not posted anywhere yet. Post it on one account only."
                + notes.get(kind, ""),
                source_link(kind, source_id),
                source={"source_kind": kind, "source_id": source_id, "variant_id": variant},
            )
        )
    return items


def series_items(
    series: list[dict[str, Any]], made: set[str], posted: set[str]
) -> list[dict[str, Any]]:
    """The first part without a finished video; once every part is made and posted, the next one."""
    items = []
    for one in series:
        parts = series_parts(one["projects"], one["project_order"])
        name = one["playlist_name"]
        waiting = next((n for n, project in enumerate(parts, 1) if project not in made), None)
        if waiting is not None:
            link, title = (
                f"/studio/{parts[waiting - 1]}",
                f"Finish {part_label(waiting)} of “{name}”",
            )
        elif parts and all(project in posted for project in parts):
            link, title = "/products", f"Make {part_label(len(parts) + 1)} of “{name}”"
        else:
            continue
        items.append(
            _item(
                "series",
                one["product_id"],
                "series",
                title,
                "Viewers who come back for the next part are rewarded: a numbered series in one "
                "playlist keeps them coming.",
                link,
            )
        )
    return items


def trend_items(products: list[dict[str, Any]], started: set[str]) -> list[dict[str, Any]]:
    """The best-scoring collected products that have no video (not even a script) yet."""
    items = []
    for product in products:
        product_id = product["product_id"]
        if product_id is None or product_id in started or product["score"] < MIN_TREND_SCORE:
            continue
        best = max(product["why"], key=lambda part: part["points"])
        items.append(
            _item(
                "trend",
                product_id,
                "trend",
                f"Make a video for “{product['product_title'] or product['name']}”",
                f"Opportunity score {product['score']:g} of 100; its strongest part is "
                f"{best['factor']}: {best['detail']}. No video yet.",
                f"/studio/{product_id}",
            )
        )
    return items[:MAX_TRENDS]


def preflight_output(kind: str, variant: str | None) -> str | None:
    """The `output` of the product preflight for a finished output, None when it has no such check
    (dubbed videos and LIVE clips)."""
    return {"video": "video", "silent": "silent", "carousel": "photos"}.get(kind) or (
        variant if kind in ("hook", "reply") else None
    )


def fix_first(result: dict[str, Any]) -> dict[str, Any]:
    """The preflight result as a small badge: how many checks fail or warn, and the first problem
    (a failure before a warning)."""
    problems = sorted(
        (c for c in result["checks"] if c["status"] in (FAIL, WARN)),
        key=lambda c: c["status"] != FAIL,
    )
    first = problems[0] if problems else None
    text = first and (f"{first['label']}: {first['reason']}" if first["reason"] else first["label"])
    return {
        "verdict": result["verdict"],
        "fail": result["counts"][FAIL],
        "warn": result["counts"][WARN],
        "first_problem": text,
    }


def day_summary(
    plans: list[dict[str, Any]], described: list[dict[str, Any]], now: datetime, today: date
) -> dict[str, int]:
    """Posts made today (Vietnam date), plans still ahead today, and plans whose time has passed
    without being done or skipped."""
    open_plans = [p for p in plans if p["status"] == "planned"]
    return {
        "posted": sum(1 for p in described if vietnam_date(p["posted_at"]) == today),
        "planned": sum(
            1
            for p in open_plans
            if p["planned_at"] >= now and vietnam_date(p["planned_at"]) == today
        ),
        "missed": sum(1 for p in open_plans if p["planned_at"] < now),
    }


def busy_days(
    plans: list[dict[str, Any]],
    described: list[dict[str, Any]],
    today: date,
    target: int,
    names: dict[str, str],
) -> list[dict[str, Any]]:
    """The days from today on with more posts and plans than `target` on one account (one
    platform while it has no account), soonest first."""
    counts: dict[tuple[date, str], int] = {}
    where_of: dict[str, dict[str, Any]] = {}
    for item, moment in [
        *((p, p["posted_at"]) for p in described),
        *((p, p["planned_at"]) for p in plans if p["status"] == "planned"),
    ]:
        key = (vietnam_date(moment), group_key(item))
        counts[key] = counts.get(key, 0) + 1
        where_of[key[1]] = item
    return [
        {"date": day.isoformat(), "name": where(where_of[key], names), "count": count}
        for (day, key), count in sorted(counts.items())
        if day >= today and count > target
    ]


def build_board(
    *,
    now: datetime,
    today: date,
    described: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    finished: list[dict[str, Any]],
    series: list[dict[str, Any]],
    trends: list[dict[str, Any]],
    projects: list[str],
    titles: dict[str, str],
    accounts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The prioritized to-do list and the weekly cadence."""
    taken = {output_key(p["source_kind"], p["source_id"], p["variant_id"]) for p in described}
    taken |= {
        output_key(p["source_kind"], p["source_id"], p["variant_id"])
        for p in plans
        if p["status"] == "planned"
    }
    rows = cadence(described, plans, now, accounts)
    ready = ready_items(finished, taken, titles)
    if all(row["state"] == "full" for row in rows):
        ready = []
    main_made = {o["source_id"] for o in finished if o["source_kind"] == "video"}
    main_posted = {p["source_id"] for p in described if p["source_kind"] == "video"}
    items = [
        *sample_items(samples, today),
        *plan_items(plans, now, titles, account_names(accounts)),
        *measure_items(described, now, titles),
        *refresh_items(described, titles),
        *cadence_items(rows, bool(ready)),
        *ready,
        *series_items(series, main_made, main_posted),
        *trend_items(trends, {product_of(project) for project in projects}),
    ]
    items.sort(key=lambda item: item["priority"])
    return {"items": items, "cadence": rows}


def _events(
    described: list[dict[str, Any]], plans: list[dict[str, Any]], skip: str
) -> list[dict[str, Any]]:
    """Every post made and every post still planned, apart from the plan `skip`."""
    return [
        *({**p, "at": p["posted_at"], "plan": False} for p in described),
        *(
            {**p, "at": p["planned_at"], "plan": True}
            for p in plans
            if p["status"] == "planned" and p["plan_id"] != skip
        ),
    ]


def too_many(times: list[datetime], new: datetime) -> bool:
    """Whether some 7 days that include `new` would hold more than 5 posts."""
    every = sorted([*times, new])
    return any(
        start <= new < start + WEEK
        and sum(1 for t in every if start <= t < start + WEEK) > WEEKLY_MAX
        for start in every
    )


def plan_warnings(
    plan: dict[str, Any],
    described: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    fingerprints: dict[str, dict[str, Any]],
    names: dict[str, str] | None = None,
) -> list[dict[str, str]]:
    """What is wrong with a plan: the output is already posted or planned (on another account too),
    it breaks the 2-5 a week rhythm of its account, the silent version is on the same day as its
    main video, or it is nearly the same as another output of the product posted or planned close
    by, on the same account or on another account of the platform (judged from the fingerprints the
    originality guard has taken). `names` maps account ids to labels."""
    kind, source_id, variant, platform = (
        plan["source_kind"],
        plan["source_id"],
        plan["variant_id"],
        plan["platform"],
    )
    events = _events(described, plans, plan.get("plan_id", ""))
    warnings = []

    def warn(code: str, message: str) -> None:
        warnings.append({"code": code, "message": message})

    same = [
        e
        for e in events
        if output_key(e["source_kind"], e["source_id"], e["variant_id"])
        == output_key(kind, source_id, variant)
    ]
    for event in same:
        state = "planned" if event["plan"] else "posted"
        other_account = bool(event.get("account_id")) and (
            event.get("account_id") != plan.get("account_id")
        )
        warn(
            "same_output",
            f"This output is already {state} on {where(event, names)}. "
            + (
                "The same video on two accounts is penalised: platforms count it as unoriginal "
                "content and cut the reach of the accounts."
                if other_account
                else "Posting the same video twice, or on several accounts, splits its reach and "
                "looks like a repeat."
            ),
        )
    mine = [e for e in events if group_key(e) == group_key(plan)]
    if too_many([e["at"] for e in mine], plan["planned_at"]):
        warn(
            "cadence",
            f"This would be more than {WEEKLY_MAX} posts in 7 days on {where(plan, names)}. "
            f"Keep to {WEEKLY_MIN}-{WEEKLY_MAX} a week.",
        )
    pair = {"video": "silent", "silent": "video"}.get(kind)
    if pair and any(
        e["source_id"] == source_id
        and e["source_kind"] == pair
        and abs(e["at"] - plan["planned_at"]) < APART
        for e in mine
    ):
        warn(
            "silent_same_day",
            "The silent version and the main video use the same clips: post them on different days.",
        )
    target = fingerprints.get(fingerprint_id(kind, source_id, variant))
    for event in (e for e in events if e["platform"] == platform):
        separate = group_key(event) != group_key(plan)
        if separate and not (event.get("account_id") and plan.get("account_id")):
            continue
        other = fingerprints.get(
            fingerprint_id(event["source_kind"], event["source_id"], event["variant_id"])
        )
        if (
            target is None
            or other is None
            or other is target
            or product_of(event["source_id"]) != product_of(source_id)
            or abs(event["at"] - plan["planned_at"]) >= CLOSE
        ):
            continue
        score = compare(target, other)["score"]
        if score >= NEAR:
            what = "the same as" if score >= SAME else "very close to"
            state = "planned" if event["plan"] else "posted"
            if separate:
                warn(
                    "similar_other_account",
                    f"This is {what} {display_name(other)} ({percent(score)}%), which is "
                    f"{state} on {where(event, names)} within {CLOSE.days} days. Near-identical "
                    "videos on two accounts look like an account network: make this one different "
                    "or leave more time.",
                )
            else:
                warn(
                    "too_similar",
                    f"This is {what} {display_name(other)} ({percent(score)}%), which is "
                    f"{state} within {CLOSE.days} days. Leave more time between them or change "
                    "this one.",
                )
    return warnings
