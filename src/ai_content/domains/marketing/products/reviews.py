"""What shoppers repeat in reviews and comments, as selling angles in their own words.

The pasted text is never stored (the reviews a product page shows are kept with the product,
without the reviewer's name) and the @names in it never reach the model. A quote is kept only
when it appears word for word in the text, and the proof of a theme is counted here, from the
reviews that contain one of its quotes, not taken from the model.
"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from baml_py.baml_py import BamlError
from loguru import logger

from ai_content.domains.marketing.products.adapters.baml_client import types as baml_types
from ai_content.domains.marketing.products.adapters.baml_client.async_client import b
from ai_content.domains.marketing.products.adapters.baml_registry import build_client_registry
from ai_content.domains.marketing.products.briefing import product_facts

from .disclosure import flagged
from .hooks import hook_fits
from .parsing import without_contacts

MAX_REVIEW_CHARS = 40_000
KINDS = ("want", "fear", "complaint", "praise")
_QUOTE_WORDS = 12


class _BamlReviewClient(Protocol):
    async def MineReviews(self, product_json: str, reviews: str) -> baml_types.ReviewInsights: ...


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


def split_reviews(text: str) -> list[str]:
    """One entry per review or comment: blocks split by blank lines, or lines when there are no
    blank lines; @names and phone numbers are taken out."""
    text = without_contacts(text.replace("\r\n", "\n"))
    blocks = re.split(r"\n\s*\n", text) if re.search(r"\n\s*\n", text) else text.split("\n")
    return [" ".join(block.split()) for block in blocks if block.strip()]


def checked_themes(
    themes: list[dict[str, Any]],
    reviews: list[str],
    facts: dict[str, Any],
    words: tuple[str, ...],
) -> list[dict[str, Any]]:
    """The themes with at least one quote found in the reviews, with their proof counted.

    A quote that is not in the reviews, too long or names someone is dropped; a hook that does
    not fit (see hook_fits) is dropped too; flagged words in the angle or hook are named.
    """
    plain = [_plain(review) for review in reviews]
    kept = []
    for theme in themes:
        quotes = []
        for quote in theme["quotes"]:
            text = " ".join(quote.split()).strip(" \"'“”")
            if (
                text
                and len(text.split()) <= _QUOTE_WORDS
                and "@" not in text
                and _plain(text) in "\n".join(plain)
                and text not in quotes
            ):
                quotes.append(text)
        if not quotes or theme["kind"] not in KINDS:
            logger.info("Review theme left out: {}", theme["label"])
            continue
        proof = sum(1 for review in plain if any(_plain(q) in review for q in quotes))
        hook = " ".join(theme["hook"].split())
        angle = " ".join(theme["angle"].split())
        kept.append(
            {
                "kind": theme["kind"],
                "label": " ".join(theme["label"].split()),
                "quotes": quotes,
                "mentions": proof,
                "angle": angle,
                "hook": hook if hook_fits(hook, facts, words) else "",
                "flags": flagged(f"{angle} {hook}", words),
            }
        )
    return sorted(kept, key=lambda theme: -theme["mentions"])


class ReviewMiner:
    """Ask the BAML writer model which themes the shoppers repeat."""

    def __init__(self, client: _BamlReviewClient, model: str = "") -> None:
        self._client = client
        self.model = model

    @classmethod
    def from_settings(cls, *, base_url: str, api_key: str, model: str) -> ReviewMiner:
        registry = build_client_registry(
            name="ReviewMining",
            base_url=base_url,
            model=model,
            api_key=api_key,
            # GLM on "low" still thought for 17k tokens over 15 reviews and the answer came back
            # unparsable; "minimal" answers in seconds with the same themes
            reasoning_effort="minimal",
            temperature=0.3,
        )
        return cls(b.with_options(client_registry=registry), model)

    async def mine(
        self, product: dict[str, Any], reviews: list[str]
    ) -> list[dict[str, Any]] | None:
        """The themes the model found, or None when it did not answer."""
        try:
            result = await self._client.MineReviews(
                json.dumps(product_facts(product), ensure_ascii=False), "\n\n".join(reviews)
            )
        except BamlError as error:
            logger.warning("Review mining failed: {}", str(error)[:300])
            return None
        return [
            {"kind": t.kind.strip().lower(), "label": t.label, "quotes": list(t.quotes),
             "angle": t.angle, "hook": t.hook}
            for t in result.themes
        ]  # fmt: skip
