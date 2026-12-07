import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import experiment_repository, product_repository, result_repository

from ai_content.domains.marketing.products.experiments import (
    WIN_MARGIN,
    ExperimentService,
    checkpoints,
    judge,
)
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService
from ai_content.entrypoints.api.dependencies import get_experiment_service, get_result_service
from ai_content.entrypoints.api.experiments import router as experiments_router
from ai_content.entrypoints.api.results import router as results_router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
POSTED = datetime(2026, 12, 1, 12, tzinfo=UTC)


def _variant(label: str, *ratios: float | None) -> dict[str, Any]:
    return {"label": label, "posts": [{"ratio": r} for r in ratios]}


# The verdict


def test_the_verdict_says_when_the_baseline_is_thin() -> None:
    thin = {"label": "a", "posts": [{"ratio": 1.0, "thin_baseline": True}] * 2}
    assert judge([thin, _variant("b", 1.0, 1.0)])["thin_baseline"] is True
    assert judge([_variant("a", 1.0, 1.0), _variant("b", 1.0, 1.0)])["thin_baseline"] is False


def test_a_variant_with_fewer_than_two_measured_posts_gives_too_few_data() -> None:
    verdict = judge([_variant("shock", 2.0, 2.1), _variant("story", 1.0, None)])
    assert verdict["status"] == "too_few_data"
    assert verdict["winner"] is None
    assert "story (1 of 2)" in verdict["message"]
    assert verdict["variants"][1] == {
        "label": "story",
        "posts": 2,
        "measured": 1,
        "median_ratio": 1.0,
    }
    assert judge([_variant("shock"), _variant("story")])["status"] == "too_few_data"


def test_a_winner_needs_the_margin_over_the_next_variant() -> None:
    won = judge([_variant("shock", 1.5, 1.7), _variant("story", 0.8, 1.0), _variant("q", 0.5, 0.5)])
    assert (won["status"], won["winner"]) == ("winner", "shock")
    assert "hint" in won["message"]
    # exactly at the margin still wins; just under it does not
    assert judge([_variant("a", WIN_MARGIN, WIN_MARGIN), _variant("b", 1.0, 1.0)])["winner"] == "a"
    close = judge([_variant("a", 1.29, 1.29), _variant("b", 1.0, 1.0)])
    assert (close["status"], close["winner"]) == ("no_clear_winner", None)


def test_ties_and_all_zero_variants_have_no_winner() -> None:
    assert judge([_variant("a", 1.0, 1.0), _variant("b", 1.0, 1.0)])["status"] == "no_clear_winner"
    assert judge([_variant("a", 0.0, 0.0), _variant("b", 0.0, 0.0)])["status"] == "no_clear_winner"
    # the next variant at zero views: the best one clearly leads
    assert judge([_variant("a", 0.4, 0.5), _variant("b", 0.0, 0.0)])["winner"] == "a"


def test_each_post_is_checked_again_after_24_hours_3_days_and_a_week() -> None:
    post = {
        "posted_at": POSTED,
        "snapshots": [
            {"captured_at": POSTED + timedelta(hours=30)},
            {"captured_at": POSTED + timedelta(hours=75)},
        ],
    }
    marks = checkpoints(post, NOW)
    assert [(m["mark"], m["done"], m["overdue"]) for m in marks] == [
        ("24 h", True, False),
        ("72 h", True, False),
        ("7 d", False, False),  # due on 8 December, not yet
    ]
    assert checkpoints({**post, "snapshots": []}, NOW)[0]["overdue"]


# API


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    brief = {"selling_angle": "Mát", "format": "hands_on", "hook_type": "question"}
    for project in ("111-vabc", "111-vdef", "222-vabc"):
        asyncio.run(product_repository().save_brief(project, "", brief, "draft"))
    results = ResultService(result_repository(), MediaStore(tmp_path), now=lambda: NOW)
    experiments = ExperimentService(experiment_repository(), result_repository(), now=lambda: NOW)
    app = FastAPI()
    app.include_router(results_router)
    app.include_router(experiments_router)

    async def results_service() -> AsyncIterator[ResultService]:
        yield results

    async def experiment_service() -> AsyncIterator[ExperimentService]:
        yield experiments

    app.dependency_overrides[get_result_service] = results_service
    app.dependency_overrides[get_experiment_service] = experiment_service
    return TestClient(app)


API = "/api/v1/experiments"


def _plan(**fields: Any) -> dict[str, Any]:
    return {
        "product_id": "111",
        "attribute": "hook_type",
        "hypothesis": "Shock beats question",
        "platform": "tiktok",
        "starts_on": "2026-12-08",
        "variants": [
            {"label": "shock", "output": "hook_1"},
            {"label": "question", "output": "hook_2"},
        ],
        **fields,
    }


_count = iter(range(1000))


def _post(client: TestClient, views: int | None, **fields: Any) -> str:
    n = next(_count)
    body = {
        "source_kind": "hook",
        "source_id": "111-vabc",
        "variant_id": f"hook_{n}",
        "platform": "tiktok",
        "post_url": f"https://www.tiktok.com/@me/video/70000000000000{n:04d}",
        "posted_at": POSTED.isoformat(),
        **fields,
    }
    created = client.post("/api/v1/results/posts", json=body)
    assert created.status_code == 201, created.text
    post_id = created.json()["post_id"]
    if views is not None:
        measured = {"views": views, "captured_at": (POSTED + timedelta(hours=26)).isoformat()}
        assert (
            client.post(f"/api/v1/results/posts/{post_id}/metrics", json=measured).status_code
            == 201
        )
    return post_id


def _link(client: TestClient, experiment: dict[str, Any], label: str, post_id: str):
    variant = next(v for v in experiment["variants"] if v["label"] == label)
    return client.post(
        f"{API}/{experiment['experiment_id']}/posts",
        json={"variant_id": variant["variant_id"], "post_id": post_id},
    )


def test_templates_list_the_attributes_and_a_plan_is_created_from_one(client: TestClient) -> None:
    listing = client.get(API).json()
    assert {t["attribute"] for t in listing["templates"]} == {
        "hook_type",
        "video_format",
        "cover",
        "music",
        "search_keyword",
    }
    assert listing["rules"]["min_measured"] == 2
    created = client.post(API, json=_plan())
    assert created.status_code == 201, created.text
    plan = created.json()
    assert [(v["label"], v["output"], v["planned_on"]) for v in plan["variants"]] == [
        ("shock", "hook_1", "2026-12-08"),
        ("question", "hook_2", "2026-12-10"),  # a different day each, two days apart
    ]
    assert plan["verdict"]["status"] == "too_few_data"
    assert (
        client.get(f"{API}/{plan['experiment_id']}").json()["hypothesis"] == "Shock beats question"
    )
    assert len(client.get(API).json()["experiments"]) == 1


@pytest.mark.parametrize(
    "plan",
    [
        {"variants": [{"label": "shock"}]},
        {"variants": [{"label": f"cover {n}"} for n in range(5)]},
        {"variants": [{"label": "shock"}, {"label": "Shock"}]},
        {"variants": [{"label": "shock"}, {"label": "funny"}]},
        {"attribute": "music", "variants": [{"label": "music"}, {"label": "loud"}]},
        {
            "variants": [
                {"label": "shock", "output": "hook_1"},
                {"label": "story", "output": "hook_1"},
            ]
        },
        {"platform": "myspace"},
    ],
)
def test_a_plan_needs_two_to_four_distinct_known_variants(client: TestClient, plan: dict) -> None:
    assert client.post(API, json=_plan(**plan)).status_code == 422


def test_only_posts_that_change_nothing_but_the_tested_attribute_are_linked(
    client: TestClient,
) -> None:
    plan = client.post(API, json=_plan()).json()
    shock = _post(client, 100, hook_type="shock")
    assert _link(client, plan, "shock", shock).status_code == 201
    assert _link(client, plan, "question", shock).status_code == 409  # one variant per post
    wrong_hook = _post(client, 100, hook_type="story")
    assert _link(client, plan, "shock", wrong_hook).status_code == 422
    other_platform = _post(client, 100, platform="youtube", post_url="https://youtu.be/a")
    assert _link(client, plan, "shock", other_platform).status_code == 422
    other_product = _post(client, 100, source_id="222-vabc", hook_type="shock")
    assert _link(client, plan, "shock", other_product).status_code == 422
    assert _link(client, plan, "question", "missing").status_code == 404

    detail = client.get(f"{API}/{plan['experiment_id']}").json()
    assert [len(v["posts"]) for v in detail["variants"]] == [1, 0]
    unlinked = client.delete(f"{API}/{plan['experiment_id']}/posts/{shock}")
    assert [len(v["posts"]) for v in unlinked.json()["variants"]] == [0, 0]
    assert client.delete(f"{API}/{plan['experiment_id']}/posts/{shock}").status_code == 404


def test_the_same_video_is_never_posted_twice_in_an_experiment(client: TestClient) -> None:
    plan = client.post(API, json=_plan()).json()
    first = _post(client, 100, variant_id="hook_7", hook_type="shock")
    again = _post(client, 100, variant_id="hook_7", hook_type="question")
    assert _link(client, plan, "shock", first).status_code == 201
    repeat = _link(client, plan, "question", again)
    assert repeat.status_code == 409
    assert "never post it twice" in repeat.json()["detail"]


def test_the_verdict_follows_the_measured_posts(client: TestClient) -> None:
    plan = client.post(API, json=_plan()).json()
    views = {"shock": (1000, 900), "question": (400, 300)}
    for label, pair in views.items():
        for count in pair:
            assert (
                _link(client, plan, label, _post(client, count, hook_type=label)).status_code == 201
            )
    verdict = client.get(f"{API}/{plan['experiment_id']}").json()["verdict"]
    assert (verdict["status"], verdict["winner"]) == ("winner", "shock")
    assert [v["measured"] for v in verdict["variants"]] == [2, 2]

    # one more post that was never measured does not change the numbers
    unmeasured = _post(client, None, hook_type="question")
    detail = _link(client, plan, "question", unmeasured).json()
    assert detail["verdict"]["variants"][1]["posts"] == 3
    assert detail["verdict"]["variants"][1]["measured"] == 2
    shown = {p["post_id"]: p["ratio"] for p in detail["variants"][1]["posts"]}
    assert shown[unmeasured] is None

    assert client.delete(f"{API}/{plan['experiment_id']}").json() == {"deleted": True}
    assert client.get(f"{API}/{plan['experiment_id']}").status_code == 404
    # the posts stay in the ledger
    assert len(client.get("/api/v1/results").json()["posts"]) == 5
