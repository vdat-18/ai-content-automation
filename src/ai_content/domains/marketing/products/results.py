"""The results ledger: where each output was posted, its numbers over time and what won.

A post is judged against the account's own baseline, the median views of its posts on the same
account (or, when it has none, on the same platform) measured a day or more after posting, never
against a "virality score". Grouping the
posts by what they were made of (format, hook, selling angle, music, keyword, length) shows what
won on this account, with a warning while a group has too few posts to trust.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any
from uuid import uuid4

from .briefing import HOOK_TYPES, VIDEO_FORMATS
from .media_store import MediaStore
from .post_costs import median_per_1k, post_cost, source_costs
from .result_metrics import METRICS, Reading, read_export, read_labels, same_url, tiktok_video_id
from .result_repository import CHANGEABLE, PostgresResultRepository
from .samples import vietnam_hour
from .winning_hooks import hook_lists, product_ids

BASELINE_AGE = timedelta(hours=24)
FEW_POSTS = 5
WINDOW_HOURS = 3
# A window needs this many measured posts to be named: one lucky post is not a pattern
MIN_WINDOW_POSTS = 2
LOW_RATIO = 0.5
REVIEW_AGE = timedelta(days=3)
# Three daily view counts in a row, each lower than the one before
FALLING_STEPS = 3
# Percent of viewers who watch to the end below which the opening is the likely problem
EARLY_EXIT_COMPLETION = 30.0

KIND_LABELS = {
    "video": "Product video",
    "hook": "Hook variant",
    "carousel": "Photo post",
    "reply": "Reply video",
    "silent": "Silent version",
    "dub": "Dubbed video",
    "live": "LIVE clip",
}
# Outputs whose opening can be remade from the same clips, and those a reply video can follow
_HOOK_KINDS = frozenset({"video", "hook"})
_PROJECT_KINDS = frozenset({"video", "hook", "carousel", "reply", "silent"})
# Outputs filmed in the brief's video format, and those that open with the brief's hook
_FORMAT_KINDS = frozenset({"video", "hook", "reply", "silent"})
_BRIEF_HOOK_KINDS = frozenset({"video", "silent"})
_VARIANT_PREFIX = {"hook": "hook_", "reply": "reply_", "live": "clip_"}


VARIANT_RULE = (
    "A hook variant needs its hook id (hook_N), a reply video its reply id "
    "(reply_N), a LIVE clip its clip id (clip_N), and other outputs none"
)


def variant_fits(kind: str, variant: str | None) -> bool:
    prefix = _VARIANT_PREFIX.get(kind)
    return (variant is None) == (prefix is None) and (not variant or variant.startswith(prefix))


class ResultNotFound(LookupError):
    pass


class ResultConflict(Exception):
    pass


def group_key(item: dict[str, Any]) -> str:
    """The account of a post or plan, or its platform while it has none."""
    return item.get("account_id") or item["platform"]


async def check_account(
    repository: PostgresResultRepository, account_id: str | None, platform: str
) -> None:
    """An account must exist and be on the platform of the post."""
    if not account_id:
        return
    account = await repository.get_account(account_id)
    if account is None:
        raise ResultNotFound("No such account")
    if account["platform"] != platform:
        raise ValueError(f"This account is on {account['platform']}, not {platform}")


def at_least(value: float, bound: float) -> bool:
    """`value >= bound` for ratios that are written with two decimals: a margin of exactly 1.3
    times must pass even when the float product lands a hair above it (1.3 * 0.9 > 1.17)."""
    return value >= bound - 1e-9


def _age(post: dict[str, Any], at: datetime) -> timedelta:
    return at - post["posted_at"]


def reference_views(post: dict[str, Any], snapshots: list[dict[str, Any]]) -> int | None:
    """Views of the first snapshot taken at least 24 hours after posting: the number compared
    with the baseline, so every post is compared at about the same age."""
    return next(
        (
            int(s["views"])
            for s in snapshots
            if s["views"] is not None and _age(post, s["captured_at"]) >= BASELINE_AGE
        ),
        None,
    )


def daily_views(post: dict[str, Any], snapshots: list[dict[str, Any]]) -> list[float]:
    """Views per day between consecutive snapshots, starting from zero when it was posted."""
    points = [(post["posted_at"], 0.0)] + [
        (s["captured_at"], float(s["views"])) for s in snapshots if s["views"] is not None
    ]
    rates = []
    for (start, before), (end, after) in pairwise(points):
        days = (end - start).total_seconds() / 86400
        if days > 0:
            rates.append(round(max(after - before, 0.0) / days, 1))
    return rates


def steadily_falling(rates: list[float]) -> bool:
    recent = rates[-FALLING_STEPS:]
    return len(recent) == FALLING_STEPS and all(b < a for a, b in pairwise(recent))


def suggestion(post: dict[str, Any], latest: dict[str, Any] | None, reason: str) -> dict[str, str]:
    """The cheapest way to give a weak post another chance. Reposting the same video is never
    suggested: platforms treat it as a duplicate."""
    latest = latest or {}
    completion = latest.get("completion_rate")
    if (
        completion is not None
        and completion < EARLY_EXIT_COMPLETION
        and post["source_kind"] in (_HOOK_KINDS)
    ):
        return {
            "action": "new_hook",
            "advice": f"Only {completion:g}% watch to the end, so the opening loses people: make "
            "a new hook variant from the same clips (no new clip is paid for).",
        }
    if reason == "falling" and latest.get("comments") and post["source_kind"] in _PROJECT_KINDS:
        return {
            "action": "reply_video",
            "advice": "Views are falling but people comment: answer the top comment with a reply "
            "video, which sends viewers back to this post.",
        }
    return {
        "action": "new_cover_keyword",
        "advice": "Try a new cover and a search keyword in the caption (free). If the platform "
        "does not let you edit the post, use them on the next post of this product.",
    }


def baselines(views_by_group: dict[str, list[int]]) -> dict[str, dict[str, Any]]:
    """Median views per account id, or per platform name for the posts without an account."""
    return {
        group: {"median_views": statistics.median(views), "posts": len(views)}
        for group, views in views_by_group.items()
        if views
    }


def _length(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds <= 15:
        return "15 s or less"
    if seconds <= 30:
        return "16-30 s"
    return "31-60 s" if seconds <= 60 else "over 60 s"


def _music(post: dict[str, Any]) -> str | None:
    return None if post["music"] is None else ("With music" if post["music"] else "No music")


_ATTRIBUTES: tuple[tuple[str, str, Callable[[dict[str, Any]], str | None]], ...] = (
    ("format", "Output", lambda post: KIND_LABELS[post["source_kind"]]),
    ("video_format", "Video format", lambda post: VIDEO_FORMATS.get(post["video_format"])),
    ("hook_type", "Hook type", lambda post: HOOK_TYPES.get(post["hook_type"])),
    ("hook", "Hook", lambda post: post["hook_text"] or None),
    ("selling_angle", "Selling angle", lambda post: post["selling_angle"] or None),
    ("music", "Music", _music),
    ("search_keyword", "Search keyword", lambda post: post["search_keyword"] or "No keyword"),
    ("length", "Length", lambda post: _length(post["duration_seconds"])),
    ("platform", "Platform", lambda post: post["platform"]),
    ("account", "Account", lambda post: post.get("account_label")),
)


def what_wins(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For each attribute, its values with the number of posts and their median ratio to the
    baseline, best first; a value with fewer than 5 posts is marked as too few to trust."""
    table = []
    for key, label, value_of in _ATTRIBUTES:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for post in posts:
            value = value_of(post)
            if post["ratio"] is not None and value is not None:
                groups[value].append(post)
        rows = [
            {
                "value": value,
                "posts": len(members),
                "median_ratio": round(statistics.median(p["ratio"] for p in members), 2),
                "few": len(members) < FEW_POSTS,
                "median_cost_per_1k_views": median_per_1k(members),
            }
            for value, members in groups.items()
        ]
        rows.sort(key=lambda row: (-row["median_ratio"], -row["posts"], row["value"]))
        table.append({"attribute": key, "label": label, "rows": rows})
    return table


def analyse(
    posts: list[dict[str, Any]],
    snapshots: list[dict[str, Any]],
    now: datetime,
    accounts: list[dict[str, Any]] | None = None,
    sources: dict[str, dict[str, int]] | None = None,
    posts_per_source: Counter[str] | None = None,
) -> dict[str, Any]:
    """Each post with its snapshots, ratio to its account's baseline (its platform's while it has
    no account) and any warning; the baselines; and what won. With `sources` (the spend of each
    project, see post_costs.py) each post also gets its cost and return."""
    names = {a["account_id"]: a for a in accounts or []}
    by_post: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for snapshot in sorted(snapshots, key=lambda s: s["captured_at"]):
        by_post[snapshot["post_id"]].append(snapshot)
    views_by_group: dict[str, list[int]] = defaultdict(list)
    references = {}
    for post in posts:
        references[post["post_id"]] = reference_views(post, by_post[post["post_id"]])
        if references[post["post_id"]] is not None:
            views_by_group[group_key(post)].append(references[post["post_id"]])
    base = baselines(views_by_group)
    for key, entry in base.items():
        account = names.get(key)
        entry.update(
            account_id=account and key,
            platform=account["platform"] if account else key,
            label=account["label"] if account else key,
        )

    described = []
    for post in posts:
        own = by_post[post["post_id"]]
        reference = references[post["post_id"]]
        median = base.get(group_key(post), {}).get("median_views")
        thin = base.get(group_key(post), {}).get("posts", 0) < FEW_POSTS
        raw_ratio = reference / median if reference is not None and median else None
        ratio = None if raw_ratio is None else round(raw_ratio, 2)
        rates = daily_views(post, own)
        reason = None
        if _age(post, now) >= REVIEW_AGE:
            if raw_ratio is not None and raw_ratio < LOW_RATIO:
                reason = "low"
            elif steadily_falling(rates):
                reason = "falling"
        latest = own[-1] if own else None
        described.append(
            {
                **post,
                "account_label": names.get(post.get("account_id") or "", {}).get("label"),
                "source_label": KIND_LABELS[post["source_kind"]],
                "age_days": round(_age(post, now).total_seconds() / 86400, 1),
                "snapshots": own,
                "latest": latest,
                "reference_views": reference,
                "ratio": ratio,
                "thin_baseline": thin,
                "daily_views": rates,
                "flag": reason and {"reason": reason, **suggestion(post, latest, reason)},
                **(
                    {"cost": post_cost(post, own, sources, posts_per_source or Counter())}
                    if sources is not None
                    else {}
                ),
            }
        )
    return {
        "posts": described,
        "baselines": base,
        "thin_baseline": any(entry["posts"] < FEW_POSTS for entry in base.values()),
        "accounts": accounts or [],
        "wins": what_wins(described),
    }


def best_hours(posts: list[dict[str, Any]]) -> dict[str, Any]:
    """The Vietnam-time window with the highest median ratio among the measured posts of one
    account (posts as returned by `analyse`). Needs FEW_POSTS measured posts; the result comes only
    from this account's own history."""
    measured = [p for p in posts if p["ratio"] is not None]
    if len(measured) < FEW_POSTS:
        return {"measured": len(measured), "needed": FEW_POSTS - len(measured), "best": None}
    windows: dict[int, list[float]] = defaultdict(list)
    for post in measured:
        windows[vietnam_hour(post["posted_at"]) // WINDOW_HOURS * WINDOW_HOURS].append(post["ratio"])
    rows = [
        {
            "start_hour": start,
            "end_hour": start + WINDOW_HOURS,
            "posts": len(ratios),
            "median_ratio": round(statistics.median(ratios), 2),
        }
        for start, ratios in windows.items()
        if len(ratios) >= MIN_WINDOW_POSTS
    ]
    rows.sort(key=lambda row: (-row["median_ratio"], -row["posts"], row["start_hour"]))
    return {"measured": len(measured), "needed": 0, "best": rows[0] if rows else None, "windows": rows}


def _report(reading: Reading, imported: int, unmatched: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "matched_columns": reading.matched,
        "ignored_columns": reading.ignored,
        "has_post_column": any(f in {"post_url", "video_id"} for f in reading.matched.values()),
        "rows": len(reading.rows),
        "imported": imported,
        "unmatched": unmatched,
    }


class ResultService:
    def __init__(
        self,
        repository: PostgresResultRepository,
        media: MediaStore,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        prices: dict[str, int] | None = None,
    ) -> None:
        self._repository = repository
        self._media = media
        self._now = now
        self._prices = prices

    async def ledger(self, account: str | None = None) -> dict[str, Any]:
        """The ledger; `account` is an account id, or "unassigned", to show only those posts."""
        posts = await self._repository.list_posts()
        posts_per_source = Counter(p["source_id"] for p in posts)
        if account is not None:
            posts = [p for p in posts if (p["account_id"] or "unassigned") == account]
        return analyse(
            posts,
            await self._repository.snapshots(),
            self._now(),
            await self._repository.list_accounts(),
            await self.source_costs(),
            posts_per_source,
        )

    async def best_hours(self, account_id: str) -> dict[str, Any]:
        """Best posting window of an account; ratios are against that account's own baseline."""
        await self._account(account_id)
        return best_hours((await self.ledger(account_id))["posts"])

    async def hooks(self) -> dict[str, Any]:
        """The hooks that won, and those to avoid, with the title of their product."""
        posts = (await self.ledger())["posts"]
        titles = await self._repository.product_titles(product_ids(posts))
        return hook_lists(posts, titles, LOW_RATIO)

    async def source_costs(self) -> dict[str, dict[str, int]] | None:
        """Spend of every project and dub from the usage ledger; None when no prices are set."""
        if self._prices is None:
            return None
        return source_costs(await self._repository.usage_by_source(), self._prices)

    async def accounts(self) -> list[dict[str, Any]]:
        return await self._repository.list_accounts()

    async def create_account(self, values: dict[str, Any]) -> dict[str, Any]:
        if await self._repository.account_taken(values["platform"], values["label"]):
            raise ResultConflict("This account is already listed")
        account = {"niche": "", **values, "account_id": uuid4().hex}
        await self._repository.create_account(account)
        return await self._account(account["account_id"])

    async def update_account(self, account_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """The label and the niche note change; the platform does not."""
        current = await self._account(account_id)
        label = changes.get("label", current["label"])
        if await self._repository.account_taken(current["platform"], label, other_than=account_id):
            raise ResultConflict("This account is already listed")
        await self._repository.update_account(account_id, changes)
        return await self._account(account_id)

    async def delete_account(self, account_id: str) -> None:
        if not await self._repository.delete_account(account_id):
            raise ResultNotFound("No such account")

    async def _account(self, account_id: str) -> dict[str, Any]:
        account = await self._repository.get_account(account_id)
        if account is None:
            raise ResultNotFound("No such account")
        return account

    async def create_post(self, values: dict[str, Any]) -> dict[str, Any]:
        kind, variant = values["source_kind"], values.get("variant_id")
        if not variant_fits(kind, variant):
            raise ValueError(VARIANT_RULE)
        if not await self._repository.source_exists(kind, values["source_id"]):
            raise ResultNotFound("No such video, photo post or dub")
        await check_account(self._repository, values.get("account_id"), values["platform"])
        if await self._repository.url_taken(values["post_url"]):
            raise ResultConflict("This post is already in the ledger")
        brief = (
            await self._repository.brief_attributes(values["source_id"])
            if kind in _PROJECT_KINDS
            else {}
        )
        post = {
            "variant_id": None,
            "music": None,
            "duration_seconds": None,
            **values,
            "post_id": uuid4().hex,
            "platform_post_id": self._platform_id(values["platform"], values["post_url"]),
            "hook_text": values.get("hook_text") or await self._hook_text(values),
            "selling_angle": values.get("selling_angle") or brief.get("selling_angle", ""),
            "video_format": values.get("video_format")
            or (brief.get("format", "") if kind in _FORMAT_KINDS else ""),
            "hook_type": values.get("hook_type")
            or (brief.get("hook_type", "") if kind in _BRIEF_HOOK_KINDS else ""),
            "search_keyword": values.get("search_keyword") or "",
        }
        await self._repository.create_post(post)
        return await self._get(post["post_id"])

    async def update_post(self, post_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        current = await self._get(post_id)
        if "post_url" in changes and await self._repository.url_taken(
            changes["post_url"], other_than=post_id
        ):
            raise ResultConflict("This post is already in the ledger")
        if changes.get("account_id") or "platform" in changes:
            await check_account(
                self._repository,
                changes["account_id"] if "account_id" in changes else current["account_id"],
                changes.get("platform", current["platform"]),
            )
        if "post_url" in changes or "platform" in changes:
            changes["platform_post_id"] = self._platform_id(
                changes.get("platform", current["platform"]),
                changes.get("post_url", current["post_url"]),
            )
        await self._repository.update_post(
            post_id, {k: v for k, v in changes.items() if k in CHANGEABLE}
        )
        return await self._get(post_id)

    async def delete_post(self, post_id: str) -> None:
        if not await self._repository.delete_post(post_id):
            raise ResultNotFound("No such post")

    async def add_snapshot(
        self, post_id: str, metrics: dict[str, Any], captured_at: datetime | None
    ) -> dict[str, Any]:
        await self._get(post_id)
        await self._repository.add_snapshots(
            [self._snapshot(post_id, metrics, captured_at, "form")]
        )
        return await self._get(post_id)

    async def delete_snapshot(self, snapshot_id: str) -> None:
        if not await self._repository.delete_snapshot(snapshot_id):
            raise ResultNotFound("No such snapshot")

    async def import_export(self, text: str, captured_at: datetime | None) -> dict[str, Any]:
        """Add a snapshot for every row of a CSV export that names a post of the ledger."""
        return await self._store(read_export(text), captured_at, "csv")

    async def capture_page(
        self, page_url: str, pairs: list[tuple[str, str]], captured_at: datetime | None
    ) -> dict[str, Any]:
        """Add a snapshot from the numbers shown on one post's analytics page."""
        reading = read_labels(pairs)
        row = reading.rows[0]
        row["post_url"] = row["post_url"] or page_url
        row["video_id"] = row["video_id"] or tiktok_video_id(page_url)
        return await self._store(reading, captured_at, "extension")

    async def _store(
        self, reading: Reading, captured_at: datetime | None, source: str
    ) -> dict[str, Any]:
        posts = await self._repository.list_posts()
        by_id = {p["platform_post_id"]: p["post_id"] for p in posts if p["platform_post_id"]}
        by_url = {same_url(p["post_url"]): p["post_id"] for p in posts}
        snapshots, unmatched = [], []
        for row in reading.rows:
            post_id = by_id.get(row["video_id"] or "") or by_url.get(
                same_url(row["post_url"] or "")
            )
            if post_id is None or not row["metrics"]:
                unmatched.append(
                    {
                        "line": row.get("line"),
                        "post": row["post_url"] or row["video_id"],
                        "reason": "no numbers" if post_id else "not in the ledger",
                    }
                )
                continue
            snapshots.append(self._snapshot(post_id, row["metrics"], captured_at, source))
        await self._repository.add_snapshots(snapshots)
        return _report(reading, len(snapshots), unmatched)

    def _snapshot(
        self, post_id: str, metrics: dict[str, Any], captured_at: datetime | None, source: str
    ) -> dict[str, Any]:
        return {
            **{name: metrics.get(name) for name in METRICS},
            "snapshot_id": uuid4().hex,
            "post_id": post_id,
            "captured_at": captured_at or self._now(),
            "source": source,
        }

    @staticmethod
    def _platform_id(platform: str, post_url: str) -> str | None:
        return tiktok_video_id(post_url) if platform == "tiktok" else None

    async def _hook_text(self, values: dict[str, Any]) -> str:
        """The text of the hook variant that was posted, from the hooks saved in the studio."""
        if values["source_kind"] != "hook":
            return ""
        relative = f"videos/{values['source_id']}/hooks.json"
        if not await self._media.exists(relative):
            return ""
        saved = json.loads(await self._media.read(relative))
        return next(
            (h["text"] for h in saved.get("hooks") or [] if h["id"] == values["variant_id"]), ""
        )

    async def _get(self, post_id: str) -> dict[str, Any]:
        post = await self._repository.get_post(post_id)
        if post is None:
            raise ResultNotFound("No such post")
        return post
