from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import knowledge_repository

from ai_content.domains.marketing.creative_knowledge.models import (
    KnowledgeStatus,
    KnowledgeType,
)
from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService
from ai_content.domains.marketing.products.learning import (
    RESULTS_SOURCE,
    find_patterns,
    learn_from_results,
)
from ai_content.entrypoints.api.dependencies import (
    get_creative_knowledge_service,
    get_result_service,
)
from ai_content.entrypoints.api.results import router


def _post(n: int, product: str, ratio: float | None, **fields: object) -> dict[str, Any]:
    return {
        "post_id": f"p{n}",
        "source_kind": "video",
        "source_id": f"{product}-v{n}",
        "ratio": ratio,
        "hook_type": "",
        "video_format": "",
        "music": None,
        "duration_seconds": None,
        **fields,
    }


def _ledger(shock: list[float], question: list[float], products: int = 3) -> list[dict[str, Any]]:
    """Posts of two hook types spread over `products` products."""
    ratios = [("shock", r) for r in shock] + [("question", r) for r in question]
    return [
        _post(n, f"P{n % products}", ratio, hook_type=hook)
        for n, (hook, ratio) in enumerate(ratios)
    ]


def test_a_clear_gap_with_enough_posts_of_several_products_is_a_pattern() -> None:
    patterns = find_patterns(_ledger([2.0] * 6, [1.0] * 6))
    assert {(p.value, p.direction) for p in patterns} == {
        ("Shock", "higher"),
        ("Question", "lower"),
    }
    shock = next(p for p in patterns if p.value == "Shock")
    assert (shock.posts, shock.products, shock.median, shock.rest_posts, shock.rest_median) == (
        6,
        3,
        2.0,
        6,
        1.0,
    )


@pytest.mark.parametrize(
    ("shock", "question", "products"),
    [
        ([2.0] * 4, [1.0] * 6, 3),  # fewer than 5 posts in the group
        ([2.0] * 6, [1.0] * 4, 3),  # the others are too few to compare with
        ([2.0] * 6, [1.0] * 6, 1),  # one product drives it
        ([1.25] * 6, [1.0] * 6, 3),  # a gap inside the noise margin
    ],
)
def test_too_few_posts_one_product_or_a_small_gap_is_no_pattern(
    shock: list[float], question: list[float], products: int
) -> None:
    assert find_patterns(_ledger(shock, question, products)) == []


def test_posts_without_numbers_or_a_known_value_are_ignored() -> None:
    posts = _ledger([2.0] * 6, [1.0] * 6) + [_post(99, "P9", None, hook_type="shock")]
    posts += [_post(98, "P8", 9.0)]  # no hook type
    assert {p.posts for p in find_patterns(posts)} == {6}


def _knowledge() -> CreativeKnowledgeService:
    return CreativeKnowledgeService(knowledge_repository())


async def test_proposals_wait_for_approval_with_their_evidence_and_caveat() -> None:
    knowledge = _knowledge()
    report = await learn_from_results(_ledger([2.0] * 6, [1.0] * 6), knowledge)
    assert report == {"created": 2, "refreshed": 0, "decided": 0, "waiting": 2}
    items = await knowledge.repository.list()
    assert {i.status for i in items} == {KnowledgeStatus.PROPOSED}
    rule = next(i for i in items if "Shock" in i.title)
    assert rule.knowledge_type == KnowledgeType.HYPOTHESIS
    assert rule.source_refs[0].startswith(RESULTS_SOURCE)
    assert "6 posts of 3 products" in rule.evidence_refs[0]
    assert "median 2.0x" in rule.evidence_refs[0]
    assert "does not show" in rule.non_conclusions[0]
    assert not await knowledge.resolve(rule.scope)  # nothing is used before approval


async def test_running_again_adds_no_duplicates_and_never_reopens_a_decision() -> None:
    knowledge = _knowledge()
    posts = _ledger([2.0] * 6, [1.0] * 6)
    await learn_from_results(posts, knowledge)
    again = await learn_from_results(posts, knowledge)
    assert again == {"created": 0, "refreshed": 2, "decided": 0, "waiting": 2}
    assert len(await knowledge.repository.list()) == 2

    shock, question = sorted(await knowledge.repository.list(), key=lambda i: i.title)[::-1]
    await knowledge.decide(shock.knowledge_id, status=KnowledgeStatus.APPROVED, reviewer="user")
    await knowledge.decide(question.knowledge_id, status=KnowledgeStatus.REJECTED, reviewer="user")
    final = await learn_from_results(_ledger([3.0] * 7, [1.0] * 7), knowledge)
    assert final == {"created": 0, "refreshed": 0, "decided": 2, "waiting": 0}
    statuses = {i.status for i in await knowledge.repository.list()}
    assert statuses == {KnowledgeStatus.APPROVED, KnowledgeStatus.REJECTED}


def test_the_learn_endpoint_reports_what_it_proposed() -> None:
    knowledge = _knowledge()
    posts = _ledger([2.0] * 6, [1.0] * 6)

    class Ledger:
        async def ledger(self) -> dict[str, Any]:
            return {"posts": posts}

    app = FastAPI()
    app.include_router(router)

    async def results() -> AsyncIterator[Ledger]:
        yield Ledger()

    async def rules() -> AsyncIterator[CreativeKnowledgeService]:
        yield knowledge

    app.dependency_overrides[get_result_service] = results
    app.dependency_overrides[get_creative_knowledge_service] = rules
    client = TestClient(app)
    first = client.post("/api/v1/results/learn")
    assert first.status_code == 200, first.text
    assert first.json() == {"created": 2, "refreshed": 0, "decided": 0, "waiting": 2}
    assert client.post("/api/v1/results/learn").json()["created"] == 0
