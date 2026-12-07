"""Search suggestions TikTok showed for a query, kept per query, and seed queries from products.

TikTok gives no search volume. What the user can see is the suggestions in its search box and the
"related searches" under the results; the extension reads them when the user asks it to. A term
shown on several captures of the same query is shown more often, which is the only weight here.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .capture_repository import PostgresCaptureRepository
from .result_metrics import normalize

SEED_WORDS = 5
MAX_SEEDS = 30
# Marketing words that say nothing about what the product is
_NOISE = frozenset(
    {
        "chinh", "hang", "sale", "hot", "freeship", "gia", "re", "tang", "qua", "new", "authentic",
        "combo", "set", "bigsize", "ngau", "nhien",
    }
)  # fmt: skip
# A title cut after one of these would end mid-phrase
_DANGLING = frozenset({"cho", "cua", "voi", "va", "tu", "de", "co", "da", "mac", "mau", "tay"})


def seed_key(seed: str) -> str:
    """A query lowercased with its spaces collapsed, to group captures of the same query."""
    return " ".join(seed.lower().split())


def clean_terms(seed: str, suggestions: list[dict[str, str]]) -> list[dict[str, str]]:
    """The suggestions without blanks, repeats or the query itself, the first kind of a term kept."""
    seen = {seed_key(seed)}
    kept = []
    for item in suggestions:
        term = " ".join(item["term"].split())
        if term and seed_key(term) not in seen:
            seen.add(seed_key(term))
            kept.append({"term": term, "kind": item["kind"]})
    return kept


def merge(captures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per query: the terms of all its captures with how many captures showed each."""
    by_seed: dict[str, dict[str, Any]] = {}
    for capture in captures:  # newest first
        entry = by_seed.setdefault(
            capture["seed_key"],
            {"seed": capture["seed"], "captured_at": capture["captured_at"], "captures": 0},
        )
        entry["captures"] += 1
        terms = entry.setdefault("terms", {})
        for item in capture["suggestions"]:
            key = seed_key(item["term"])
            if key in terms:
                terms[key]["seen"] += 1
            else:
                terms[key] = {**item, "seen": 1}
    return [
        {**{k: v for k, v in entry.items() if k != "terms"}, "suggestions": _ranked(entry["terms"])}
        for entry in by_seed.values()
    ]


def _ranked(terms: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    # Stable: terms seen equally often stay in the order the page showed them
    return sorted(terms.values(), key=lambda item: -item["seen"])


def _title_seed(title: str) -> str:
    """The first words of a product title that name the product: no brackets, symbols or sales words."""
    plain = re.sub(r"[\(\[【].*?[\)\]】]", " ", title)
    words = re.findall(r"[^\W_]+", plain)
    named = []
    for word in words:
        if normalize(word) in _NOISE or any(char.isdigit() for char in word):
            continue  # quantities such as 50g or 85kg are not part of what people search for
        named.append(word)
        if len(named) == SEED_WORDS:
            break
    while named and normalize(named[-1]) in _DANGLING:
        named.pop()
    return " ".join(named).lower()


def seed_ideas(products: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Queries worth typing into TikTok's search box: each product's category, which names what it
    is, then the first words of its title."""
    candidates: list[tuple[str, str, str]] = []
    for product in products:
        categories = product.get("categories") or []
        if categories:
            candidates.append(("category", str(categories[-1]).strip().lower(), product))
    for product in products:
        candidates.append(("title", _title_seed(product.get("title") or ""), product))
    ideas: dict[str, dict[str, str]] = {}
    for kind, text, product in candidates:
        if len(text) >= 3 and text not in ideas:
            ideas[text] = {"seed": text, "kind": kind, "product_id": product["product_id"]}
    return list(ideas.values())[:MAX_SEEDS]


class KeywordService:
    def __init__(
        self,
        repository: PostgresCaptureRepository,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._now = now

    async def capture(
        self, seed: str, page_url: str, suggestions: list[dict[str, str]]
    ) -> dict[str, Any]:
        """Keep what the search page showed for one query."""
        seed = " ".join(seed.split())
        terms = clean_terms(seed, suggestions)
        if not terms:
            raise ValueError("No suggestions other than the query itself were read")
        await self._repository.add_suggestions(
            {
                "capture_id": uuid4().hex,
                "seed": seed,
                "seed_key": seed_key(seed),
                "suggestions": terms,
                "captured_at": self._now(),
                "page_url": page_url,
            }
        )
        return {"seed": seed, "saved": len(terms)}

    async def overview(self, seed: str | None) -> list[dict[str, Any]]:
        key = seed_key(seed) if seed else None
        return merge(await self._repository.suggestions(key))

    async def seed_ideas(self) -> list[dict[str, str]]:
        return seed_ideas(await self._repository.product_names())
