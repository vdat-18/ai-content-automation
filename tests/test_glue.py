"""LIVE clips in the posting calendar, the calendar file and the reminders of the Today board."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import (
    live_repository,
    originality_repository,
    result_repository,
    runtime_container,
    sample_repository,
    today_repository,
    trend_repository,
)

from ai_content.domains.marketing.products.calendar_export import build_ics, escape, fold
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.reminders import due_reminders
from ai_content.domains.marketing.products.results import ResultService
from ai_content.domains.marketing.products.today import fingerprint_id, output_name, source_link
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.entrypoints.api.dependencies import get_today_service
from ai_content.entrypoints.api.today import router

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
TODAY = date(2026, 12, 8)
API = "/api/v1/today"


# The calendar file


def test_text_values_are_escaped() -> None:
    assert escape("a, b; c\\d\ne") == "a\\, b\\; c\\\\d\\ne"


def test_long_lines_fold_at_75_octets_without_cutting_a_character() -> None:
    line = "SUMMARY:" + "Quạt mini " * 20
    folded = fold(line)
    pieces = folded.split("\r\n ")
    assert len(pieces) > 1
    assert all(len(piece.encode()) <= 75 for piece in pieces)
    assert all(len(piece.encode()) <= 74 for piece in pieces[1:])
    assert "".join(pieces) == line
    assert fold("short") == "short"


def _described(**fields: Any) -> dict[str, Any]:
    return {
        "plan_id": "abc123",
        "name": "Video “Quạt mini, bản 2”",
        "platform_name": "TikTok",
        "account_label": "Shop A",
        "planned_at": datetime(2026, 12, 9, 19, 30, tzinfo=UTC),
        "status": "planned",
        **fields,
    }


def test_the_calendar_file_holds_one_event_per_open_plan_with_an_alarm() -> None:
    plans = [_described(), _described(plan_id="done1", status="done")]
    text = build_ics(plans, NOW, "https://tool.example/today")
    assert text.startswith("BEGIN:VCALENDAR\r\n")
    assert text.endswith("END:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == 1
    unfolded = text.replace("\r\n ", "")
    assert "UID:abc123@ai-content-automation" in unfolded
    assert "DTSTART:20261209T193000Z" in unfolded
    assert "DTSTAMP:20261208T120000Z" in unfolded
    assert "TRIGGER:-PT30M" in unfolded
    assert "Quạt mini\\, bản 2" in unfolded
    assert "on Shop A (TikTok)" in unfolded
    assert "https://tool.example/today" in unfolded
    assert "does not post for you" in unfolded
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_a_plan_without_an_account_names_only_the_platform() -> None:
    text = build_ics([_described(account_label=None)], NOW, "http://x/today")
    assert "on TikTok" in text.replace("\r\n ", "")


def test_a_plan_at_the_edge_of_the_calendar_range_is_skipped_not_fatal() -> None:
    plans = [
        _described(plan_id="late", planned_at=datetime.max.replace(tzinfo=UTC)),
        _described(plan_id="early", planned_at=datetime.min.replace(tzinfo=timezone(timedelta(hours=7)))),
        _described(plan_id="fine"),
    ]
    text = build_ics(plans, NOW, "http://x/today")
    assert text.count("BEGIN:VEVENT") == 1
    assert "UID:fine@" in text


# Reminders


def _post(age: timedelta, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": "p",
        "source_kind": "video",
        "source_id": "v1",
        "variant_id": None,
        "platform": "tiktok",
        "posted_at": NOW - age,
        "snapshots": [],
        **fields,
    }


def _plan(at: datetime, **fields: Any) -> dict[str, Any]:
    return {"plan_id": "x", "planned_at": at, "status": "planned", **fields}


def _reminders(**given: Any) -> list[str]:
    values: dict[str, Any] = {"described": [], "plans": [], "samples": [], "titles": {}}
    found = due_reminders(now=NOW, today=TODAY, **{**values, **given})
    return [r["kind"] for r in found]


def test_nothing_is_due_on_a_quiet_day() -> None:
    assert _reminders() == []


def test_a_post_due_for_measurement_is_reminded() -> None:
    assert _reminders(described=[_post(timedelta(hours=30))]) == ["measure_due"]


def test_a_plan_within_the_hour_or_overdue_is_reminded_but_not_a_later_one() -> None:
    assert _reminders(plans=[_plan(NOW + timedelta(minutes=50))]) == ["plan_due"]
    assert _reminders(plans=[_plan(NOW - timedelta(days=1))]) == ["plan_due"]
    assert _reminders(plans=[_plan(NOW + timedelta(hours=3))]) == []
    assert _reminders(plans=[_plan(NOW - timedelta(days=1), status="done")]) == []


def test_a_sample_deadline_within_2_days_is_reminded() -> None:
    def sample(days: int, status: str = "received") -> dict[str, Any]:
        return {
            "status": status,
            "post_by": TODAY + timedelta(days=days),
            "product_id": "1",
            "product_title": "Quạt",
        }

    assert _reminders(samples=[sample(2)]) == ["sample_deadline"]
    assert _reminders(samples=[sample(-1)]) == ["sample_deadline"]
    assert _reminders(samples=[sample(3)]) == []
    assert _reminders(samples=[sample(1, "posted")]) == []


# LIVE clips in the calendar


def test_a_live_clip_is_named_linked_and_fingerprinted() -> None:
    assert fingerprint_id("live", "lv1", "clip_2") == "live:lv1/clip_2"
    assert output_name("live", "lv1", "clip_2", {"lv1": "Buổi tối"}) == "LIVE clip 2 of “Buổi tối”"
    assert source_link("live", "lv1") == "/live/lv1"


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


def _service(media: MediaStore, notifications: Any = None) -> TodayService:
    return TodayService(
        today_repository(),
        ResultService(result_repository(), media, now=lambda: NOW),
        result_repository(),
        sample_repository(),
        TrendService(trend_repository(), now=lambda: NOW),
        originality_repository(),
        media,
        now=lambda: NOW,
        today=lambda: TODAY,
        notifications=notifications,
    )


@pytest.fixture
def live_client(media: MediaStore) -> TestClient:
    async def cut() -> None:
        lives = live_repository()
        await lives.create("lv1", "Buổi tối", 3600)
        await lives.update(
            "lv1", clips=[{"n": 1, "candidate_id": "c1"}, {"n": 2, "candidate_id": "c2"}]
        )

    asyncio.run(cut())
    service = _service(media)
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[TodayService]:
        yield service

    app.dependency_overrides[get_today_service] = provide
    return TestClient(app)


def _live_plan(**fields: object) -> dict[str, object]:
    return {
        "source_kind": "live",
        "source_id": "lv1",
        "variant_id": "clip_1",
        "platform": "tiktok",
        "planned_at": (NOW + timedelta(days=1)).isoformat(),
        **fields,
    }


def test_cut_live_clips_are_ready_to_post_until_planned(live_client: TestClient) -> None:
    ready = [i for i in live_client.get(API).json()["items"] if i["kind"] == "post"]
    assert [i["source"]["variant_id"] for i in ready] == ["clip_1", "clip_2"]
    assert ready[0]["title"] == "Post LIVE clip 1 of “Buổi tối”"
    assert ready[0]["link"] == "/live/lv1"

    planned = live_client.post(f"{API}/plans", json=_live_plan())
    assert planned.status_code == 201
    assert planned.json()["name"] == "LIVE clip 1 of “Buổi tối”"
    assert planned.json()["link"] == "/live/lv1"
    after = [i for i in live_client.get(API).json()["items"] if i["kind"] == "post"]
    assert [i["source"]["variant_id"] for i in after] == ["clip_2"]


def test_a_live_clip_plan_needs_a_clip_id_and_a_real_recording(live_client: TestClient) -> None:
    assert live_client.post(f"{API}/plans", json=_live_plan(variant_id=None)).status_code == 422
    assert live_client.post(f"{API}/plans", json=_live_plan(variant_id="hook_1")).status_code == 422
    assert live_client.post(f"{API}/plans", json=_live_plan(source_id="nope")).status_code == 404


def test_planning_the_same_live_clip_twice_is_warned(live_client: TestClient) -> None:
    live_client.post(f"{API}/plans", json=_live_plan())
    again = live_client.post(f"{API}/plans", json=_live_plan(platform="facebook")).json()
    assert [w["code"] for w in again["warnings"]] == ["same_output"]


def test_the_calendar_file_is_served_for_the_open_plans(live_client: TestClient) -> None:
    live_client.post(f"{API}/plans", json=_live_plan())
    skipped = live_client.post(f"{API}/plans", json=_live_plan(variant_id="clip_2")).json()
    live_client.post(f"{API}/plans/{skipped['plan_id']}/skip")
    response = live_client.get(f"{API}/plans.ics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert "attachment" in response.headers["content-disposition"]
    assert response.text.count("BEGIN:VEVENT") == 1
    assert "LIVE clip 1" in response.text
    assert "/today" in response.text


# The reminders are saved once a day


def test_reminders_are_saved_once_per_kind_per_day(media: MediaStore) -> None:
    notifications = runtime_container().notification_repository
    service = _service(media, notifications)

    async def run() -> list[Any]:
        await today_repository().create_plan(
            {
                "plan_id": "late",
                "source_kind": "video",
                "source_id": "v1",
                "platform": "tiktok",
                "planned_at": NOW - timedelta(hours=2),
                "status": "planned",
            }
        )
        for _ in range(3):
            await service.board()
        first = await notifications.list(scope_type="workspace", scope_id="today")
        tomorrow = TodayService(
            today_repository(),
            ResultService(result_repository(), media, now=lambda: NOW),
            result_repository(),
            sample_repository(),
            TrendService(trend_repository(), now=lambda: NOW),
            originality_repository(),
            media,
            now=lambda: NOW + timedelta(days=1),
            today=lambda: TODAY + timedelta(days=1),
            notifications=notifications,
        )
        await tomorrow.board()
        return [first, await notifications.list(scope_type="workspace", scope_id="today")]

    first, later = asyncio.run(run())
    assert [n.kind for n in first] == ["plan_due"]
    assert first[0].notification_id == "today-plan_due-2026-12-08"
    assert first[0].action_path == "/today"
    assert sorted(n.notification_id for n in later) == [
        "today-plan_due-2026-12-08",
        "today-plan_due-2026-12-09",
    ]
