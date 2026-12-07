"""Experiments: compare 2-4 variants of ONE attribute of a product's videos, then judge honestly.

Each variant is judged by the posts linked to it, through their ratio to the account's baseline
(see results.py). The verdict is plain code and deliberately cautious:

- every variant needs MIN_MEASURED posts measured 24 hours or more after posting, otherwise the
  verdict is "too few data";
- a winner needs a median ratio of at least WIN_MARGIN times the next variant's, otherwise the
  difference is treated as noise ("no clear winner").

Even a winner is a hint from a handful of posts, not a proof.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from .briefing import HOOK_TYPES, VIDEO_FORMATS
from .experiment_repository import PostgresExperimentRepository
from .projects import product_of
from .result_repository import PostgresResultRepository
from .results import ResultConflict, ResultNotFound, analyse, at_least

MIN_VARIANTS, MAX_VARIANTS = 2, 4
MIN_MEASURED = 2
WIN_MARGIN = 1.3
# Days between two planned posts of an experiment, so the account keeps 2-5 posts a week
SPACING_DAYS = 2
# When to look at a post again; a number counts for the last mark it passed
CHECKPOINTS = (
    ("24 h", timedelta(hours=24)),
    ("72 h", timedelta(hours=72)),
    ("7 d", timedelta(days=7)),
)

_MUSIC = {"music": "With music", "no_music": "No music"}
TEMPLATES = (
    {
        "attribute": "hook_type",
        "title": "Hook type",
        "hypothesis": "A shock opening gets more views than a story or bold-claim opening "
        "(on TikTok Shop, US/UK, a descriptive pattern with no controls; test it on this account).",
        "labels": list(HOOK_TYPES),
        "label_names": HOOK_TYPES,
        "outputs": "Hook variants of the same video (hook_N)",
    },
    {
        "attribute": "video_format",
        "title": "Video format",
        "hypothesis": "Hands using the product and step-by-step tutorials get more views than a "
        "personal review (descriptive pattern elsewhere; test it on this account).",
        "labels": list(VIDEO_FORMATS),
        "label_names": VIDEO_FORMATS,
        "outputs": "One video per format, still to make",
    },
    {
        "attribute": "cover",
        "title": "Cover",
        "hypothesis": "A different cover image makes more people open the video.",
        "labels": [],
        "label_names": {},
        "outputs": "Cover variants of the same video (name each, for example cover A)",
    },
    {
        "attribute": "music",
        "title": "Music or no music",
        "hypothesis": "The silent version gets as many views as the version with music, or more.",
        "labels": list(_MUSIC),
        "label_names": _MUSIC,
        "outputs": "The video and its silent version, or a no-music version",
    },
    {
        "attribute": "search_keyword",
        "title": "Search keyword",
        "hypothesis": "A keyword people search for in the caption brings more views from search.",
        "labels": [],
        "label_names": {},
        "outputs": "Posts of the same kind with a different keyword in the caption",
    },
)
_FIXED = {t["attribute"]: set(t["labels"]) for t in TEMPLATES if t["labels"]}


def judge(variants: list[dict[str, Any]]) -> dict[str, Any]:
    """The verdict from each variant's posts (described posts with a `ratio`, None until a post
    was measured at least a day after posting)."""
    rows = []
    for variant in variants:
        ratios = [p["ratio"] for p in variant["posts"] if p["ratio"] is not None]
        rows.append(
            {
                "label": variant["label"],
                "posts": len(variant["posts"]),
                "measured": len(ratios),
                "median_ratio": round(statistics.median(ratios), 2) if ratios else None,
            }
        )
    thin = any(p.get("thin_baseline") for v in variants for p in v["posts"] if p["ratio"] is not None)
    verdict = _verdict(rows)
    return {**verdict, "thin_baseline": thin}


def _verdict(rows: list[dict[str, Any]]) -> dict[str, Any]:
    lacking = [r for r in rows if r["measured"] < MIN_MEASURED]
    if lacking:
        names = ", ".join(f"{r['label']} ({r['measured']} of {MIN_MEASURED})" for r in lacking)
        return {
            "status": "too_few_data",
            "winner": None,
            "variants": rows,
            "message": f"Too few data: every variant needs {MIN_MEASURED} posts measured 24 hours "
            f"or more after posting. Missing: {names}.",
        }
    ranked = sorted(rows, key=lambda r: -r["median_ratio"])
    best, second = ranked[0], ranked[1]
    if best["median_ratio"] > 0 and at_least(
        best["median_ratio"], WIN_MARGIN * second["median_ratio"]
    ):
        return {
            "status": "winner",
            "winner": best["label"],
            "variants": rows,
            "message": f"{best['label']} led with a median {best['median_ratio']}x your usual "
            f"views, at least {WIN_MARGIN}x the next ({second['median_ratio']}x). It is a hint "
            f"from {best['measured']} posts: repeat it before you rely on it.",
        }
    return {
        "status": "no_clear_winner",
        "winner": None,
        "variants": rows,
        "message": f"No clear winner: the best variant is not {WIN_MARGIN}x the next, so the "
        "difference may be noise. Add posts to each variant or treat them as equal.",
    }


def checkpoints(post: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """When to measure a post (24 h, 72 h, 7 d after posting) and whether it was done."""
    marks = []
    for index, (name, after) in enumerate(CHECKPOINTS):
        start = post["posted_at"] + after
        end = (
            post["posted_at"] + CHECKPOINTS[index + 1][1] if index + 1 < len(CHECKPOINTS) else None
        )
        done = any(
            start <= s["captured_at"] and (end is None or s["captured_at"] < end)
            for s in post["snapshots"]
        )
        marks.append(
            {"mark": name, "due_at": start, "done": done, "overdue": not done and now > start}
        )
    return marks


class ExperimentService:
    def __init__(
        self,
        repository: PostgresExperimentRepository,
        results: PostgresResultRepository,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._results = results
        self._now = now

    @staticmethod
    def templates() -> list[dict[str, Any]]:
        return [
            {
                "attribute": t["attribute"],
                "title": t["title"],
                "hypothesis": t["hypothesis"],
                "labels": [{"value": v, "name": t["label_names"].get(v, v)} for v in t["labels"]],
                "outputs": t["outputs"],
                "min_variants": MIN_VARIANTS,
                "max_variants": 2 if t["attribute"] == "music" else MAX_VARIANTS,
            }
            for t in TEMPLATES
        ]

    async def create(self, values: dict[str, Any]) -> dict[str, Any]:
        variants = [
            {"label": v["label"].strip(), "output": v.get("output", "").strip()}
            for v in values["variants"]
        ]
        labels = [v["label"].casefold() for v in variants]
        if not MIN_VARIANTS <= len(variants) <= MAX_VARIANTS:
            raise ValueError(f"Compare {MIN_VARIANTS} to {MAX_VARIANTS} variants")
        if "" in labels or len(set(labels)) != len(labels):
            raise ValueError("Each variant needs its own name")
        fixed = _FIXED.get(values["attribute"])
        if fixed is not None and not set(labels) <= fixed:
            raise ValueError(f"Variants of {values['attribute']} must be among {sorted(fixed)}")
        if values["attribute"] == "music" and len(variants) != 2:
            raise ValueError("Music or no music has exactly two variants")
        outputs = [v["output"] for v in variants if v["output"]]
        if len({o.casefold() for o in outputs}) != len(outputs):
            raise ValueError("Each variant needs its own output: never post the same video twice")
        experiment_id = uuid4().hex
        await self._repository.create(
            {
                "experiment_id": experiment_id,
                "product_id": values["product_id"],
                "attribute": values["attribute"],
                "hypothesis": values["hypothesis"].strip(),
                "platform": values["platform"],
                "starts_on": values.get("starts_on"),
            },
            [
                {
                    "variant_id": uuid4().hex,
                    "experiment_id": experiment_id,
                    "position": index,
                    **variant,
                }
                for index, variant in enumerate(variants)
            ],
        )
        return await self.get(experiment_id)

    async def list(self) -> list[dict[str, Any]]:
        experiments = await self._repository.list()
        return await self._described(experiments)

    async def get(self, experiment_id: str) -> dict[str, Any]:
        experiment = await self._repository.get(experiment_id)
        if experiment is None:
            raise ResultNotFound("No such experiment")
        return (await self._described([experiment]))[0]

    async def delete(self, experiment_id: str) -> None:
        if not await self._repository.delete(experiment_id):
            raise ResultNotFound("No such experiment")

    async def link_post(self, experiment_id: str, variant_id: str, post_id: str) -> dict[str, Any]:
        experiment = await self._repository.get(experiment_id)
        if experiment is None:
            raise ResultNotFound("No such experiment")
        variant = next((v for v in experiment["variants"] if v["variant_id"] == variant_id), None)
        if variant is None:
            raise ResultNotFound("No such variant in this experiment")
        post = await self._results.get_post(post_id)
        if post is None:
            raise ResultNotFound("No such post")
        if await self._repository.post_variant(post_id) is not None:
            raise ResultConflict("This post already belongs to an experiment")
        self._check_post(experiment, variant, post)
        if experiment["attribute"] != "cover":  # a cover test reposts the video by design
            for other in (pid for v in experiment["variants"] for pid in v["post_ids"]):
                known = await self._results.get_post(other)
                if known and _same_video(known, post):
                    raise ResultConflict(
                        "This video is already in the experiment: never post it twice"
                    )
        await self._repository.link(variant_id, post_id)
        return await self.get(experiment_id)

    async def unlink_post(self, experiment_id: str, post_id: str) -> dict[str, Any]:
        experiment = await self.get(experiment_id)
        linked = {p["post_id"] for v in experiment["variants"] for p in v["posts"]}
        if post_id not in linked or not await self._repository.unlink(post_id):
            raise ResultNotFound("This post is not in the experiment")
        return await self.get(experiment_id)

    @staticmethod
    def _check_post(
        experiment: dict[str, Any], variant: dict[str, Any], post: dict[str, Any]
    ) -> None:
        """A post may be linked only if it changes nothing but the tested attribute."""
        if post["platform"] != experiment["platform"]:
            raise ValueError(f"The experiment is on {experiment['platform']}; this post is not")
        if (
            post["source_kind"] == "dub"
            or product_of(post["source_id"]) != experiment["product_id"]
        ):
            raise ValueError("This post is of another product")
        known = {
            "hook_type": post["hook_type"],
            "video_format": post["video_format"],
            "music": {None: "", True: "music", False: "no_music"}[post["music"]],
            "search_keyword": post["search_keyword"],
        }.get(experiment["attribute"], "")
        if known and known.casefold() != variant["label"].casefold():
            raise ValueError(
                f"This post is recorded as {known!r}, not as the variant {variant['label']!r}"
            )

    async def _described(self, experiments: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = self._now()
        ledger = analyse(await self._results.list_posts(), await self._results.snapshots(), now)
        posts = {p["post_id"]: p for p in ledger["posts"]}
        described = []
        for experiment in experiments:
            variants = []
            for index, variant in enumerate(experiment["variants"]):
                linked = [posts[pid] for pid in variant["post_ids"] if pid in posts]
                planned = experiment["starts_on"] and experiment["starts_on"] + timedelta(
                    days=SPACING_DAYS * index
                )
                variants.append(
                    {
                        **{k: variant[k] for k in ("variant_id", "label", "output")},
                        "planned_on": planned,
                        "posts": [
                            {
                                "post_id": p["post_id"],
                                "source_label": p["source_label"],
                                "source_id": p["source_id"],
                                "variant_id": p["variant_id"],
                                "post_url": p["post_url"],
                                "posted_at": p["posted_at"],
                                "age_days": p["age_days"],
                                "ratio": p["ratio"],
                                "thin_baseline": p["thin_baseline"],
                                "checkpoints": checkpoints(p, now),
                            }
                            for p in linked
                        ],
                    }
                )
            described.append(
                {
                    **{k: v for k, v in experiment.items() if k != "variants"},
                    "variants": variants,
                    "verdict": judge(variants),
                }
            )
        return described


def _same_video(a: dict[str, Any], b: dict[str, Any]) -> bool:
    keys = ("source_kind", "source_id", "variant_id")
    return all(a[k] == b[k] for k in keys)


__all__ = ["ExperimentService", "judge"]
