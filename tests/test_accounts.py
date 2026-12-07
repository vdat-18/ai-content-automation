import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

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
)

from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService, analyse
from ai_content.domains.marketing.products.today import cadence, fingerprint_id, plan_warnings
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.entrypoints.api.dependencies import get_result_service, get_today_service
from ai_content.entrypoints.api.results import router as results_router
from ai_content.entrypoints.api.today import router as today_router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
RESULTS = "/api/v1/results"
TODAY = "/api/v1/today"
URL = "https://www.tiktok.com/@a/video/"
ACCOUNTS = [
    {"account_id": "a", "label": "@shop_a", "platform": "tiktok", "niche": ""},
    {"account_id": "b", "label": "@shop_b", "platform": "tiktok", "niche": ""},
]
NAMES = {"a": "@shop_a", "b": "@shop_b"}


def _post(post_id: str, days_ago: float, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": "p1",
        "variant_id": None,
        "platform": "tiktok",
        "account_id": None,
        "post_url": f"{URL}{post_id}",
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


def _shot(post: dict[str, Any], hours: float, views: int) -> dict[str, Any]:
    return {
        "snapshot_id": f"{post['post_id']}-{hours}",
        "post_id": post["post_id"],
        "captured_at": post["posted_at"] + timedelta(hours=hours),
        "views": views,
    }


def _plan(plan_id: str, at: datetime, **fields: Any) -> dict[str, Any]:
    return {
        "plan_id": plan_id,
        "source_kind": "video",
        "source_id": "p1",
        "variant_id": None,
        "platform": "tiktok",
        "account_id": None,
        "planned_at": at,
        "status": "planned",
        **fields,
    }


# Baselines and what wins


def test_each_account_has_its_own_baseline_and_unassigned_posts_fall_back_to_the_platform() -> None:
    posts = [
        _post("a1", 5, account_id="a"),
        _post("a2", 5, account_id="a"),
        _post("b1", 5, account_id="b"),
        _post("u1", 5),
    ]
    snapshots = [
        _shot(posts[0], 24, 100),
        _shot(posts[1], 24, 300),
        _shot(posts[2], 24, 10_000),
        _shot(posts[3], 24, 50),
    ]
    result = analyse(posts, snapshots, NOW, ACCOUNTS)
    assert result["baselines"]["a"] == {
        "median_views": 200,
        "posts": 2,
        "account_id": "a",
        "platform": "tiktok",
        "label": "@shop_a",
    }
    assert result["baselines"]["b"]["median_views"] == 10_000
    assert result["baselines"]["tiktok"]["label"] == "tiktok"
    by_id = {p["post_id"]: p for p in result["posts"]}
    assert [by_id[n]["ratio"] for n in ("a1", "a2", "b1", "u1")] == [0.5, 1.5, 1.0, 1.0]
    assert by_id["a1"]["account_label"] == "@shop_a"
    assert by_id["u1"]["account_label"] is None
    accounts = next(w for w in result["wins"] if w["attribute"] == "account")
    assert {row["value"] for row in accounts["rows"]} == {"@shop_a", "@shop_b"}


def test_a_weak_post_is_flagged_against_its_own_account_not_the_platform() -> None:
    posts = [_post("big", 5, account_id="b"), _post("small", 5, account_id="a")]
    snapshots = [_shot(posts[0], 24, 100_000), _shot(posts[1], 24, 500)]
    by_id = {p["post_id"]: p for p in analyse(posts, snapshots, NOW, ACCOUNTS)["posts"]}
    assert by_id["small"]["ratio"] == 1.0
    assert by_id["small"]["flag"] is None


# Cadence


def test_cadence_counts_posts_per_account_and_lists_an_account_without_posts() -> None:
    posts = [_post(f"a{n}", n, account_id="a") for n in range(1, 4)]
    posts.append(_post("u", 1))
    rows = cadence(posts, [], NOW, ACCOUNTS)
    assert rows == [
        {"platform": "tiktok", "posted_7d": 1, "planned_7d": 0, "state": "low"},
        {
            "platform": "tiktok",
            "account_id": "a",
            "account_label": "@shop_a",
            "posted_7d": 3,
            "planned_7d": 0,
            "state": "on_track",
        },
        {
            "platform": "tiktok",
            "account_id": "b",
            "account_label": "@shop_b",
            "posted_7d": 0,
            "planned_7d": 0,
            "state": "low",
        },
    ]


def test_the_unassigned_tiktok_row_is_dropped_when_an_account_covers_tiktok_and_nothing_is_loose() -> (
    None
):
    rows = cadence([], [], NOW, ACCOUNTS[:1])
    assert [r.get("account_id") for r in rows] == ["a"]
    assert [r["platform"] for r in cadence([], [], NOW, [])] == ["tiktok"]


# Warnings


def _fingerprints(*outputs: tuple[str, str, str | None]) -> dict[str, dict[str, Any]]:
    found = {}
    for kind, project, variant in outputs:
        key = fingerprint_id(kind, project, variant)
        found[key] = {
            "output_id": key,
            "kind": kind,
            "group_id": project,
            "title": "Quạt",
            "clips": ["c1", "c2"],
            "voiceover": "quạt mini mát cả ngày",
            "hook": "nóng quá",
            "frames": ["00000000000000ff"],
        }
    return found


def test_the_same_output_on_a_second_account_is_warned_as_penalised() -> None:
    plan = _plan("new", NOW + timedelta(days=1), account_id="b")
    [warning] = plan_warnings(plan, [_post("old", 1, account_id="a")], [], {}, NAMES)
    assert warning["code"] == "same_output"
    assert "@shop_a (TikTok)" in warning["message"]
    assert "two accounts is penalised" in warning["message"]
    planned = [_plan("other", NOW + timedelta(days=2), account_id="a")]
    [again] = plan_warnings(plan, [], planned, {}, NAMES)
    assert "planned on @shop_a" in again["message"]
    same_account = _plan("new", NOW + timedelta(days=1), account_id="a")
    [plain] = plan_warnings(same_account, [_post("old", 1, account_id="a")], [], {}, NAMES)
    assert "penalised" not in plain["message"]


def test_near_duplicates_of_a_product_on_two_accounts_close_together_are_warned() -> None:
    prints = _fingerprints(("video", "p1", None), ("hook", "p1", "hook_1"))
    posted = [_post("main", 1, account_id="a")]
    hook = _plan("h", NOW + timedelta(days=1), source_kind="hook", variant_id="hook_1")
    other = {**hook, "account_id": "b"}
    [warning] = plan_warnings(other, posted, [], prints, NAMES)
    assert warning["code"] == "similar_other_account"
    assert "@shop_a" in warning["message"]
    [same] = plan_warnings({**hook, "account_id": "a"}, posted, [], prints, NAMES)
    assert same["code"] == "too_similar"
    # an unassigned side is not compared: nothing says it is a different account
    assert plan_warnings(hook, posted, [], prints, NAMES) == []
    far = {**other, "planned_at": NOW + timedelta(days=5)}
    assert plan_warnings(far, posted, [], prints, NAMES) == []


def test_the_weekly_limit_counts_each_account_apart() -> None:
    posted = [_post(f"p{n}", n, source_id=f"x{n}", account_id="a") for n in range(1, 6)]
    on_a = _plan("n", NOW + timedelta(hours=1), source_id="p9", account_id="a")
    assert [w["code"] for w in plan_warnings(on_a, posted, [], {}, NAMES)] == ["cadence"]
    on_b = _plan("n", NOW + timedelta(hours=1), source_id="p9", account_id="b")
    assert plan_warnings(on_b, posted, [], {}, NAMES) == []


# API


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


@pytest.fixture
def client(media: MediaStore) -> TestClient:
    products = product_repository()
    asyncio.run(products.save_brief("111-vabc", "", {"title": "Quạt mini"}, "draft"))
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


def _account(client: TestClient, label: str = "@shop_a", platform: str = "tiktok") -> str:
    created = client.post(f"{RESULTS}/accounts", json={"label": label, "platform": platform})
    assert created.status_code == 201, created.text
    return created.json()["account_id"]


def _new_post(n: int, **fields: object) -> dict[str, object]:
    return {
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "post_url": f"{URL}{n}",
        "posted_at": "2026-12-01T20:00:00+07:00",
        **fields,
    }


def test_accounts_are_added_changed_and_removed(client: TestClient) -> None:
    account = client.post(
        f"{RESULTS}/accounts", json={"label": "@shop_a", "platform": "tiktok", "niche": "Quạt"}
    ).json()
    assert (account["label"], account["niche"]) == ("@shop_a", "Quạt")
    dup = client.post(f"{RESULTS}/accounts", json={"label": "@shop_a", "platform": "tiktok"})
    assert dup.status_code == 409
    assert _account(client, "@shop_a", "facebook")  # the same label on another platform is fine
    for body in ({"label": " ", "platform": "tiktok"}, {"label": "x", "platform": "myspace"}):
        assert client.post(f"{RESULTS}/accounts", json=body).status_code == 422
    path = f"{RESULTS}/accounts/{account['account_id']}"
    changed = client.patch(path, json={"label": "@shop_c", "niche": ""}).json()
    assert (changed["label"], changed["niche"], changed["platform"]) == ("@shop_c", "", "tiktok")
    assert client.patch(path, json={"label": None}).status_code == 422
    assert client.patch(f"{RESULTS}/accounts/nope", json={"label": "x"}).status_code == 404
    assert len(client.get(f"{RESULTS}/accounts").json()["items"]) == 2
    assert client.delete(path).json() == {"deleted": True}
    assert client.delete(path).status_code == 404


def test_a_post_without_an_account_still_works_and_a_post_with_one_must_match_its_platform(
    client: TestClient,
) -> None:
    loose = client.post(f"{RESULTS}/posts", json=_new_post(1))
    assert loose.status_code == 201
    assert loose.json()["account_id"] is None
    account = _account(client)
    mine = client.post(f"{RESULTS}/posts", json=_new_post(2, account_id=account))
    assert mine.status_code == 201
    assert mine.json()["account_id"] == account
    wrong = client.post(
        f"{RESULTS}/posts", json=_new_post(3, account_id=account, platform="youtube")
    )
    assert wrong.status_code == 422
    assert client.post(f"{RESULTS}/posts", json=_new_post(4, account_id="nope")).status_code == 404
    moved = client.patch(f"{RESULTS}/posts/{loose.json()['post_id']}", json={"account_id": account})
    assert moved.json()["account_id"] == account
    bad = client.patch(f"{RESULTS}/posts/{loose.json()['post_id']}", json={"platform": "youtube"})
    assert bad.status_code == 422


def test_the_ledger_can_be_filtered_by_account_and_deleting_an_account_unassigns_its_posts(
    client: TestClient,
) -> None:
    account = _account(client)
    client.post(f"{RESULTS}/posts", json=_new_post(1, account_id=account))
    client.post(f"{RESULTS}/posts", json=_new_post(2))
    everything = client.get(RESULTS).json()
    assert len(everything["posts"]) == 2
    assert everything["accounts"][0]["account_id"] == account
    posts = client.get(RESULTS, params={"account": account}).json()["posts"]
    assert [p["account_label"] for p in posts] == ["@shop_a"]
    assert [
        p["account_id"]
        for p in client.get(RESULTS, params={"account": "unassigned"}).json()["posts"]
    ] == [None]
    client.delete(f"{RESULTS}/accounts/{account}")
    after = client.get(RESULTS).json()["posts"]
    assert [p["account_id"] for p in after] == [None, None]


def test_a_plan_belongs_to_an_account_and_warns_about_the_same_video_on_a_second(
    client: TestClient,
) -> None:
    first, second = _account(client), _account(client, "@shop_b")
    plan = {
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "planned_at": (NOW + timedelta(days=1)).isoformat(),
    }
    made = client.post(f"{TODAY}/plans", json={**plan, "account_id": first})
    assert made.status_code == 201
    assert made.json()["account_label"] == "@shop_a"
    other = client.post(f"{TODAY}/plans", json={**plan, "account_id": second}).json()
    [warning] = other["warnings"]
    assert warning["code"] == "same_output"
    assert "@shop_a" in warning["message"]
    wrong = client.post(f"{TODAY}/plans", json={**plan, "platform": "youtube", "account_id": first})
    assert wrong.status_code == 422
    assert client.post(f"{TODAY}/plans", json={**plan, "account_id": "nope"}).status_code == 404
    cadence_rows = client.get(TODAY).json()["cadence"]
    assert [(r.get("account_label"), r["planned_7d"]) for r in cadence_rows] == [
        ("@shop_a", 1),
        ("@shop_b", 1),
    ]
    done = client.post(
        f"{TODAY}/plans/{made.json()['plan_id']}/done", json={"post_url": f"{URL}99"}
    ).json()
    assert done["post"]["account_id"] == first
