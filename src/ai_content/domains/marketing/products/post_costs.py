"""What each posted output cost and what it earned: cost per 1,000 views and per order.

The usage ledger records spend per project (`run_id`), not per output, so the spend of a project
(or a dub) is split evenly between the posts made from it. A source with no priced request is
"unknown", never zero: its posts are left out of every sum and median. Only requests with a
known price count (see config/model_prices.json), so a "partial" cost is a floor.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from .costs import cost_ledger

MEASURE_AGE = timedelta(hours=24)


def source_costs(rows: list[dict[str, Any]], prices: dict[str, int]) -> dict[str, dict[str, int]]:
    """Priced spend and unpriced request count of every project or dub with ledger rows."""
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_source[row["run_id"]].append(row)
    costs = {}
    for source, source_rows in by_source.items():
        if all(row["status"] != "succeeded" for row in source_rows):
            continue  # only failed requests: nothing was delivered, so the cost is unknown
        ledger = cost_ledger(source_rows, 0, prices)
        costs[source] = {"vnd": ledger["vnd"], "unpriced_requests": ledger["unpriced_requests"]}
    return costs


def cost_status(entry: dict[str, int] | None) -> str:
    """ "unknown" without a priced request, "partial" while some requests are unpriced."""
    if entry is None or (entry["vnd"] == 0 and entry["unpriced_requests"] > 0):
        return "unknown"
    return "partial" if entry["unpriced_requests"] else "known"


def measured_snapshot(
    post: dict[str, Any], snapshots: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, bool]:
    """The latest snapshot with views taken 24 hours or more after posting; failing that the
    latest one with views, marked early."""
    viewed = [s for s in snapshots if s["views"] is not None]
    late = [s for s in viewed if s["captured_at"] - post["posted_at"] >= MEASURE_AGE]
    if late:
        return late[-1], False
    return (viewed[-1], True) if viewed else (None, False)


def post_cost(
    post: dict[str, Any],
    snapshots: list[dict[str, Any]],
    sources: dict[str, dict[str, int]],
    posts_per_source: Counter[str],
) -> dict[str, Any]:
    """The cost of one post and what it returned; a value that cannot be known is None."""
    entry = sources.get(post["source_id"])
    status = cost_status(entry)
    shared = posts_per_source[post["source_id"]] or 1
    vnd = round(entry["vnd"] / shared) if entry is not None and status != "unknown" else None
    snapshot, early = measured_snapshot(post, snapshots)
    views = snapshot["views"] if snapshot else None
    orders = snapshot["orders"] if snapshot else None
    gmv = snapshot["gmv"] if snapshot else None
    return {
        "vnd": vnd,
        "status": status,
        "shared_by": shared,
        "views": views,
        "measured_early": early,
        "orders": orders,
        "gmv": gmv,
        "per_1k_views": round(vnd / views * 1000, 1) if vnd is not None and views else None,
        "per_order": round(vnd / orders) if vnd is not None and orders else None,
        "gmv_minus_cost": round(gmv - vnd) if vnd is not None and gmv is not None else None,
    }


def median_per_1k(posts: Iterable[dict[str, Any]]) -> float | None:
    """Median cost per 1,000 views of the posts that have one; None when no post does or the
    posts carry no cost."""
    values = [
        c["per_1k_views"] for p in posts if (c := p.get("cost")) and c["per_1k_views"] is not None
    ]
    return round(statistics.median(values), 1) if values else None


def _extreme(post: dict[str, Any]) -> dict[str, Any]:
    cost = post["cost"]
    return {
        "post_id": post["post_id"],
        "post_url": post["post_url"],
        "source_label": post["source_label"],
        "platform": post["platform"],
        "vnd": cost["vnd"],
        "views": cost["views"],
        "per_1k_views": cost["per_1k_views"],
    }


def cost_summary(
    posts: list[dict[str, Any]],
    sources: dict[str, dict[str, int]],
    finished: list[dict[str, Any]],
) -> dict[str, Any]:
    """Spend on what was posted, views, cost per 1,000 views, spend on finished outputs that
    were never posted, and the cheapest and dearest post per 1,000 views."""
    posted = {p["source_id"] for p in posts}
    counted = [p for p in posts if p["cost"]["vnd"] is not None]
    with_views = [p for p in counted if p["cost"]["views"]]
    views = sum(p["cost"]["views"] for p in with_views)
    cost_of_viewed = sum(p["cost"]["vnd"] for p in with_views)
    priced = {s for s in posted if cost_status(sources.get(s)) != "unknown"}
    idle = {o["source_id"] for o in finished} - posted
    idle_priced = {s for s in idle if cost_status(sources.get(s)) != "unknown"}
    posted_outputs = {(p["source_kind"], p["source_id"], p["variant_id"]) for p in posts}
    ranked = sorted(
        (p for p in posts if p["cost"]["per_1k_views"] is not None),
        key=lambda p: (p["cost"]["per_1k_views"], p["post_id"]),
    )
    return {
        "spent_vnd": sum(sources[s]["vnd"] for s in priced),
        "posts": len(posts),
        "posts_without_cost": len(posts) - len(counted),
        "views": views,
        "per_1k_views": round(cost_of_viewed / views * 1000, 1) if views else None,
        "unposted_outputs": sum(
            (o["source_kind"], o["source_id"], o["variant_id"]) not in posted_outputs
            for o in finished
        ),
        "unposted_vnd": sum(sources[s]["vnd"] for s in idle_priced),
        "unposted_unknown": len(idle) - len(idle_priced),
        "cheapest": _extreme(ranked[0]) if ranked else None,
        "dearest": _extreme(ranked[-1]) if ranked else None,
    }
