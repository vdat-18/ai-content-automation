import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import dub_repository, product_repository, result_repository

from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.result_metrics import (
    parse_value,
    read_export,
    read_labels,
    tiktok_video_id,
)
from ai_content.domains.marketing.products.results import (
    ResultService,
    analyse,
    best_hours,
    daily_views,
    reference_views,
    steadily_falling,
    suggestion,
)
from ai_content.entrypoints.api.dependencies import get_result_service
from ai_content.entrypoints.api.results import router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
API = "/api/v1/results"
TIKTOK = "https://www.tiktok.com/@me/video/7445566778899001122"
# analyse() without prices gives no cost
NO_COST = {"median_cost_per_1k_views": None}


# Reading numbers


@pytest.mark.parametrize(
    ("name", "text", "value"),
    [
        ("views", "12,345", 12345),
        ("views", "12.345", 12345),
        ("views", "1.2K", 1200),
        ("views", "1,2K", 1200),
        ("views", "3.4M", 3_400_000),
        ("views", "2,5 Tr", 2_500_000),
        ("views", "1.234.567", 1_234_567),
        ("likes", "15 N", 15000),
        ("completion_rate", "12.5%", 12.5),
        ("completion_rate", "12,5 %", 12.5),
        ("for_you_share", "85.2%", 85.2),
        ("avg_watch_seconds", "8.4s", 8.4),
        ("avg_watch_seconds", "0:15", 15),
        ("avg_watch_seconds", "1m 5s", 65),
        ("avg_watch_seconds", "12,3 giây", 12.3),
        ("avg_watch_seconds", "7", 7),
        ("gmv", "1.250.000₫", 1_250_000),
        ("gmv", "350000 VND", 350_000),
        ("views", "--", None),
        ("views", "", None),
        ("views", "N/A", None),
        ("views", "many", None),
        ("avg_watch_seconds", "soon", None),
    ],
)
def test_numbers_are_read_as_shown_or_exported(name: str, text: str, value: float | None) -> None:
    assert parse_value(name, text) == value


def test_a_tiktok_post_is_known_by_the_video_id_in_its_address() -> None:
    assert tiktok_video_id(TIKTOK) == "7445566778899001122"
    assert tiktok_video_id("https://www.tiktok.com/tiktokstudio/analytics/7445566778899001122")
    assert tiktok_video_id("https://www.tiktok.com/@me") is None


def test_an_export_is_read_with_english_or_vietnamese_headers_and_unknown_columns_ignored() -> None:
    english = (
        "Video link,Video title,Video views,Likes,Comments,Shares,Average watch time,"
        "Watched full video (%),Post time\n"
        f'{TIKTOK},Áo thun,"1,234",56,7,8,6.5s,22.5%,2026-12-01\n'
    )
    reading = read_export(english)
    assert reading.matched == {
        "Video link": "post_url",
        "Video views": "views",
        "Likes": "likes",
        "Comments": "comments",
        "Shares": "shares",
        "Average watch time": "avg_watch_seconds",
        "Watched full video (%)": "completion_rate",
    }
    assert reading.ignored == ["Video title", "Post time"]
    assert reading.rows[0]["video_id"] == "7445566778899001122"
    assert reading.rows[0]["metrics"] == {
        "views": 1234,
        "likes": 56,
        "comments": 7,
        "shares": 8,
        "avg_watch_seconds": 6.5,
        "completion_rate": 22.5,
    }

    vietnamese = (
        "﻿ID video;Lượt xem;Lượt thích;Bình luận;Lượt chia sẻ;Đã lưu;Thời gian xem trung bình;"
        "Tìm kiếm;Dành cho bạn;Người theo dõi mới;Đơn hàng;Doanh thu (₫)\n"
        "7445566778899001122;12.345;1,2K;30;4;9;0:08;5,5%;80,1%;12;3;450.000\n"
    )
    reading = read_export(vietnamese)
    assert reading.ignored == []
    assert reading.rows[0]["video_id"] == "7445566778899001122"
    assert reading.rows[0]["metrics"] == {
        "views": 12345,
        "likes": 1200,
        "comments": 30,
        "shares": 4,
        "saves": 9,
        "avg_watch_seconds": 8,
        "search_share": 5.5,
        "for_you_share": 80.1,
        "new_followers": 12,
        "orders": 3,
        "gmv": 450000,
    }


def test_labels_from_an_analytics_page_use_the_same_names() -> None:
    reading = read_labels([("Video views", "2.1K"), ("Search", "12%"), ("Total play time", "3h")])
    assert reading.matched == {"Video views": "views", "Search": "search_share"}
    assert reading.ignored == ["Total play time"]
    assert reading.rows[0]["metrics"] == {"views": 2100, "search_share": 12}


# Analysis


def _post(post_id: str, days_ago: float, **fields: object) -> dict[str, object]:
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": "111",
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


def _shot(post: dict[str, object], hours: float, views: int, **metrics: object) -> dict:
    return {
        "snapshot_id": f"{post['post_id']}-{hours}",
        "post_id": post["post_id"],
        "captured_at": post["posted_at"] + timedelta(hours=hours),  # type: ignore[operator]
        "views": views,
        **metrics,
    }


def test_a_snapshot_without_views_does_not_hide_the_views_of_an_earlier_one() -> None:
    post = _post("1", days_ago=5)
    viewed, orders_only = _shot(post, 25, 800), _shot(post, 30, None, orders=3)
    assert reference_views(post, [orders_only, viewed]) == 800
    assert reference_views(post, [viewed, orders_only]) == 800


def test_each_post_is_compared_with_the_median_of_its_platform_at_about_a_day() -> None:
    posts = [_post(str(n), days_ago=5) for n in range(1, 4)]
    posts.append(_post("4", days_ago=5, platform="facebook"))
    posts.append(_post("5", days_ago=0.5))
    snapshots = [
        _shot(posts[0], 6, 50),  # too early: not compared
        _shot(posts[0], 25, 1000),
        _shot(posts[0], 100, 9000),  # later snapshots do not move the comparison
        _shot(posts[1], 30, 2000),
        _shot(posts[2], 26, 4000),
        _shot(posts[3], 24, 10),
        _shot(posts[4], 6, 700),
    ]
    result = analyse(posts, snapshots, NOW)
    assert result["baselines"] == {
        "tiktok": {
            "median_views": 2000,
            "posts": 3,
            "account_id": None,
            "platform": "tiktok",
            "label": "tiktok",
        },
        "facebook": {
            "median_views": 10,
            "posts": 1,
            "account_id": None,
            "platform": "facebook",
            "label": "facebook",
        },
    }
    by_id = {post["post_id"]: post for post in result["posts"]}
    assert [by_id[n]["ratio"] for n in "12345"] == [0.5, 1.0, 2.0, 1.0, None]
    assert result["thin_baseline"] is True  # 3 posts, fewer than 5
    assert by_id["1"]["thin_baseline"] is True
    assert by_id["1"]["latest"]["views"] == 9000


def test_a_weak_or_fading_post_three_days_old_gets_the_cheapest_refresh_never_a_repost() -> None:
    posts = [
        _post("weak", days_ago=4),
        _post("fresh", days_ago=2),
        _post("fine", days_ago=4),
        _post("fading", days_ago=6),
    ]
    snapshots = [
        _shot(posts[0], 24, 300),
        _shot(posts[1], 24, 100),
        _shot(posts[2], 24, 1000),
        _shot(posts[3], 24, 3000),
        _shot(posts[3], 48, 4000),
        _shot(posts[3], 72, 4500, comments=12),
    ]
    by_id = {p["post_id"]: p for p in analyse(posts, snapshots, NOW)["posts"]}
    assert by_id["weak"]["flag"]["reason"] == "low"
    assert by_id["weak"]["flag"]["action"] == "new_cover_keyword"
    assert by_id["fresh"]["flag"] is None  # too young to judge, though below half
    assert by_id["fine"]["flag"] is None
    assert by_id["fading"]["daily_views"] == [3000, 1000, 500]
    assert by_id["fading"]["flag"]["reason"] == "falling"
    assert by_id["fading"]["flag"]["action"] == "reply_video"


def test_the_refresh_follows_what_the_numbers_say() -> None:
    video, dub = _post("1", 4), _post("2", 4, source_kind="dub")
    leaving = {"completion_rate": 12.0, "comments": 3}
    assert suggestion(video, leaving, "low")["action"] == "new_hook"
    assert suggestion(dub, leaving, "low")["action"] == "new_cover_keyword"
    assert suggestion(dub, {"comments": 3}, "falling")["action"] == "new_cover_keyword"
    assert suggestion(video, {"comments": 0}, "falling")["action"] == "new_cover_keyword"
    for latest, reason in ((leaving, "low"), ({"comments": 3}, "falling"), (None, "low")):
        assert "repost" not in suggestion(video, latest, reason)["advice"].lower()


def test_daily_views_start_from_the_post_and_falling_needs_three_steps_down() -> None:
    post = _post("1", 5)
    assert daily_views(post, [_shot(post, 12, 500), _shot(post, 36, 1500)]) == [1000, 1000]
    assert steadily_falling([900, 500, 300])
    assert not steadily_falling([500, 300])
    assert not steadily_falling([900, 500, 500])


def test_what_wins_groups_posts_by_attribute_and_warns_below_five_posts() -> None:
    posts = [
        _post(
            str(n), 5, music=n % 2 == 0, hook_text="Đừng mua" if n < 6 else "", duration_seconds=15
        )
        for n in range(1, 8)
    ]
    views = {"1": 100, "2": 400, "3": 200, "4": 400, "5": 300, "6": 800, "7": 200}
    snapshots = [_shot(post, 24, views[post["post_id"]]) for post in posts]
    wins = {row["attribute"]: row["rows"] for row in analyse(posts, snapshots, NOW)["wins"]}
    assert wins["music"] == [
        {"value": "With music", "posts": 3, "median_ratio": 1.33, "few": True, **NO_COST},
        {"value": "No music", "posts": 4, "median_ratio": 0.67, "few": True, **NO_COST},
    ]
    assert wins["hook"] == [
        {"value": "Đừng mua", "posts": 5, "median_ratio": 1.0, "few": False, **NO_COST}
    ]
    assert wins["length"][0]["value"] == "15 s or less"
    assert wins["search_keyword"][0]["value"] == "No keyword"
    assert wins["selling_angle"] == []
    assert wins["video_format"] == wins["hook_type"] == []  # unknown is not a group


def test_what_wins_groups_posts_by_the_video_format_and_hook_type_of_their_brief() -> None:
    posts = [
        _post("1", 5, video_format="hands_on", hook_type="question"),
        _post("2", 5, video_format="hands_on", hook_type="shock"),
        _post("3", 5, video_format="review", hook_type="question"),
    ]
    views = {"1": 400, "2": 200, "3": 100}
    snapshots = [_shot(post, 24, views[post["post_id"]]) for post in posts]
    wins = {row["attribute"]: row for row in analyse(posts, snapshots, NOW)["wins"]}
    assert wins["video_format"]["label"] == "Video format"
    assert [(r["value"], r["posts"]) for r in wins["video_format"]["rows"]] == [
        ("Hands using the product", 2),
        ("Personal review", 1),
    ]
    assert [r["value"] for r in wins["hook_type"]["rows"]] == ["Question", "Shock"]
    assert wins["format"]["label"] == "Output"  # what was posted: a video, a hook variant...


# API


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


@pytest.fixture
def client(media: MediaStore) -> TestClient:
    products = product_repository()
    brief = {"selling_angle": "Mát cả ngày", "format": "hands_on", "hook_type": "question"}
    asyncio.run(products.save_brief("111-vabc", "", brief, "draft"))
    asyncio.run(dub_repository().create("dub1", "https://www.douyin.com/video/1", "@a", "Quạt"))
    asyncio.run(
        media.write(
            "videos/111-vabc/hooks.json",
            json.dumps({"hooks": [{"id": "hook_2", "angle": "hỏi", "text": "Nóng quá?"}]}).encode(),
        )
    )
    service = ResultService(result_repository(), media, now=lambda: NOW)
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[ResultService]:
        yield service

    app.dependency_overrides[get_result_service] = provide
    return TestClient(app)


def _new(**fields: object) -> dict[str, object]:
    return {
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "post_url": TIKTOK,
        "posted_at": "2026-12-01T20:00:00+07:00",
        **fields,
    }


def test_a_post_links_to_what_was_made_and_learns_its_attributes(client: TestClient) -> None:
    created = client.post(f"{API}/posts", json=_new(music=False, duration_seconds=30))
    assert created.status_code == 201, created.text
    post = created.json()
    assert (post["platform_post_id"], post["selling_angle"], post["music"]) == (
        "7445566778899001122",
        "Mát cả ngày",
        False,
    )
    hook = client.post(
        f"{API}/posts",
        json=_new(source_kind="hook", variant_id="hook_2", post_url=f"{TIKTOK}9"),
    ).json()
    assert hook["hook_text"] == "Nóng quá?"
    # the brief's format and hook type are kept; a hook variant opens with its own hook
    assert (post["video_format"], post["hook_type"]) == ("hands_on", "question")
    assert (hook["video_format"], hook["hook_type"]) == ("hands_on", "")
    dub = client.post(
        f"{API}/posts",
        json=_new(
            source_kind="dub", source_id="dub1", platform="youtube", post_url="https://youtu.be/x"
        ),
    ).json()
    assert (dub["platform_post_id"], dub["selling_angle"], dub["video_format"]) == (None, "", "")

    changed = client.patch(f"{API}/posts/{post['post_id']}", json={"search_keyword": "áo mát"})
    assert changed.json()["search_keyword"] == "áo mát"
    changed = client.patch(f"{API}/posts/{post['post_id']}", json={"hook_type": "story"})
    assert changed.json()["hook_type"] == "story"
    for wrong in ({"hook_type": "funny"}, {"video_format": None}):
        assert client.patch(f"{API}/posts/{post['post_id']}", json=wrong).status_code == 422
    assert len(client.get(API).json()["posts"]) == 3


def test_only_what_was_made_and_a_known_shape_is_accepted(client: TestClient) -> None:
    assert client.post(f"{API}/posts", json=_new(source_id="nope")).status_code == 404
    assert client.post(f"{API}/posts", json=_new(source_kind="dub")).status_code == 404
    for wrong in (
        {"platform": "myspace"},
        {"post_url": "tiktok.com/x"},
        {"posted_at": "2026-12-01T20:00:00"},
        {"source_kind": "hook"},
        {"variant_id": "hook_1"},
        {"source_kind": "reply", "variant_id": "hook_1"},
    ):
        assert client.post(f"{API}/posts", json=_new(**wrong)).status_code == 422, wrong
    assert client.post(f"{API}/posts", json=_new()).status_code == 201
    assert client.post(f"{API}/posts", json=_new()).status_code == 409
    post_id = client.get(API).json()["posts"][0]["post_id"]
    assert client.patch(f"{API}/posts/{post_id}", json={"post_url": None}).status_code == 422
    assert client.post(f"{API}/posts/{post_id}/metrics", json={}).status_code == 422
    assert client.post(f"{API}/posts/x/metrics", json={"views": 1}).status_code == 404
    assert (
        client.post(f"{API}/posts/{post_id}/metrics", json={"completion_rate": 101}).status_code
        == 422
    )


def test_numbers_come_from_the_form_a_csv_export_or_the_extension(client: TestClient) -> None:
    post_id = client.post(f"{API}/posts", json=_new()).json()["post_id"]
    by_form = client.post(
        f"{API}/posts/{post_id}/metrics",
        json={"views": 900, "likes": 40, "captured_at": "2026-12-02T21:00:00+07:00"},
    )
    assert by_form.status_code == 201, by_form.text

    csv = (
        "Video link,Video views,Saves,Mystery\n"
        f'{TIKTOK}?lang=vi,"2,500",31,x\n'
        "https://www.tiktok.com/@other/video/1234567890123,10,1,y\n"
    )
    report = client.post(f"{API}/import", json={"csv": csv}).json()
    assert report["matched_columns"] == {
        "Video link": "post_url",
        "Video views": "views",
        "Saves": "saves",
    }
    assert report["ignored_columns"] == ["Mystery"]
    assert (report["has_post_column"], report["rows"], report["imported"]) == (True, 2, 1)
    assert report["unmatched"] == [
        {
            "line": 3,
            "post": "https://www.tiktok.com/@other/video/1234567890123",
            "reason": "not in the ledger",
        }
    ]

    captured = client.post(
        f"{API}/capture",
        json={
            "page_url": "https://www.tiktok.com/tiktokstudio/analytics/7445566778899001122",
            "pairs": [
                ["Video views", "3.1K"],
                ["Watched full video", "18.2%"],
                ["Following", "2%"],
            ],
        },
    ).json()
    assert (captured["imported"], captured["ignored_columns"]) == (1, ["Following"])

    post = client.get(API).json()["posts"][0]
    assert [(s["source"], s["views"]) for s in post["snapshots"]] == [
        ("form", 900),
        ("csv", 2500),
        ("extension", 3100),
    ]
    assert post["reference_views"] == 900
    assert post["latest"]["completion_rate"] == 18.2

    no_posts = client.post(
        f"{API}/import", json={"csv": "Date,Video views\n2026-12-01,10\n"}
    ).json()
    assert (no_posts["has_post_column"], no_posts["imported"]) == (False, 0)


def test_a_snapshot_or_a_post_can_be_removed(client: TestClient) -> None:
    post_id = client.post(f"{API}/posts", json=_new()).json()["post_id"]
    client.post(f"{API}/posts/{post_id}/metrics", json={"views": 5})
    snapshot_id = client.get(API).json()["posts"][0]["snapshots"][0]["snapshot_id"]
    assert client.delete(f"{API}/metrics/{snapshot_id}").json() == {"deleted": True}
    assert client.delete(f"{API}/metrics/{snapshot_id}").status_code == 404
    client.post(f"{API}/posts/{post_id}/metrics", json={"views": 5})
    assert client.delete(f"{API}/posts/{post_id}").json() == {"deleted": True}
    assert client.get(API).json()["posts"] == []
    assert client.delete(f"{API}/posts/{post_id}").status_code == 404


# Best posting hours


def _at_vietnam_hour(post_id: str, hour: int, views: int) -> tuple[dict, dict]:
    post = _post(post_id, days_ago=3, account_id="acc")
    post["posted_at"] = datetime(2026, 12, 4, hour, tzinfo=timezone(timedelta(hours=7)))
    return post, _shot(post, 25, views)


def test_best_hours_names_the_window_with_the_best_median_ratio_in_vietnam_time() -> None:
    pairs = [
        _at_vietnam_hour("1", 19, 3000),
        _at_vietnam_hour("2", 20, 2000),
        _at_vietnam_hour("3", 7, 500),
        _at_vietnam_hour("4", 8, 400),
        _at_vietnam_hour("5", 13, 1000),
    ]
    result = best_hours(analyse([p for p, _ in pairs], [s for _, s in pairs], NOW)["posts"])
    assert (result["measured"], result["needed"]) == (5, 0)
    assert (result["best"]["start_hour"], result["best"]["end_hour"]) == (18, 21)
    assert result["best"]["posts"] == 2
    assert [w["start_hour"] for w in result["windows"]] == [18, 6]


def test_best_hours_needs_five_measured_posts_and_says_how_many_more() -> None:
    pairs = [_at_vietnam_hour(str(n), 20, 1000) for n in range(3)]
    result = best_hours(analyse([p for p, _ in pairs], [s for _, s in pairs], NOW)["posts"])
    assert result == {"measured": 3, "needed": 2, "best": None}


def test_best_hours_endpoint_is_404_for_an_unknown_account(client: TestClient) -> None:
    assert client.get(f"{API}/best-hours", params={"account_id": "nope"}).status_code == 404
    account = client.post(f"{API}/accounts", json={"platform": "tiktok", "label": "@me"}).json()
    body = client.get(f"{API}/best-hours", params={"account_id": account["account_id"]}).json()
    assert body == {"measured": 0, "needed": 5, "best": None}
