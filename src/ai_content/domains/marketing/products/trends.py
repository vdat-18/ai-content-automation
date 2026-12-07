"""Trend signals and the opportunity score of a product, worked out in plain code.

The rows come from pages the user had open (FastMoss, Kalodata, TikTok Creative Center, Creator
Search Insights). The tools' sales and creator numbers are estimates, so the score only ranks
products to look at first; every part of it is shown with the points it gave.

score = 100 x (sum of weight x part) / (sum of weights), each part between 0 and 1:

- room: weekly sales per creator selling it, sales_7d / (creators + 1) (videos when the creator
  count is missing; sales_30d x 7 / 30 when the 7-day number is missing), on a log scale where
  ROOM_FULL sales a week per creator or more is 1. Growing demand that few creators share.
- growth: the growth rate the tool shows, or the 7-day pace against the 30-day pace, from
  GROWTH_LOW % (0) to GROWTH_HIGH % (1).
- commission: the commission rate, COMMISSION_FULL % or more is 1.
- price: 1 when the price is inside the user's price band, else 0.
- sample: 1 when the sample ledger has a sample of it (asked for, in hand or posted) or the tool
  says a free sample is offered, else 0.

A part whose number is missing counts 0 and is shown as unknown.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .parsing import product_id_from_url
from .result_metrics import normalize, parse_value
from .trend_repository import PostgresTrendRepository

ROOM_FULL = 500
GROWTH_LOW, GROWTH_HIGH = -50.0, 100.0
COMMISSION_FULL = 20.0
FACTORS = ("room", "growth", "commission", "price", "sample")
DEFAULT_SETTINGS: dict[str, Any] = {
    "weights": {"room": 40, "growth": 20, "commission": 20, "price": 10, "sample": 10},
    "price_min": 100_000,
    "price_max": 500_000,
}
_PRODUCT_FIELDS = (
    "price",
    "commission_rate",
    "sales_7d",
    "sales_30d",
    "growth_rate",
    "videos",
    "creators",
    "livestreams",
    "free_sample",
)
_YES = frozenset({"yes", "y", "co", "true", "available", "free sample", "mien phi", "ho tro"})
_NO = frozenset({"no", "n", "khong", "false", "none", "unavailable"})
_PRODUCT_ID = re.compile(r"^\d{8,25}$")


def _amount(text: str | None, name: str) -> tuple[float | None, float]:
    """The first number of a value as shown ("₫89.000 - ₫129.000" gives 89000) and its sign."""
    if not text:
        return None, 1.0
    text = text.strip()
    sign = -1.0 if text[:1] in {"-", "−"} else 1.0
    first = re.split(r"\s+[-~]\s+|~", text.lstrip("+-−").strip())[0]
    return parse_value(name, re.sub(r"[₫$]|^đ", "", first).strip()), sign


# The columns' room: a number beyond it is read as missing instead of failing the whole capture
_MAX_COUNT = 10**15
_MAX_PERCENT = 9999.0
_MAX_PRICE = 10**13


def count(text: str | None) -> int | None:
    value, _ = _amount(text, "views")
    return None if value is None or value > _MAX_COUNT else int(value)


def percent(text: str | None) -> float | None:
    value, sign = _amount(text, "completion_rate")
    return None if value is None or value > _MAX_PERCENT else round(sign * value, 2)


def price(text: str | None) -> float | None:
    value, _ = _amount(text, "gmv")
    return None if value is None or value > _MAX_PRICE else round(value, 2)


def flag(text: str | bool | None) -> bool | None:
    if isinstance(text, bool) or text is None:
        return text
    word = normalize(text)
    return True if word in _YES else False if word in _NO else None


def product_signal(row: dict[str, Any]) -> dict[str, Any]:
    """The numbers of one product row read from a page; what cannot be read is left empty."""
    ref = row.get("product_ref") or product_id_from_url(row.get("url") or "")
    return {
        "name": (row.get("name") or "").strip(),
        "url": row.get("url"),
        "product_ref": ref if ref and _PRODUCT_ID.match(ref) else None,
        "price": price(row.get("price")),
        "commission_rate": percent(row.get("commission")),
        "sales_7d": count(row.get("sales_7d")),
        "sales_30d": count(row.get("sales_30d")),
        "growth_rate": percent(row.get("growth")),
        "videos": count(row.get("videos")),
        "creators": count(row.get("creators")),
        "livestreams": count(row.get("livestreams")),
        "free_sample": flag(row.get("free_sample")),
    }


def keyword_signal(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": (row.get("name") or "").strip(),
        "keyword_kind": row.get("kind"),
        "popularity": (row.get("popularity") or "").strip() or None,
        "popularity_change": percent(row.get("popularity_change")),
        "posts": count(row.get("posts")),
        "content_gap": row.get("content_gap"),
    }


def _key(signal: dict[str, Any]) -> str:
    return signal["product_ref"] or f"name:{normalize(signal['name'])}"


def merge(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One product per TikTok product id (or name): each number from its newest capture that has
    it, newest first; only the newest row of each source counts. Signals come newest first."""
    products: dict[str, dict[str, Any]] = {}
    seen: set[tuple[str, str]] = set()
    for signal in signals:
        key = _key(signal)
        if (key, signal["source"]) in seen:
            continue
        seen.add((key, signal["source"]))
        product = products.setdefault(
            key,
            {
                "key": key,
                "name": signal["name"],
                "url": signal["url"],
                "product_ref": signal["product_ref"],
                "captured_at": signal["captured_at"],
                "sources": [],
                **dict.fromkeys(_PRODUCT_FIELDS),
            },
        )
        product["sources"].append(signal["source"])
        for field in _PRODUCT_FIELDS:
            if product[field] is None:
                product[field] = signal[field]
    return list(products.values())


def _part(key: str, value: float | None, detail: str) -> dict[str, Any]:
    return {"factor": key, "value": value, "detail": detail}


def parts(product: dict[str, Any], settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Each part of the score between 0 and 1 (None when its numbers are missing) and why."""
    weekly = product["sales_7d"]
    if weekly is None and product["sales_30d"] is not None:
        weekly = product["sales_30d"] * 7 / 30
    sellers, seller_word = (
        (product["creators"], "creators")
        if product["creators"] is not None
        else (product["videos"], "videos")
    )
    if weekly is None or sellers is None:
        room = _part("room", None, "unknown: needs sales and a creator or video count")
    else:
        per = weekly / (sellers + 1)
        value = min(1.0, math.log10(1 + per) / math.log10(1 + ROOM_FULL))
        room = _part("room", value, f"{per:,.0f} sales a week per {seller_word[:-1]}")

    growth = product["growth_rate"]
    if growth is None and product["sales_7d"] is not None and product["sales_30d"]:
        growth = ((product["sales_7d"] / 7) / (product["sales_30d"] / 30) - 1) * 100
    growth_part = (
        _part("growth", None, "unknown")
        if growth is None
        else _part(
            "growth",
            min(1.0, max(0.0, (growth - GROWTH_LOW) / (GROWTH_HIGH - GROWTH_LOW))),
            f"{growth:+.0f}%",
        )
    )

    rate = product["commission_rate"]
    commission = (
        _part("commission", None, "unknown")
        if rate is None
        else _part("commission", min(1.0, max(0.0, rate / COMMISSION_FULL)), f"{rate:g}%")
    )

    amount, low, high = product["price"], settings["price_min"], settings["price_max"]
    price_part = (
        _part("price", None, "unknown")
        if amount is None
        else _part(
            "price",
            1.0 if low <= amount <= high else 0.0,
            f"{amount:,.0f} {'inside' if low <= amount <= high else 'outside'} "
            f"{low:,.0f}-{high:,.0f}",
        )
    )

    if product.get("in_sample_ledger"):
        sample = _part("sample", 1.0, "in the sample ledger")
    elif product["free_sample"]:
        sample = _part("sample", 1.0, "the tool says a free sample is offered")
    else:
        sample = _part("sample", 0.0, "no sample yet")
    return [room, growth_part, commission, price_part, sample]


def score(product: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    weights = settings["weights"]
    total = sum(weights[f] for f in FACTORS) or 1
    scored = parts(product, settings)
    why = [
        {
            **part,
            "points": round(100 * weights[part["factor"]] * (part["value"] or 0) / total, 1),
            "max_points": round(100 * weights[part["factor"]] / total, 1),
        }
        for part in scored
    ]
    # from the unrounded parts: five points rounded up one by one could add 0.2 to the score
    exact = sum(100 * weights[p["factor"]] * (p["value"] or 0) / total for p in scored)
    return {**product, "score": round(exact, 1), "why": why}


def rank(products: list[dict[str, Any]], settings: dict[str, Any]) -> list[dict[str, Any]]:
    scored = [score(product, settings) for product in products]
    scored.sort(key=lambda p: (-p["score"], p["name"]))
    return scored


def latest_keywords(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The newest row of each keyword, hashtag or topic per source, newest first."""
    seen: set[tuple[str, str]] = set()
    keywords = []
    for signal in signals:
        key = (signal["source"], normalize(signal["name"]))
        if key not in seen:
            seen.add(key)
            keywords.append(signal)
    return keywords


class TrendService:
    def __init__(
        self,
        repository: PostgresTrendRepository,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._now = now

    async def capture(
        self,
        source: str,
        page_url: str,
        products: list[dict[str, Any]],
        keywords: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Keep the rows read from one page; products are matched to collected ones by id."""
        captured_at = self._now()
        base = {"source": source, "page_url": page_url, "captured_at": captured_at}
        empty = dict.fromkeys(
            ("url", "product_ref", *_PRODUCT_FIELDS, "keyword_kind", "popularity")
            + ("popularity_change", "posts", "content_gap")
        )
        rows = [
            {**empty, **base, **product_signal(row), "kind": "product", "raw": row.get("raw") or {}}
            for row in products
        ]
        rows += [
            {**empty, **base, **keyword_signal(row), "kind": "keyword", "raw": row.get("raw") or {}}
            for row in keywords
        ]
        rows = [{**row, "signal_id": uuid4().hex} for row in rows if row["name"] or row["url"]]
        await self._repository.add_signals(rows)
        collected = await self._repository.collected_products()
        saved = [row for row in rows if row["kind"] == "product"]
        return {
            "products": len(saved),
            "matched": sum(row["product_ref"] in collected for row in saved),
            "keywords": len(rows) - len(saved),
        }

    async def settings(self) -> dict[str, Any]:
        saved = await self._repository.settings() or {}
        return {
            **DEFAULT_SETTINGS,
            **saved,
            "weights": {**DEFAULT_SETTINGS["weights"], **saved.get("weights", {})},
        }

    async def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        if settings["price_min"] > settings["price_max"]:
            raise ValueError("The lowest price must not be above the highest")
        if not any(settings["weights"].values()):
            raise ValueError("Give at least one part a weight")
        await self._repository.save_settings(settings)
        return await self.settings()

    async def overview(self) -> dict[str, Any]:
        settings = await self.settings()
        collected = await self._repository.collected_products()
        sampled = await self._repository.products_with_samples()
        products = merge(await self._repository.signals("product"))
        for product in products:
            ref = product["product_ref"]
            product["product_id"] = ref if ref in collected else None
            product["product_title"] = collected.get(ref) if ref else None
            product["in_sample_ledger"] = ref in sampled
        return {
            "products": rank(products, settings),
            "keywords": latest_keywords(await self._repository.signals("keyword")),
            "settings": settings,
            "formula": {
                "room_full": ROOM_FULL,
                "growth_low": GROWTH_LOW,
                "growth_high": GROWTH_HIGH,
                "commission_full": COMMISSION_FULL,
            },
        }
