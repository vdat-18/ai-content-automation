"""Turn the results ledger into proposed creative rules, which a person approves or rejects.

Plain code, no AI. An attribute value is a pattern only when its posts are enough (MIN_POSTS), come
from more than one product (MIN_PRODUCTS, so one product does not drive it) and their median ratio
to the baseline is clearly above or below the median of the other posts (CLEAR_MARGIN). A pattern
is a hypothesis to test, never a proof: the posts were not made as a controlled comparison.
"""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any

from ai_content.domains.marketing.creative_knowledge.models import (
    KnowledgeAuthority,
    KnowledgeStage,
    KnowledgeStatus,
    KnowledgeType,
)
from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService

from .knowledge import PRODUCT_AD_SCOPE
from .projects import product_of
from .results import _ATTRIBUTES, at_least

MIN_POSTS = 5
MIN_PRODUCTS = 2
# The group's median must be at least this many times the others' (or at most 1/this)
CLEAR_MARGIN = 1.3
LEARNABLE = ("video_format", "hook_type", "music", "length")
RESULTS_SOURCE = "results:"  # source_refs prefix of rules proposed from the ledger
_STAGES = (KnowledgeStage.PREPARATION, KnowledgeStage.REVIEW)


@dataclass(frozen=True)
class Pattern:
    attribute: str
    label: str
    value: str
    direction: str  # "higher" or "lower"
    posts: int
    products: int
    median: float
    rest_posts: int
    rest_median: float

    @property
    def knowledge_id(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.value.casefold()).strip("-")
        return f"results-{self.attribute}-{slug}-{self.direction}"


def _owner(post: dict[str, Any]) -> str:
    return post["source_id"] if post["source_kind"] == "dub" else product_of(post["source_id"])


def find_patterns(posts: list[dict[str, Any]]) -> list[Pattern]:
    """The attribute values whose posts clearly beat, or fall behind, the other posts."""
    found = []
    for key, label, value_of in _ATTRIBUTES:
        if key not in LEARNABLE:
            continue
        groups: dict[str, list[tuple[float, str]]] = defaultdict(list)
        for post in posts:
            value = value_of(post)
            if post["ratio"] is not None and value is not None:
                groups[value].append((post["ratio"], _owner(post)))
        for value, members in groups.items():
            rest = [r for other, group in groups.items() if other != value for r, _ in group]
            products = len({owner for _, owner in members})
            if len(members) < MIN_POSTS or products < MIN_PRODUCTS or len(rest) < MIN_POSTS:
                continue
            median = statistics.median(r for r, _ in members)
            rest_median = statistics.median(rest)
            if rest_median <= 0:
                continue
            if at_least(median, CLEAR_MARGIN * rest_median):
                direction = "higher"
            elif at_least(rest_median, median * CLEAR_MARGIN):
                direction = "lower"
            else:
                continue
            found.append(
                Pattern(
                    key,
                    label,
                    value,
                    direction,
                    len(members),
                    products,
                    round(median, 2),
                    len(rest),
                    round(rest_median, 2),
                )
            )
    return found


def _rule(pattern: Pattern) -> dict[str, str]:
    evidence = (
        f"{pattern.posts} posts of {pattern.products} products with {pattern.value!r}: median "
        f"{pattern.median}x your usual views; the other {pattern.rest_posts} posts: median "
        f"{pattern.rest_median}x."
    )
    if pattern.direction == "higher":
        title = f"{pattern.label}: {pattern.value} did better on our posts"
        do = f"try {pattern.value!r} first"
    else:
        title = f"{pattern.label}: {pattern.value} did worse on our posts"
        do = f"try other options before {pattern.value!r}"
    return {
        "title": title,
        "content": (
            f"WHEN: choosing the {pattern.label.lower()} of a product video. DO: {do}. "
            "DO NOT: treat this as proven or drop the other options; it is a pattern in past "
            "posts, not a test."
        ),
        "evidence": evidence,
        "caveat": (
            f"A pattern in {pattern.posts} posts without a controlled comparison: it does not show "
            f"that {pattern.value!r} caused the difference (the products, days and clips differ). "
            "Confirm it with an experiment that changes only this one thing."
        ),
    }


async def learn_from_results(
    posts: list[dict[str, Any]], knowledge: CreativeKnowledgeService
) -> dict[str, int]:
    """Propose a rule for every pattern in the ledger, once.

    A rule that is still waiting gets fresh evidence; one that was approved, rejected or turned off
    is left alone, so running this again never duplicates a rule or reopens a decision.
    """
    created = refreshed = decided = 0
    for pattern in find_patterns(posts):
        existing = await knowledge.repository.get(pattern.knowledge_id)
        if existing is not None and existing.status != KnowledgeStatus.PROPOSED:
            decided += 1
            continue
        rule = _rule(pattern)
        await knowledge.propose(
            knowledge_id=pattern.knowledge_id,
            knowledge_type=KnowledgeType.HYPOTHESIS,
            title=rule["title"],
            content=rule["content"],
            scope=replace(PRODUCT_AD_SCOPE, asset_type="brief"),
            authority=KnowledgeAuthority.EXTERNAL,
            source_refs=(f"{RESULTS_SOURCE}{pattern.attribute}={pattern.value}",),
            evidence_refs=(rule["evidence"],),
            applies_to=_STAGES,
            contributor="results-ledger",
            non_conclusions=(rule["caveat"],),
        )
        if existing is None:
            created += 1
        else:
            refreshed += 1
    waiting = sum(
        item.status == KnowledgeStatus.PROPOSED
        and any(ref.startswith(RESULTS_SOURCE) for ref in item.source_refs)
        for item in await knowledge.repository.list()
    )
    return {"created": created, "refreshed": refreshed, "decided": decided, "waiting": waiting}
