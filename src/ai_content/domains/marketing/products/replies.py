"""A video that answers a viewer's comment, read over clips the product already has.

The answer comes only from the product data and the approved script; when they do not answer the
question, the writer says what is missing so the seller answers it in their own video. The
commenter's @name and phone number are taken out of the pasted comment, and their name is never
asked for or stored: TikTok shows the comment as a sticker on a "reply with video".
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
from .figures import numbers_in
from .parsing import without_contacts

MAX_COMMENT_CHARS = 300
ANSWER_WORDS = 45  # Vietnamese words are syllables: 45 are read in about 13 seconds, one clip
REPLY_SHOTS = 3  # clips a reply shows, one sentence of the answer each


class _BamlReplyClient(Protocol):
    async def AnswerComment(
        self, product_json: str, script_json: str, question: str, rules: str
    ) -> baml_types.CommentAnswer: ...


def clean_question(comment: str) -> str:
    """The pasted comment without @names, phone numbers and extra spaces."""
    return " ".join(without_contacts(comment).split())[:MAX_COMMENT_CHARS]


def script_of(brief: dict[str, Any]) -> dict[str, Any]:
    """What the approved script says: its title and the lines of each shot."""
    return {
        "title": brief.get("title"),
        "shots": [
            {"voiceover": s.get("voiceover") or "", "on_screen_text": s.get("on_screen_text") or ""}
            for s in brief.get("shots") or []
        ],
    }


def answer_problems(
    text: str, facts: dict[str, Any], script: dict[str, Any], words: tuple[str, ...]
) -> list[str]:
    """Why an answer cannot be read: too long, a flagged word, a number neither the product data
    nor the script gives, or an @name. Empty when it can."""
    known_text = json.dumps([facts, script], ensure_ascii=False)
    known = {value for _, _, value in numbers_in(known_text)}
    problems = []
    if len(text.split()) > ANSWER_WORDS:
        problems.append(f"longer than {ANSWER_WORDS} words")
    if said := flagged(text, words):
        problems.append(f"flagged words: {', '.join(said)}")
    if invented := [w for w, _, value in numbers_in(text) if value not in known]:
        problems.append(f"numbers the product data does not give: {', '.join(invented)}")
    if "@" in text:
        problems.append("an @name")
    return problems


def answer_lines(text: str, shots: int) -> list[str]:
    """The answer split by sentence over at most `shots` clips; the rest goes on the last one."""
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", " ".join(text.split())) if s]
    if len(sentences) <= shots:
        return sentences
    return [*sentences[: shots - 1], " ".join(sentences[shots - 1 :])]


class ReplyWriter:
    """Ask the BAML writer model to answer a comment from the product facts and the script."""

    def __init__(self, client: _BamlReplyClient, model: str = "") -> None:
        self._client = client
        self.model = model

    @classmethod
    def from_settings(cls, *, base_url: str, api_key: str, model: str) -> ReplyWriter:
        registry = build_client_registry(
            name="CommentReply",
            base_url=base_url,
            model=model,
            api_key=api_key,
            # GLM on "low" thinks for a long time over a short answer; "minimal" answers in seconds
            reasoning_effort="minimal",
            temperature=0.3,
        )
        return cls(b.with_options(client_registry=registry), model)

    async def write(
        self, product: dict[str, Any], brief: dict[str, Any], question: str, rules: str = ""
    ) -> dict[str, Any] | None:
        """{"answerable", "answer", "missing"} from the model, or None when it did not answer."""
        try:
            result = await self._client.AnswerComment(
                json.dumps(product_facts(product), ensure_ascii=False),
                json.dumps(script_of(brief), ensure_ascii=False),
                question,
                rules or "(none)",
            )
        except BamlError as error:
            logger.warning("Comment answer failed: {}", str(error)[:300])
            return None
        return {
            "answerable": result.answerable,
            "answer": " ".join(result.answer.split()),
            "missing": " ".join(result.missing.split()),
        }
