import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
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
from ai_content.domains.marketing.products.results import ResultService
from ai_content.domains.marketing.products.today import (
    build_board,
    busy_days,
    cadence,
    day_summary,
    fingerprint_id,
    fix_first,
    measure_items,
    plan_warnings,
    preflight_output,
    ready_items,
    refresh_items,
    sample_items,
    series_items,
    too_many,
    trend_items,
)
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.entrypoints.api.dependencies import get_today_service
from ai_content.entrypoints.api.today import router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
TODAY = date(2026, 12, 7)
API = "/api/v1/today"
TITLES = {"p1": "Quạt", "p2": "Mũ"}


def _ago(**delta: float) -> datetime:
    return NOW - timedelta(**delta)


def _post(post_id: str, age: timedelta, *shots: float, **fields: Any) -> dict[str, Any]:
    """A described post of the results ledger; `shots` are the hours after posting of its snapshots."""
    posted_at = NOW - age
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": "p1",
        "variant_id": None,
        "platform": "tiktok",
        "posted_at": posted_at,
        "snapshots": [{"captured_at": posted_at + timedelta(hours=h)} for h in shots],
        "flag": None,
        **fields,
    }


def _plan(plan_id: str, at: datetime, status: str = "planned", **fields: Any) -> dict[str, Any]:
    return {
        "plan_id": plan_id,
        "source_kind": "video",
        "source_id": "p1",
        "variant_id": None,
        "platform": "tiktok",
        "planned_at": at,
        "status": status,
        **fields,
    }


def _ids(items: list[dict[str, Any]]) -> list[str]:
    return [item["id"] for item in items]


# Measurements


def test_a_post_needs_numbers_near_24_hours_3_days_and_7_days() -> None:
    items = measure_items(
        [
            _post("young", timedelta(hours=10)),
            _post("day", timedelta(hours=30)),
            _post("measured", timedelta(hours=30), 26),
            _post("three", timedelta(hours=80), 25),
            _post("week", timedelta(days=8), 25, 75),
            _post("old", timedelta(days=15)),
        ],
        NOW,
        TITLES,
    )
    assert _ids(items) == ["measure:day:24", "measure:three:72", "measure:week:168"]
    assert "3 days" in items[1]["title"]
    assert items[0]["link"] == "/results"


def test_a_late_snapshot_counts_for_the_window_it_falls_in() -> None:
    late = _post("late", timedelta(hours=60), 40)
    assert measure_items([late], NOW, TITLES) == []
    assert _ids(measure_items([_post("none", timedelta(hours=60), 10)], NOW, TITLES)) == [
        "measure:none:24"
    ]


# Samples


def test_samples_that_are_overdue_or_due_soon_are_listed_soonest_first() -> None:
    def sample(sample_id: str, days: int, status: str = "received") -> dict[str, Any]:
        return {
            "sample_id": sample_id,
            "product_id": "p1",
            "product_title": "Quạt",
            "status": status,
            "post_by": TODAY + timedelta(days=days),
        }

    items = sample_items(
        [sample("soon", 2), sample("late", -3), sample("far", 9), sample("done", -1, "posted")],
        TODAY,
    )
    assert _ids(items) == ["sample:late", "sample:soon"]
    assert items[0]["priority"] < items[1]["priority"]
    assert "overdue" in items[0]["title"]


# Refresh, ready to post, series, trends


def test_a_flagged_post_brings_its_cheapest_suggestion_and_never_a_repost() -> None:
    flagged = _post(
        "weak",
        timedelta(days=4),
        flag={"reason": "low", "action": "new_hook", "advice": "Make a new hook variant."},
    )
    cover = _post(
        "cover",
        timedelta(days=4),
        flag={"reason": "falling", "action": "new_cover_keyword", "advice": "New cover."},
    )
    items = refresh_items([flagged, cover, _post("fine", timedelta(days=4))], TITLES)
    assert [(i["id"], i["link"]) for i in items] == [
        ("refresh:weak", "/studio/p1"),
        ("refresh:cover", "/results"),
    ]
    assert items[0]["why"] == "Make a new hook variant."


def _made(kind: str, project: str, variant: str | None = None) -> dict[str, Any]:
    return {"source_kind": kind, "source_id": project, "variant_id": variant}


def test_a_finished_output_is_ready_to_post_once_when_nothing_was_posted_or_planned() -> None:
    finished = [
        _made("silent", "p1"),
        _made("hook", "p1", "hook_1"),
        _made("video", "p1"),
        _made("video", "p2"),
        _made("carousel", "p1"),
    ]
    taken = {("video", "p2", "")}
    items = ready_items(finished, taken, TITLES)
    assert [i["source"]["source_kind"] for i in items] == ["video", "carousel", "hook", "silent"]
    assert "different day" in items[-1]["why"]
    assert len({i["id"] for i in items}) == len(items)
    assert (
        ready_items(
            finished,
            {(f["source_kind"], f["source_id"], f["variant_id"] or "") for f in finished},
            TITLES,
        )
        == []
    )


def test_a_series_asks_for_the_first_part_without_a_video_then_the_next_part() -> None:
    series = [
        {
            "product_id": "p1",
            "playlist_name": "Quạt",
            "projects": ["p1", "p1-v2"],
            "project_order": [],
        }
    ]
    [item] = series_items(series, {"p1"}, {"p1"})
    assert item["title"].startswith("Finish Phần 2")
    assert item["link"] == "/studio/p1-v2"
    [item] = series_items(series, {"p1", "p1-v2"}, {"p1", "p1-v2"})
    assert item["title"].startswith("Make Phần 3")
    assert series_items(series, {"p1", "p1-v2"}, {"p1"}) == []


def test_only_top_scoring_collected_products_without_a_video_are_suggested() -> None:
    def product(ref: str | None, score: float) -> dict[str, Any]:
        why = [{"factor": "room", "detail": "2 sales a week per creator", "points": 20.0}]
        return {"product_id": ref, "name": ref, "product_title": ref, "score": score, "why": why}

    items = trend_items(
        [
            product("a", 80),
            product("b", 70),
            product("started", 90),
            product(None, 95),
            product("low", 30),
            product("c", 60),
            product("d", 55),
        ],
        {"started"},
    )
    assert _ids(items) == ["trend:a", "trend:b", "trend:c"]
    assert items[0]["link"] == "/studio/a"


# Cadence and the board


def _board(**given: Any) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "described": [],
        "samples": [],
        "plans": [],
        "finished": [],
        "series": [],
        "trends": [],
        "projects": [],
        "titles": TITLES,
    }
    return build_board(now=NOW, today=TODAY, **{**empty, **given})


def test_cadence_counts_the_last_7_days_and_the_plans_of_the_next_7() -> None:
    posts = [_post(f"a{n}", timedelta(days=n, hours=1)) for n in range(1, 4)]
    posts += [_post("old", timedelta(days=8)), _post("fb", timedelta(days=1), platform="facebook")]
    rows = cadence(posts, [_plan("x", NOW + timedelta(days=1)), _plan("past", _ago(hours=2))], NOW)
    assert rows == [
        {"platform": "tiktok", "posted_7d": 3, "planned_7d": 1, "state": "on_track"},
        {"platform": "facebook", "posted_7d": 1, "planned_7d": 0, "state": "low"},
    ]


def test_a_quiet_week_gets_a_gentle_nudge_and_a_full_week_stops_the_suggestions() -> None:
    finished = [_made("video", "p2")]
    quiet = _board(described=[_post("one", timedelta(days=2))], finished=finished)
    nudge = next(i for i in quiet["items"] if i["kind"] == "cadence")
    assert "1 post in the last 7 days" in nudge["title"]
    assert "Plan 1 more" in nudge["why"]
    assert [i["kind"] for i in quiet["items"] if i["kind"] == "post"] == ["post"]

    full = _board(
        described=[
            _post(f"p{n}", timedelta(days=n, hours=1), source_id=f"x{n}") for n in range(1, 6)
        ],
        finished=finished,
    )
    assert full["cadence"][0]["state"] == "full"
    assert [i["kind"] for i in full["items"] if i["kind"] in ("post", "series", "trend")] == []
    [rest] = [i for i in full["items"] if i["kind"] == "cadence"]
    assert "enough" in rest["title"]


def test_planned_posts_count_toward_the_week_and_leave_the_ready_list() -> None:
    plans = [_plan(f"q{n}", NOW + timedelta(days=n), source_id=f"x{n}") for n in range(1, 4)]
    plans.append(_plan("mine", NOW + timedelta(days=5), source_id="p1"))
    board = _board(plans=plans, finished=[_made("video", "p1"), _made("silent", "p1")])
    assert board["cadence"][0]["planned_7d"] == 4
    ready = [i for i in board["items"] if i["kind"] == "post"]
    assert [i["source"]["source_kind"] for i in ready] == ["silent"]


def test_the_board_lists_what_is_most_urgent_first() -> None:
    board = _board(
        described=[_post("day", timedelta(hours=30))],
        samples=[
            {
                "sample_id": "s",
                "product_id": "p1",
                "product_title": "Quạt",
                "status": "received",
                "post_by": TODAY - timedelta(days=1),
            }
        ],
        plans=[_plan("due", NOW - timedelta(hours=1)), _plan("later", NOW + timedelta(days=3))],
        finished=[_made("video", "p2")],
        series=[
            {"product_id": "p2", "playlist_name": "Mũ", "projects": ["p2"], "project_order": []}
        ],
        trends=[
            {
                "product_id": "t",
                "name": "t",
                "product_title": "T",
                "score": 88,
                "why": [{"factor": "growth", "detail": "+40%", "points": 25}],
            }
        ],
    )
    kinds = [i["kind"] for i in board["items"]]
    assert kinds == ["sample", "planned", "measure", "post", "trend"]
    assert _ids(board["items"]).count("planned:later") == 0
    assert board["items"] == sorted(board["items"], key=lambda item: item["priority"])


# Warnings on a plan


def _fingerprint(kind: str, project: str, variant: str | None, clips: list[str]) -> dict[str, Any]:
    return {
        "output_id": fingerprint_id(kind, project, variant),
        "kind": {"carousel": "photos"}.get(kind, kind),
        "group_id": project,
        "title": TITLES.get(project, ""),
        "clips": clips,
        "voiceover": "quạt mini mát cả ngày",
        "hook": "nóng quá",
        "frames": ["00000000000000ff"],
    }


def test_the_same_output_twice_or_on_two_accounts_is_warned() -> None:
    plan = _plan("new", NOW + timedelta(days=1), platform="facebook")
    codes = [w["code"] for w in plan_warnings(plan, [_post("old", timedelta(days=1))], [], {})]
    assert codes == ["same_output"]
    planned = [_plan("other", NOW + timedelta(days=2))]
    assert [w["code"] for w in plan_warnings(plan, [], planned, {})] == ["same_output"]
    assert plan_warnings(_plan("new", NOW), [], [_plan("new", NOW)], {}) == []


def test_a_sixth_post_in_7_days_breaks_the_cadence() -> None:
    posted = [_post(f"p{n}", timedelta(days=n), source_id=f"x{n}") for n in range(1, 6)]
    assert too_many([p["posted_at"] for p in posted], NOW + timedelta(days=1))
    assert not too_many([p["posted_at"] for p in posted[:4]], NOW + timedelta(days=1))
    assert not too_many([p["posted_at"] for p in posted], NOW + timedelta(days=9))
    plan = _plan("new", NOW + timedelta(hours=1), source_id="p9")
    assert [w["code"] for w in plan_warnings(plan, posted, [], {})] == ["cadence"]
    elsewhere = _plan("new", NOW + timedelta(hours=1), source_id="p9", platform="youtube")
    assert plan_warnings(elsewhere, posted, [], {}) == []


def test_the_silent_version_and_the_main_video_go_out_on_different_days() -> None:
    main = _post("main", timedelta(hours=2))
    silent = _plan("s", NOW + timedelta(hours=6), source_kind="silent")
    assert [w["code"] for w in plan_warnings(silent, [main], [], {})] == ["silent_same_day"]
    later = _plan("s", NOW + timedelta(days=2), source_kind="silent")
    assert plan_warnings(later, [main], [], {}) == []
    video = _plan("v", NOW + timedelta(hours=3))
    assert [w["code"] for w in plan_warnings(video, [], [silent], {})] == ["silent_same_day"]


def test_near_duplicate_outputs_of_a_product_too_close_together_are_warned() -> None:
    fingerprints = {
        f["output_id"]: f
        for f in (
            _fingerprint("video", "p1", None, ["c1", "c2"]),
            _fingerprint("hook", "p1", "hook_1", ["c1", "c2"]),
            _fingerprint("video", "p2", None, ["c1", "c2"]),
            _fingerprint("reply", "p1", "reply_1", ["z"])
            | {"voiceover": "khác", "hook": "", "frames": ["f0f0f0f0f0f0f0f0"]},
        )
    }
    posted = [_post("main", timedelta(days=1))]
    hook = _plan("h", NOW + timedelta(days=1), source_kind="hook", variant_id="hook_1")
    [warning] = plan_warnings(hook, posted, [], fingerprints)
    assert warning["code"] == "too_similar"
    assert "the same as" in warning["message"]
    far = _plan("h", NOW + timedelta(days=5), source_kind="hook", variant_id="hook_1")
    assert plan_warnings(far, posted, [], fingerprints) == []
    reply = _plan("r", NOW + timedelta(days=1), source_kind="reply", variant_id="reply_1")
    assert plan_warnings(reply, posted, [], fingerprints) == []
    other_product = [_post("other", timedelta(days=1), source_id="p2")]
    assert plan_warnings(hook, other_product, [], fingerprints) == []
    assert plan_warnings(hook, posted, [], {}) == []


# API


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


def _client(media: MediaStore, preflight: Any = None) -> TestClient:
    products = product_repository()
    asyncio.run(products.save_brief("111-vabc", "", {"title": "Quạt mini"}, "draft"))
    asyncio.run(dub_repository().create("dub1", "https://www.douyin.com/video/1", "@a", "Quạt"))
    asyncio.run(media.write("videos/111-vabc/video.mp4", b"video"))
    asyncio.run(media.write("videos/111-vabc/silent/video.mp4", b"silent"))
    service = TodayService(
        today_repository(),
        ResultService(result_repository(), media, now=lambda: NOW),
        result_repository(),
        sample_repository(),
        TrendService(trend_repository(), now=lambda: NOW),
        originality_repository(),
        media,
        now=lambda: NOW,
        today=lambda: TODAY,
        preflight=preflight,
    )
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[TodayService]:
        yield service

    app.dependency_overrides[get_today_service] = provide
    return TestClient(app)


@pytest.fixture
def client(media: MediaStore) -> TestClient:
    return _client(media)


def _new(**fields: object) -> dict[str, object]:
    return {
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "planned_at": (NOW + timedelta(days=1)).isoformat(),
        **fields,
    }


def test_the_board_offers_finished_outputs_and_a_plan_takes_one_off_the_list(
    client: TestClient,
) -> None:
    board = client.get(API).json()
    ready = [i for i in board["items"] if i["kind"] == "post"]
    assert [i["source"]["source_kind"] for i in ready] == ["video", "silent"]
    assert board["rules"] == {"weekly_min": 2, "weekly_max": 5, "close_days": 3}
    assert board["cadence"][0]["platform"] == "tiktok"

    planned = client.post(f"{API}/plans", json=_new())
    assert planned.status_code == 201
    assert planned.json()["name"] == "Video “Quạt mini”"
    assert planned.json()["warnings"] == []
    board = client.get(API).json()
    assert [i["source"]["source_kind"] for i in board["items"] if i["kind"] == "post"] == ["silent"]
    assert board["cadence"][0]["planned_7d"] == 1


def test_a_plan_that_repeats_an_output_or_the_main_video_day_is_saved_with_warnings(
    client: TestClient,
) -> None:
    client.post(f"{API}/plans", json=_new())
    again = client.post(f"{API}/plans", json=_new(platform="facebook")).json()
    assert [w["code"] for w in again["warnings"]] == ["same_output"]
    silent = client.post(f"{API}/plans", json=_new(source_kind="silent")).json()
    assert [w["code"] for w in silent["warnings"]] == ["silent_same_day"]
    listed = client.get(f"{API}/plans").json()["items"]
    assert sorted(len(p["warnings"]) for p in listed) == [1, 1, 2]


def test_only_what_was_made_and_a_known_shape_is_planned(client: TestClient) -> None:
    assert client.post(f"{API}/plans", json=_new(source_id="nope")).status_code == 404
    assert client.post(f"{API}/plans", json=_new(source_kind="hook")).status_code == 422
    assert client.post(f"{API}/plans", json=_new(variant_id="hook_1")).status_code == 422
    assert client.post(f"{API}/plans", json=_new(platform="myspace")).status_code == 422
    assert client.post(f"{API}/plans", json=_new(planned_at="tomorrow")).status_code == 422
    assert (
        client.post(f"{API}/plans", json=_new(source_kind="dub", source_id="dub1")).status_code
        == 201
    )


def test_a_due_plan_is_a_reminder_and_done_records_the_post_in_the_ledger(
    client: TestClient,
) -> None:
    plan = client.post(
        f"{API}/plans", json=_new(planned_at=(NOW - timedelta(hours=1)).isoformat())
    ).json()
    reminder = [i for i in client.get(API).json()["items"] if i["kind"] == "planned"]
    assert [i["id"] for i in reminder] == [f"planned:{plan['plan_id']}"]

    url = "https://www.tiktok.com/@me/video/7445566778899001122"
    assert (
        client.post(f"{API}/plans/{plan['plan_id']}/done", json={"post_url": "nope"}).status_code
        == 422
    )
    done = client.post(f"{API}/plans/{plan['plan_id']}/done", json={"post_url": url})
    assert done.status_code == 200
    body = done.json()
    assert body["plan"]["status"] == "done"
    assert body["plan"]["post_id"] == body["post"]["post_id"]
    assert body["post"]["post_url"] == url
    assert body["post"]["posted_at"].startswith("2026-12-07T12:00")
    assert body["post"]["platform_post_id"] == "7445566778899001122"

    board = client.get(API).json()
    assert [i["kind"] for i in board["items"] if i["kind"] == "planned"] == []
    assert board["cadence"][0]["posted_7d"] == 1
    assert [i["source"]["source_kind"] for i in board["items"] if i["kind"] == "post"] == ["silent"]
    assert (
        client.post(f"{API}/plans/{plan['plan_id']}/done", json={"post_url": url}).status_code
        == 409
    )
    assert client.post(f"{API}/plans/{plan['plan_id']}/skip").status_code == 409


def test_a_link_already_in_the_ledger_cannot_close_another_plan(client: TestClient) -> None:
    url = "https://www.tiktok.com/@me/video/7445566778899001122"
    first = client.post(f"{API}/plans", json=_new()).json()
    later = (NOW + timedelta(days=2)).isoformat()
    second = client.post(f"{API}/plans", json=_new(source_kind="silent", planned_at=later)).json()
    assert (
        client.post(f"{API}/plans/{first['plan_id']}/done", json={"post_url": url}).status_code
        == 200
    )
    refused = client.post(f"{API}/plans/{second['plan_id']}/done", json={"post_url": url})
    assert refused.status_code == 409
    assert client.get(f"{API}/plans").json()["items"][1]["status"] == "planned"


def test_a_plan_can_move_be_skipped_or_removed(client: TestClient) -> None:
    plan = client.post(f"{API}/plans", json=_new()).json()
    moved = client.patch(
        f"{API}/plans/{plan['plan_id']}",
        json={"platform": "youtube", "planned_at": (NOW + timedelta(days=3)).isoformat()},
    ).json()
    assert moved["platform"] == "youtube"
    assert moved["planned_at"].startswith("2026-12-10T12:00")
    skipped = client.post(f"{API}/plans/{plan['plan_id']}/skip").json()
    assert skipped["status"] == "skipped"
    assert skipped["warnings"] == []
    assert (
        client.patch(f"{API}/plans/{plan['plan_id']}", json={"platform": "tiktok"}).status_code
        == 409
    )
    board = client.get(API).json()
    assert [i["source"]["source_kind"] for i in board["items"] if i["kind"] == "post"] == [
        "video",
        "silent",
    ]
    assert client.delete(f"{API}/plans/{plan['plan_id']}").json() == {"deleted": True}
    assert client.delete(f"{API}/plans/{plan['plan_id']}").status_code == 404
    assert client.get(f"{API}/plans").json()["items"] == []


# Fix first, day summary, daily target


def _check(status: str, label: str = "Cover chosen", reason: str = "") -> dict[str, Any]:
    return {"id": label, "label": label, "status": status, "reason": reason}


def test_fix_first_counts_problems_and_names_a_failure_before_a_warning() -> None:
    result = {
        "verdict": "Fix first",
        "counts": {"pass": 1, "warn": 1, "fail": 1},
        "checks": [
            _check("pass"),
            _check("warn", "Hashtags", "Only 2"),
            _check("fail", "AI mark in the file", "The file has no AI mark"),
        ],
    }
    assert fix_first(result) == {
        "verdict": "Fix first",
        "fail": 1,
        "warn": 1,
        "first_problem": "AI mark in the file: The file has no AI mark",
    }
    clean = {
        "verdict": "Ready",
        "counts": {"pass": 1, "warn": 0, "fail": 0},
        "checks": [_check("pass")],
    }
    assert fix_first(clean)["first_problem"] is None


def test_only_product_outputs_have_a_preflight() -> None:
    assert preflight_output("video", None) == "video"
    assert preflight_output("carousel", None) == "photos"
    assert preflight_output("silent", None) == "silent"
    assert preflight_output("hook", "hook_2") == "hook_2"
    assert preflight_output("reply", "reply_1") == "reply_1"
    assert preflight_output("dub", None) is None
    assert preflight_output("live", "clip_1") is None


def test_the_day_summary_counts_in_the_vietnam_date() -> None:
    # NOW is 19:00 on 7 Dec in Vietnam; 6 hours later is 01:00 on the 8th there
    plans = [
        _plan("later", NOW + timedelta(hours=2)),
        _plan("tomorrow", NOW + timedelta(hours=6)),
        _plan("missed", NOW - timedelta(hours=3)),
        _plan("skipped", NOW - timedelta(hours=3), "skipped"),
    ]
    # 18 hours ago is 01:00 on the 7th in Vietnam, 20 hours ago is the 6th
    posts = [_post("today", timedelta(hours=18)), _post("yesterday", timedelta(hours=20))]
    assert day_summary(plans, posts, NOW, TODAY) == {"posted": 1, "planned": 1, "missed": 1}


def test_busy_days_warn_above_the_target_per_account() -> None:
    plans = [
        _plan("a", NOW + timedelta(hours=1), account_id="a1"),
        _plan("b", NOW + timedelta(hours=2), account_id="a1"),
        _plan("c", NOW + timedelta(hours=2), account_id="a2"),
        _plan("old", NOW - timedelta(days=2), account_id="a1"),
        _plan("old2", NOW - timedelta(days=2), account_id="a1"),
    ]
    names = {"a1": "@shop_a", "a2": "@shop_b"}
    assert busy_days(plans, [], TODAY, 1, names) == [
        {"date": "2026-12-07", "name": "@shop_a (TikTok)", "count": 2}
    ]
    assert busy_days(plans, [], TODAY, 2, names) == []
    posted = [_post("p", timedelta(hours=1), account_id="a2")]
    assert [b["count"] for b in busy_days(plans, posted, TODAY, 1, names)] == [2, 2]


def test_the_daily_target_defaults_to_one_and_is_kept_between_1_and_5(client: TestClient) -> None:
    assert client.get(API).json()["daily"] == {"target": 1, "min": 1, "max": 5, "busy": []}
    assert client.put(f"{API}/target", json={"posts_per_day": 3}).json() == {"posts_per_day": 3}
    assert client.get(API).json()["daily"]["target"] == 3
    assert client.put(f"{API}/target", json={"posts_per_day": 0}).status_code == 422
    assert client.put(f"{API}/target", json={"posts_per_day": 6}).status_code == 422
    assert client.get(API).json()["daily"]["target"] == 3


def test_the_board_hints_at_a_busy_day_and_summarizes_today(client: TestClient) -> None:
    client.post(f"{API}/plans", json=_new(planned_at=(NOW + timedelta(hours=1)).isoformat()))
    client.post(
        f"{API}/plans",
        json=_new(source_kind="silent", planned_at=(NOW + timedelta(hours=2)).isoformat()),
    )
    board = client.get(API).json()
    assert board["summary"] == {"posted": 0, "planned": 2, "missed": 0}
    assert board["daily"]["busy"] == [{"date": "2026-12-07", "name": "TikTok", "count": 2}]
    client.put(f"{API}/target", json={"posts_per_day": 2})
    assert client.get(API).json()["daily"]["busy"] == []


def test_ready_items_carry_the_fix_first_badge_of_the_stored_checks(media: MediaStore) -> None:
    calls: list[tuple[str, str]] = []

    async def preflight(project: str, output: str, stored: Any) -> dict[str, Any] | None:
        calls.append((project, output))
        if output == "silent":
            return None
        return {
            "verdict": "Fix first",
            "counts": {"pass": 3, "warn": 1, "fail": 2},
            "checks": [_check("warn", "Hashtags", "Only 2"), _check("fail", "Cover", "No cover")],
        }

    items = _client(media, preflight).get(API).json()["items"]
    by_kind = {i["source"]["source_kind"]: i for i in items if i["kind"] == "post"}
    assert by_kind["video"]["preflight"] == {
        "verdict": "Fix first",
        "fail": 2,
        "warn": 1,
        "first_problem": "Cover: No cover",
    }
    assert "preflight" not in by_kind["silent"]
    assert sorted(calls) == [("111-vabc", "silent"), ("111-vabc", "video")]


def test_a_plan_can_change_its_account_and_only_to_one_that_exists_on_its_platform(
    client: TestClient,
) -> None:
    for account_id, platform in (("t1", "tiktok"), ("f1", "facebook")):
        values = {"account_id": account_id, "label": f"@{account_id}", "platform": platform}
        asyncio.run(result_repository().create_account({**values, "niche": ""}))
    plan = client.post(f"{API}/plans", json=_new(account_id="t1")).json()
    url = f"{API}/plans/{plan['plan_id']}"
    assert client.patch(url, json={"account_id": "nope"}).status_code == 404
    assert client.patch(url, json={"account_id": "f1"}).status_code == 422
    assert client.patch(url, json={"platform": "facebook"}).status_code == 422
    moved = client.patch(url, json={"platform": "facebook", "account_id": "f1"}).json()
    assert (moved["platform"], moved["account_label"]) == ("facebook", "@f1")
    assert client.patch(url, json={"account_id": ""}).json()["account_id"] is None
    assert client.patch(url, json={"platform": "myspace"}).status_code == 422
