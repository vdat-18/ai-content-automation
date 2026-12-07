"""Other opening lines for an ad, to try on the same clips: only the hook changes, so the seller
can tell which one sells."""

from __future__ import annotations

import json
from typing import Any, Protocol

from baml_py.baml_py import BamlError
from loguru import logger

from ai_content.domains.marketing.products.adapters.baml_client import types as baml_types
from ai_content.domains.marketing.products.adapters.baml_client.async_client import b
from ai_content.domains.marketing.products.adapters.baml_registry import build_client_registry
from ai_content.domains.marketing.products.briefing import product_facts

from .disclosure import flagged
from .figures import numbers_in

HOOK_COUNT = 3  # hooks kept
HOOKS_ASKED = 5  # two spare ones, for hooks the checks leave out
HOOK_WORDS = 10  # Vietnamese words are syllables: 10 are read in about 3 seconds


class _BamlHookClient(Protocol):
    async def WriteHooks(
        self, product_json: str, story_json: str, rules: str, count: int
    ) -> baml_types.HookOptions: ...


def hook_fits(text: str, facts: dict[str, Any], words: tuple[str, ...]) -> bool:
    """Whether an opening line is short, says no flagged word and no number the facts do not
    give."""
    known = {value for _, _, value in numbers_in(json.dumps(facts, ensure_ascii=False))}
    return (
        bool(text)
        and len(text.split()) <= HOOK_WORDS
        and not flagged(text, words)
        and all(value in known for _, _, value in numbers_in(text))
    )


def usable_hooks(
    hooks: list[dict[str, str]], facts: dict[str, Any], words: tuple[str, ...], opening: str
) -> list[dict[str, str]]:
    """The first HOOK_COUNT hooks that fit (see hook_fits) and differ from the opening line."""
    seen = {" ".join(opening.casefold().split())}
    kept = []
    for hook in hooks:
        text = " ".join(hook["text"].split())
        key = text.casefold()
        if key in seen or not hook_fits(text, facts, words):
            logger.info("Hook left out: {}", text)
            continue
        seen.add(key)
        kept.append({"angle": hook["angle"].strip(), "text": text})
    return kept[:HOOK_COUNT]


class HookWriter:
    """Ask the BAML writer model for hooks that fit the storyboard's opening scene."""

    def __init__(self, client: _BamlHookClient, model: str = "") -> None:
        self._client = client
        self.model = model

    @classmethod
    def from_settings(cls, *, base_url: str, api_key: str, model: str) -> HookWriter:
        registry = build_client_registry(
            name="HookVariants",
            base_url=base_url,
            model=model,
            api_key=api_key,
            # a short line needs little thought: a reasoning model left alone thinks past an
            # output cap or past the provider's time limit before it answers
            reasoning_effort="low",
            temperature=0.8,
        )
        return cls(b.with_options(client_registry=registry), model)

    async def write(
        self, product: dict[str, Any], brief: dict[str, Any], opening: str, rules: str = ""
    ) -> list[dict[str, str]] | None:
        """The hooks the model wrote, or None when it did not answer."""
        first = (brief.get("shots") or [None])[0]
        story = {"title": brief.get("title"), "opening_line": opening, "opening_scene": first}
        try:
            result = await self._client.WriteHooks(
                json.dumps(product_facts(product), ensure_ascii=False),
                json.dumps(story, ensure_ascii=False),
                rules or "(none)",
                HOOKS_ASKED,
            )
        except BamlError as error:
            logger.warning("Hook writing failed: {}", str(error)[:300])
            return None
        return [{"angle": h.angle, "text": h.text} for h in result.hooks]
