import asyncio
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import product_repository, runtime_container, sample_repository

from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.samples import SampleService, deadline_state
from ai_content.entrypoints.api.dependencies import get_sample_service
from ai_content.entrypoints.api.samples import router
from ai_content.platform.notifications import PostgresNotificationRepository

TODAY = date(2026, 12, 7)
API = "/api/v1/samples"


@pytest.fixture
def media(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path)


@pytest.fixture
def notifications() -> PostgresNotificationRepository:
    return runtime_container().notification_repository


@pytest.fixture
def client(media: MediaStore, notifications: PostgresNotificationRepository) -> TestClient:
    products = product_repository()
    asyncio.run(
        products.upsert_listing(
            [{"product_id": "111", "title": "Áo thun"}, {"product_id": "222", "title": "Mũ"}]
        )
    )
    asyncio.run(products.save_brief("111-vabc", "", {"title": "Video 1"}, "draft"))
    asyncio.run(products.save_brief("1110", "", {"title": "Another product"}, "draft"))
    service = SampleService(sample_repository(), notifications, media, today=lambda: TODAY)
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[SampleService]:
        yield service

    app.dependency_overrides[get_sample_service] = provide
    return TestClient(app)


def _sample(**fields: object) -> dict[str, object]:
    return {"status": "received", "post_by": date(2026, 12, 10), **fields}


def test_a_sample_in_hand_is_due_soon_three_days_before_its_deadline_then_overdue() -> None:
    assert deadline_state(_sample(post_by=date(2026, 12, 11)), TODAY) is None
    assert deadline_state(_sample(post_by=date(2026, 12, 10)), TODAY) == "due_soon"
    assert deadline_state(_sample(post_by=TODAY), TODAY) == "due_soon"
    assert deadline_state(_sample(post_by=date(2026, 12, 6)), TODAY) == "overdue"
    assert deadline_state(_sample(status="posted"), TODAY) is None
    assert deadline_state(_sample(status="requested"), TODAY) is None
    assert deadline_state(_sample(post_by=None), TODAY) is None


def test_a_received_sample_must_be_posted_within_14_days_unless_another_date_is_given(
    client: TestClient,
) -> None:
    requested = client.post(API, json={"product_id": "111", "requested_on": "2026-11-20"})
    assert requested.status_code == 201
    assert requested.json() | {"sample_id": ""} == requested.json() | {
        "sample_id": "",
        "product_title": "Áo thun",
        "status": "requested",
        "collaboration": "open",
        "post_by": None,
        "deadline": None,
        "projects": ["111-vabc"],
        "finished_videos": [],
    }
    sample_id = requested.json()["sample_id"]

    received = client.patch(f"{API}/{sample_id}", json={"received_on": "2026-11-25"}).json()
    assert received["status"] == "received"
    assert received["post_by"] == "2026-12-09"
    assert (received["days_left"], received["deadline"]) == (2, "due_soon")

    moved = client.patch(f"{API}/{sample_id}", json={"post_by": "2026-12-20"}).json()
    assert (moved["post_by"], moved["deadline"]) == ("2026-12-20", None)
    redelivered = client.patch(f"{API}/{sample_id}", json={"received_on": "2026-11-30"}).json()
    assert redelivered["post_by"] == "2026-12-14"

    own = client.post(
        API,
        json={
            "product_id": "222",
            "requested_on": "2026-11-01",
            "received_on": "2026-11-05",
            "post_by": "2026-11-30",
            "collaboration": "target",
            "commission_rate": 18.5,
        },
    ).json()
    assert (own["post_by"], own["deadline"], own["commission_rate"]) == (
        "2026-11-30",
        "overdue",
        18.5,
    )


def test_posting_the_video_closes_the_deadline_and_keeps_the_day(client: TestClient) -> None:
    sample_id = client.post(
        API, json={"product_id": "111", "requested_on": "2026-11-20", "received_on": "2026-11-21"}
    ).json()["sample_id"]
    posted = client.patch(f"{API}/{sample_id}", json={"status": "posted"})
    assert posted.status_code == 200, posted.text
    posted = posted.json()
    assert (posted["posted_on"], posted["deadline"]) == ("2026-12-07", None)


def test_the_list_is_sorted_by_deadline_and_says_which_videos_are_finished(
    client: TestClient, media: MediaStore
) -> None:
    asyncio.run(media.write("videos/111-vabc/video.mp4", b"mp4"))
    for body in (
        {"product_id": "222", "requested_on": "2026-11-01"},
        {"product_id": "111", "requested_on": "2026-11-20", "received_on": "2026-11-30"},
        {"product_id": "222", "requested_on": "2026-11-02", "received_on": "2026-11-10"},
    ):
        assert client.post(API, json=body).status_code == 201

    listed = client.get(API).json()
    assert listed["default_post_days"] == 14
    items = listed["items"]
    assert [item["post_by"] for item in items] == ["2026-11-24", "2026-12-14", None]
    assert [item["deadline"] for item in items] == ["overdue", None, None]
    assert items[1]["finished_videos"] == ["111-vabc"]
    assert items[0]["finished_videos"] == []


def test_a_due_sample_leaves_one_notification_however_often_the_list_is_read(
    client: TestClient, notifications: PostgresNotificationRepository
) -> None:
    client.post(
        API, json={"product_id": "111", "requested_on": "2026-11-20", "received_on": "2026-11-23"}
    )
    client.get(API)
    client.get(API)
    left = asyncio.run(notifications.list(scope_type="product", scope_id="111"))
    assert [(item.kind, item.action_path) for item in left] == [("sample_due_soon", "/samples")]
    assert "2026-12-07" in left[0].detail


def test_only_a_captured_product_and_a_known_shape_are_accepted(client: TestClient) -> None:
    assert (
        client.post(API, json={"product_id": "999", "requested_on": "2026-11-20"}).status_code
        == 404
    )
    assert client.post(API, json={"product_id": "111"}).status_code == 422
    for wrong in ({"collaboration": "vip"}, {"commission_rate": 120}, {"status": "lost"}):
        body = {"product_id": "111", "requested_on": "2026-11-20", **wrong}
        assert client.post(API, json=body).status_code == 422
    sample_id = client.post(API, json={"product_id": "111", "requested_on": "2026-11-20"}).json()[
        "sample_id"
    ]
    assert client.patch(f"{API}/{sample_id}", json={"status": None}).status_code == 422
    assert client.patch(f"{API}/missing", json={"note": "x"}).status_code == 404


def test_a_sample_can_be_removed(client: TestClient) -> None:
    sample_id = client.post(API, json={"product_id": "111", "requested_on": "2026-11-20"}).json()[
        "sample_id"
    ]
    assert client.delete(f"{API}/{sample_id}").json() == {"deleted": True}
    assert client.delete(f"{API}/{sample_id}").status_code == 404
    assert client.get(API).json()["items"] == []
