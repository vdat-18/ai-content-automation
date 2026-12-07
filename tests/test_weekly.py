import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import (
    capture_repository,
    dub_repository,
    originality_repository,
    product_repository,
    result_repository,
    sample_repository,
    today_repository,
    trend_repository,
)

from ai_content.domains.marketing.products.comments import CommentService
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService, analyse
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.domains.marketing.products.weekly import build_week
from ai_content.entrypoints.api.dependencies import get_result_service, get_today_service
from ai_content.entrypoints.api.results import router as results_router
from ai_content.entrypoints.api.today import router as today_router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
TODAY = date(2026, 12, 7)
TITLES = {"p1": "Quạt"}
ACCOUNTS = [
    {"account_id": "a", "label": "@shop_a", "platform": "tiktok", "niche": ""},
    {"account_id": "b", "label": "@shop_b", "platform": "tiktok", "niche": ""},
]


def _post(post_id: str, days_ago: float, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": "p1",
        "variant_id": None,
        "platform": "tiktok",
        "account_id": "a",
        "post_url": f"https://www.tiktok.com/@a/video/{post_id}",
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


def _views(post: dict[str, Any], views: int) -> dict[str, Any]:
    return {
        "snapshot_id": f"{post['post_id']}-24",
        "post_id": post["post_id"],
        "captured_at": post["posted_at"] + timedelta(hours=25),
        "views": views,
    }


def _week(
    posts: list[dict[str, Any]], views: dict[str, int] | None = None, **given: Any
) -> dict[str, Any]:
    """The review of `posts`, measured at the given views of their first day."""
    snapshots = [_views(p, views[p["post_id"]]) for p in posts if p["post_id"] in (views or {})]
    ledger = analyse(posts, snapshots, NOW, ACCOUNTS)
    empty: dict[str, Any] = {
        "plans": [],
        "samples": [],
        "finished": [],
        "comments": [],
        "titles": TITLES,
    }
    return build_week(
        now=NOW,
        today=TODAY,
        described=ledger["posts"],
        baselines=ledger["baselines"],
        accounts=ACCOUNTS,
        **{**empty, **given},
    )


def _kinds(review: dict[str, Any]) -> list[str]:
    return [action["kind"] for action in review["actions"]]


def test_with_no_posts_the_review_says_so_and_asks_for_the_first_ones() -> None:
    review = _week([])
    assert review["notes"] == ["No post in the last 7 days, so there is nothing to compare yet."]
    assert [(g["label"], g["posted_7d"], g["state"]) for g in review["groups"]] == [
        ("@shop_a (TikTok)", 0, "low"),
        ("@shop_b (TikTok)", 0, "low"),
    ]
    assert all(g["best"] is None and g["baseline"] is None for g in review["groups"])
    assert _kinds(review) == ["cadence", "cadence"]
    assert "has no post yet" in review["actions"][0]["title"]
    assert review["formats"] == {"video_format": None, "hook_type": None}


def test_each_account_shows_its_posts_against_its_own_baseline_with_best_and_worst() -> None:
    posts = [
        _post("old", 20),
        _post("a1", 2, video_format="hands_on", hook_type="question"),
        _post("a2", 3, video_format="hands_on", hook_type="shock"),
        _post("a3", 4, video_format="review", hook_type="question"),
        _post("b1", 1, account_id="b"),
    ]
    review = _week(posts, {"old": 200, "a1": 400, "a2": 200, "a3": 100, "b1": 90_000})
    mine, other = review["groups"]
    assert (mine["posted_7d"], mine["state"], mine["days_since_last"]) == (3, "on_track", 2.0)
    assert mine["baseline"] == {"median_views": 200, "posts": 4, "few": True}
    assert (mine["best"]["ratio"], mine["best"]["name"]) == (2.0, "Video “Quạt”")
    assert mine["best"]["video_format"] == "Hands using the product"
    assert mine["worst"]["ratio"] == 0.5
    # the other account has a single post: it is its own baseline and no worst is shown
    assert (other["posted_7d"], other["best"]["ratio"], other["worst"]) == (1, 1.0, None)
    assert other["state"] == "low"
    # only groups with 2 or more measured posts are compared
    assert review["formats"]["video_format"] == {
        "value": "Hands using the product",
        "posts": 2,
        "median_ratio": 1.5,
        "few": True,
    }
    assert review["formats"]["hook_type"]["value"] == "Question"
    assert any("hint, not a result" in note for note in review["notes"])
    assert any("fewer than 5 posts" in note for note in review["notes"])


def test_a_week_with_one_format_per_post_compares_nothing() -> None:
    posts = [_post("a1", 1, video_format="review"), _post("a2", 2, video_format="hands_on")]
    review = _week(posts, {"a1": 100, "a2": 300})
    assert review["formats"] == {"video_format": None, "hook_type": None}
    assert any("none is compared" in note for note in review["notes"])
    unmeasured = _week([_post("a1", 1)])
    assert any("no numbers from 24 hours" in note for note in unmeasured["notes"])
    assert any("Fewer than 2 posts" in note for note in unmeasured["notes"])


def _comment(n: int, post_id: str, text: str, likes: int, replied: bool = False) -> dict[str, Any]:
    return {
        "comment_id": f"c{n}",
        "post_id": post_id,
        "text": text,
        "likes": likes,
        "time_text": None,
        "author_replied": replied,
        "captured_at": NOW,
    }


def test_unanswered_questions_of_recent_posts_lead_to_a_reply_video() -> None:
    posts = [_post("new", 2), _post("stale", 20)]
    comments = [
        _comment(1, "new", "Giá bao nhiêu vậy?", 3),
        _comment(2, "new", "Có ship không?", 9, replied=True),
        _comment(3, "new", "Đẹp quá", 50),
        _comment(4, "new", "Size nào mặc vừa?", 7),
        _comment(5, "stale", "Link đâu?", 99),
    ]
    review = _week(posts, comments=comments)
    assert review["questions"]["unanswered"] == 2
    assert [q["text"] for q in review["questions"]["top"]] == [
        "Size nào mặc vừa?",
        "Giá bao nhiêu vậy?",
    ]
    reply = next(a for a in review["actions"] if a["kind"] == "reply")
    assert "Size nào mặc vừa?" in reply["title"]
    assert reply["link"] == "/studio/p1"


def test_the_actions_come_from_the_numbers_and_stay_within_five() -> None:
    posts = [_post("old", 20), _post("fresh", 1.2), _post("weak", 5), _post("main", 6)]
    sample = {
        "sample_id": "s",
        "product_id": "p1",
        "product_title": "Quạt",
        "status": "received",
        "post_by": TODAY - timedelta(days=1),
    }
    silent = {"source_kind": "silent", "source_id": "p1", "variant_id": None}
    review = _week(
        posts,
        {"old": 1000, "weak": 100, "main": 1000},
        samples=[sample],
        finished=[silent],
        comments=[_comment(1, "weak", "Giá bao nhiêu?", 4)],
    )
    # the weak post's refresh is a sixth reason: the list stops at five
    assert _kinds(review) == ["sample", "measure", "cadence", "reply", "silent"]
    assert review["to_measure"] == 3
    assert review["samples"][0]["state"] == "overdue"
    assert review["actions"][2]["title"] == "@shop_b (TikTok): has no post yet"
    assert "different day" in review["actions"][4]["title"]
    assert [g["state"] for g in review["groups"]] == ["on_track", "low"]


def test_a_silent_version_already_posted_or_planned_is_not_asked_for() -> None:
    posts = [_post("main", 2), _post("quiet", 1, source_kind="silent")]
    silent = {"source_kind": "silent", "source_id": "p1", "variant_id": None}
    assert "silent" not in _kinds(_week(posts, finished=[silent]))
    plan = {
        **silent,
        "status": "planned",
        "platform": "tiktok",
        "planned_at": NOW + timedelta(days=1),
    }
    assert "silent" not in _kinds(_week([_post("main", 2)], plans=[plan], finished=[silent]))


# API


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


@pytest.fixture
def client(media: MediaStore) -> TestClient:
    asyncio.run(product_repository().save_brief("111-vabc", "", {"title": "Quạt mini"}, "draft"))
    asyncio.run(dub_repository().create("dub1", "https://www.douyin.com/video/1", "@a", "Quạt"))
    asyncio.run(media.write("videos/111-vabc/video.mp4", b"video"))
    results = ResultService(result_repository(), media, now=lambda: NOW)
    today = TodayService(
        today_repository(),
        results,
        result_repository(),
        sample_repository(),
        TrendService(trend_repository(), now=lambda: NOW),
        originality_repository(),
        media,
        now=lambda: NOW,
        today=lambda: TODAY,
        captures=capture_repository(),
    )
    app = FastAPI()
    app.include_router(results_router)
    app.include_router(today_router)

    async def provide_results() -> AsyncIterator[ResultService]:
        yield results

    async def provide_today() -> AsyncIterator[TodayService]:
        yield today

    app.dependency_overrides[get_result_service] = provide_results
    app.dependency_overrides[get_today_service] = provide_today
    return TestClient(app)


def test_the_week_endpoint_reviews_posts_comments_and_actions(client: TestClient) -> None:
    empty = client.get("/api/v1/today/week")
    assert empty.status_code == 200
    assert empty.json()["groups"][0]["label"] == "TikTok"
    assert empty.json()["target"] == {"min": 2, "max": 5}

    account = client.post(
        "/api/v1/results/accounts", json={"label": "@shop_a", "platform": "tiktok"}
    ).json()["account_id"]
    url = "https://www.tiktok.com/@a/video/7445566778899001122"
    posted_at = (NOW - timedelta(days=2)).isoformat()
    client.post(
        "/api/v1/results/posts",
        json={
            "source_kind": "video",
            "source_id": "111-vabc",
            "platform": "tiktok",
            "account_id": account,
            "post_url": url,
            "posted_at": posted_at,
        },
    )
    asyncio.run(
        CommentService(capture_repository(), now=lambda: NOW).capture(
            url, [{"text": "Giá bao nhiêu?", "likes": "4"}], None
        )
    )
    review = client.get("/api/v1/today/week").json()
    [group] = review["groups"]
    assert (group["label"], group["posted_7d"], group["state"]) == ("@shop_a (TikTok)", 1, "low")
    assert review["questions"]["unanswered"] == 1
    kinds = [a["kind"] for a in review["actions"]]
    assert kinds == ["measure", "cadence", "reply"]
