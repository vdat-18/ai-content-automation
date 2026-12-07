import asyncio
import csv
import io
from collections import Counter
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import (
    dub_repository,
    originality_repository,
    product_repository,
    result_repository,
    sample_repository,
    today_repository,
    trend_repository,
    usage_repository,
)

from ai_content.domains.marketing.products.cost_return_service import CostReturnService
from ai_content.domains.marketing.products.costs import load_prices
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.post_costs import (
    cost_status,
    cost_summary,
    measured_snapshot,
    post_cost,
    source_costs,
)
from ai_content.domains.marketing.products.result_export import posts_csv, safe
from ai_content.domains.marketing.products.results import ResultService, analyse
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.entrypoints.api.dependencies import get_cost_return_service, get_result_service
from ai_content.entrypoints.api.results import router
from ai_content.platform.ai_usage import AIUsageCompletion, AIUsageStart, AIUsageTracker

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
PRICES = load_prices(Path(__file__).resolve().parents[1] / "config" / "model_prices.json")
API = "/api/v1/results"


def _row(run_id: str, operation: str, backend: str, requests: int, status: str = "succeeded"):
    return {
        "run_id": run_id,
        "operation": operation,
        "backend": backend,
        "status": status,
        "requests": requests,
    }


def _post(post_id: str, source_id: str, days_ago: float = 5, **fields: object) -> dict:
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": source_id,
        "variant_id": None,
        "platform": "tiktok",
        "post_url": f"https://www.tiktok.com/@me/video/{post_id}",
        "platform_post_id": post_id,
        "posted_at": NOW - timedelta(days=days_ago),
        "hook_text": "",
        "selling_angle": "",
        "music": None,
        "search_keyword": "",
        "duration_seconds": None,
        "video_format": "",
        "hook_type": "",
        **fields,
    }


def _shot(post: dict, hours: float, views: int, **metrics: object) -> dict:
    return {
        "snapshot_id": f"{post['post_id']}-{hours}",
        "post_id": post["post_id"],
        "captured_at": post["posted_at"] + timedelta(hours=hours),
        "views": views,
        "orders": None,
        "gmv": None,
        **metrics,
    }


# Pure rules

ROWS = [
    _row("a", "clip", "video", 2),
    _row("a", "clip", "video", 1, "failed"),
    _row("a", "voiceover", "tts", 1),
    _row("a", "keyframe", "image", 3),
    _row("b", "keyframe", "image", 2),
    _row("c", "clip", "video", 1),
]


def test_a_project_cost_counts_priced_requests_that_succeeded_and_says_what_is_unpriced() -> None:
    costs = source_costs(ROWS, PRICES)
    assert costs["a"] == {"vnd": 2 * 999 + 20, "unpriced_requests": 3}
    assert cost_status(costs["a"]) == "partial"
    assert cost_status(costs["c"]) == "known"
    # nothing priced yet, or no row at all: unknown, never zero
    assert cost_status(costs["b"]) == "unknown"
    assert cost_status(costs.get("never")) == "unknown"


def test_the_measure_is_the_latest_snapshot_from_a_day_on_else_the_latest_marked_early() -> None:
    post = _post("p", "c")
    early, day, week = _shot(post, 3, 100), _shot(post, 30, 900), _shot(post, 160, 2000)
    assert measured_snapshot(post, [early, day, week]) == (week, False)
    assert measured_snapshot(post, [early]) == (early, True)
    assert measured_snapshot(post, []) == (None, False)


def test_an_orders_only_snapshot_does_not_hide_the_views_before_it() -> None:
    post = _post("p", "c")
    viewed, orders_only = _shot(post, 30, 900), _shot(post, 60, None, orders=2)
    assert measured_snapshot(post, [viewed, orders_only]) == (viewed, False)
    early_view, early_orders = _shot(post, 3, 100), _shot(post, 5, None, orders=1)
    assert measured_snapshot(post, [early_view, early_orders]) == (early_view, True)
    assert measured_snapshot(post, [orders_only]) == (None, False)


def test_a_project_with_only_failed_requests_is_unknown_not_free() -> None:
    costs = source_costs([_row("f", "clip", "video", 2, "failed")], PRICES)
    assert cost_status(costs.get("f")) == "unknown"


def test_cost_per_thousand_views_per_order_and_revenue_minus_cost() -> None:
    post = _post("p", "c")
    snapshots = [_shot(post, 30, 2000, orders=4, gmv=300000.0)]
    sources = source_costs(ROWS, PRICES)
    cost = post_cost(post, snapshots, sources, Counter({"c": 1}))
    assert (cost["vnd"], cost["status"], cost["per_1k_views"]) == (999, "known", 499.5)
    assert (cost["per_order"], cost["gmv_minus_cost"]) == (250, 299001)

    split = post_cost(post, snapshots, sources, Counter({"c": 2}))
    assert (split["vnd"], split["shared_by"]) == (500, 2)


def test_an_unknown_cost_or_missing_numbers_stay_none() -> None:
    post = _post("p", "b")
    sources = source_costs(ROWS, PRICES)
    unknown = post_cost(post, [_shot(post, 30, 2000, orders=4, gmv=1.0)], sources, Counter())
    assert unknown["vnd"] is None
    assert {unknown["per_1k_views"], unknown["per_order"], unknown["gmv_minus_cost"]} == {None}
    unmeasured = post_cost(_post("q", "c"), [], sources, Counter({"c": 1}))
    assert (unmeasured["vnd"], unmeasured["per_1k_views"], unmeasured["gmv_minus_cost"]) == (
        999,
        None,
        None,
    )


def test_the_wins_table_and_the_summary_use_only_posts_with_a_known_cost() -> None:
    sources = source_costs(ROWS, PRICES)
    posts = [_post("p1", "c", 5), _post("p2", "a", 5, hook_text="Hook"), _post("p3", "b", 5)]
    shots = [_shot(p, 30, views) for p, views in zip(posts, (1000, 4000, 9000), strict=True)]
    result = analyse(posts, shots, NOW, None, sources, Counter(p["source_id"] for p in posts))
    by_id = {p["post_id"]: p["cost"] for p in result["posts"]}
    assert (by_id["p1"]["per_1k_views"], by_id["p2"]["per_1k_views"]) == (999.0, 504.5)
    assert by_id["p3"]["vnd"] is None
    output = next(t for t in result["wins"] if t["attribute"] == "format")["rows"][0]
    # the third post has no known cost, so the median is of the other two
    assert (output["posts"], output["median_cost_per_1k_views"]) == (3, 751.8)

    finished = [
        {"source_kind": "video", "source_id": "c", "variant_id": None},
        {"source_kind": "hook", "source_id": "c", "variant_id": "hook_1"},
        {"source_kind": "video", "source_id": "d", "variant_id": None},
    ]
    sources["d"] = {"vnd": 1500, "unpriced_requests": 0}
    summary = cost_summary(result["posts"], sources, finished)
    assert summary["spent_vnd"] == 999 + 2018 and summary["posts"] == 3
    assert summary["posts_without_cost"] == 1
    assert (summary["views"], summary["per_1k_views"]) == (5000, 603.4)
    assert (summary["unposted_outputs"], summary["unposted_vnd"]) == (2, 1500)
    assert summary["cheapest"]["post_id"] == "p2" and summary["dearest"]["post_id"] == "p1"


def test_a_result_without_prices_has_no_cost_and_the_wins_column_is_empty() -> None:
    post = _post("p", "c")
    result = analyse([post], [_shot(post, 30, 100)], NOW)
    assert "cost" not in result["posts"][0]
    assert result["wins"][0]["rows"][0]["median_cost_per_1k_views"] is None


# The CSV file


def test_text_that_would_start_a_formula_gets_an_apostrophe_and_numbers_stay_numbers() -> None:
    assert [safe(v) for v in ("=SUM(A1)", "+1", "-1", "@x", "\tx", "Áo", -5, 2.5, "")] == [
        "'=SUM(A1)",
        "'+1",
        "'-1",
        "'@x",
        "'\tx",
        "Áo",
        -5,
        2.5,
        "",
    ]


def test_the_csv_has_a_byte_order_mark_and_keeps_vietnamese_letters() -> None:
    post = _post("p", "c", hook_text="=HYPERLINK(x)", selling_angle="Mát cả ngày", music=True)
    described = analyse([post], [_shot(post, 30, 100)], NOW, None, {}, Counter())["posts"]
    raw = posts_csv(described)
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0]["selling_angle"] == "Mát cả ngày"
    assert rows[0]["hook"] == "'=HYPERLINK(x)"
    assert (rows[0]["music"], rows[0]["views"], rows[0]["cost_status"]) == ("yes", "100", "unknown")


# API


async def _spend(run_id: str, operation: str, backend: str, count: int, workstream: str) -> None:
    tracker = AIUsageTracker(usage_repository())
    event = await tracker.start(
        AIUsageStart(
            workstream=workstream, operation=operation, backend=backend, model="m", run_id=run_id
        )
    )
    await tracker.succeed(event, AIUsageCompletion(request_count=count, output_count=count))


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    media = MediaStore(tmp_path)
    for project in ("111-vabc", "222-vabc"):
        asyncio.run(product_repository().save_brief(project, "", {"title": project}, "draft"))
        asyncio.run(media.write(f"videos/{project}/video.mp4", b"video"))
    asyncio.run(dub_repository().create("dub1", "https://www.douyin.com/video/1", "@a", "Quạt"))
    asyncio.run(_spend("111-vabc", "clip", "video", 1, "product_ad"))
    asyncio.run(_spend("222-vabc", "clip", "video", 1, "product_ad"))
    asyncio.run(_spend("dub1", "tts", "tts", 3, "video_dub"))
    results = ResultService(result_repository(), media, now=lambda: NOW, prices=PRICES)
    today = TodayService(
        today_repository(),
        results,
        result_repository(),
        sample_repository(),
        TrendService(trend_repository(), now=lambda: NOW),
        originality_repository(),
        media,
        now=lambda: NOW,
    )
    app = FastAPI()
    app.include_router(router)

    async def provide_results() -> AsyncIterator[ResultService]:
        yield results

    async def provide_costs() -> AsyncIterator[CostReturnService]:
        yield CostReturnService(results, today)

    app.dependency_overrides[get_result_service] = provide_results
    app.dependency_overrides[get_cost_return_service] = provide_costs
    return TestClient(app)


def _add(client: TestClient, url: str, views: int, **fields: object) -> dict:
    body = {
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "post_url": f"https://www.tiktok.com/@me/video/{url}",
        "posted_at": (NOW - timedelta(days=4)).isoformat(),
        **fields,
    }
    post = client.post(f"{API}/posts", json=body)
    assert post.status_code == 201, post.text
    shot = {"views": views, "captured_at": (NOW - timedelta(days=2)).isoformat()}
    assert (
        client.post(f"{API}/posts/{post.json()['post_id']}/metrics", json=shot).status_code == 201
    )
    return post.json()


def test_the_ledger_costs_the_card_and_the_file_agree(client: TestClient) -> None:
    video = _add(client, "1", 2000)
    _add(client, "2", 1000, source_kind="silent")
    dub = _add(client, "3", 500, source_kind="dub", source_id="dub1", platform="youtube")
    posts = {p["post_id"]: p for p in client.get(API).json()["posts"]}
    # one project, two posts: its 999 d is split between them
    assert posts[video["post_id"]]["cost"]["vnd"] == 500
    assert posts[video["post_id"]]["cost"]["per_1k_views"] == 250.0
    assert posts[dub["post_id"]]["cost"]["vnd"] == 60

    card = client.get(f"{API}/costs").json()
    assert (card["spent_vnd"], card["views"], card["posts"]) == (999 + 60, 3500, 3)
    # the second project is finished and nothing of it was posted
    assert (card["unposted_outputs"], card["unposted_vnd"]) == (1, 999)
    assert card["cheapest"]["post_id"] == dub["post_id"]

    response = client.get(f"{API}/export.csv")
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert len(rows) == 3
    assert {r["cost_vnd"] for r in rows} == {"500", "60"}
    assert client.get(f"{API}/export.csv?account=unassigned").status_code == 200
