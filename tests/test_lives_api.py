"""LIVE clips from upload to a package ready to post, and the ledger that follows."""

import asyncio
import io
import os
import shutil
import subprocess
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import (
    live_repository,
    product_repository,
    result_repository,
    runtime_container,
)
from tests.test_live_clips import MENTION, TALK, _lines

from ai_content.domains.marketing.products.clips import video_seconds
from ai_content.domains.marketing.products.dubbing import Segment
from ai_content.domains.marketing.products.live_cut import picture_size
from ai_content.domains.marketing.products.lives import LiveService, remove_stale_uploads
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService
from ai_content.entrypoints.api import lives as lives_api
from ai_content.entrypoints.api.dependencies import get_live_service, get_result_service
from ai_content.entrypoints.api.lives import router
from ai_content.entrypoints.api.results import router as results_router

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
UPLOAD = "/api/v1/lives/upload?title=Live%20toi&own_live=confirmed"
MP4 = {"content-type": "video/mp4"}
SECONDS = 32
DETAIL = {
    "product_id": "p1",
    "title": "Kem Chống Nắng Anessa SPF50 nữ",
    "price": {"sale": "199000", "original": "250000"},
}
SAID_BAD = "Kem chống nắng Anessa tốt nhất cho mọi người nhé."


async def _transcriber(audio: Path, model_dir: Path, total: float):
    assert audio.suffix == ".wav" and audio.is_file()  # the sound is extracted first
    return "vi", [
        *_lines(0.0, [MENTION, TALK, SAID_BAD, MENTION, TALK, TALK]),
        Segment(28.0, 31.0, "Hẹn gặp lại các bạn nhé."),
    ]


@pytest.fixture
def service() -> LiveService:
    asyncio.run(product_repository().upsert_detail(DETAIL))
    return LiveService(
        live_repository(),
        product_repository(),
        transcriber=_transcriber,
        flagged_words=("tốt nhất",),
    )


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list:
    """Background steps are recorded, not started, so a test runs them when it wants."""
    steps: list = []

    async def record(open_scope, live_id, step) -> None:
        steps.append((live_id, step))

    monkeypatch.setattr(lives_api, "_background", record)
    return steps


@pytest.fixture
def client(
    tmp_path: Path, service: LiveService, started: list, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[LiveService]:
        yield service

    app.dependency_overrides[get_live_service] = provide
    return TestClient(app)


@pytest.fixture
def recording(tmp_path: Path) -> bytes:
    path = tmp_path / "live.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=180x320:d={SECONDS}:r=10",
         "-f", "lavfi", "-i", f"sine=frequency=500:duration={SECONDS}", "-shortest",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip
    return path.read_bytes()


def test_a_recording_is_kept_only_when_it_is_the_users_own_live(client: TestClient) -> None:
    refused = client.put(UPLOAD.replace("&own_live=confirmed", ""), content=b"x", headers=MP4)
    assert refused.status_code == 422 and "your own LIVE" in refused.json()["detail"]
    wrong = client.put(UPLOAD, content=b"x", headers={"content-type": "text/plain"})
    assert wrong.status_code == 415
    assert client.put(UPLOAD, content=b"", headers=MP4).status_code == 422


def test_a_file_over_the_size_limit_is_refused_and_leaves_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(lives_api, "MAX_BYTES", 3)
    assert client.put(UPLOAD, content=b"abcd", headers=MP4).status_code == 413
    assert not list((tmp_path / "media" / "lives").glob("incoming-*"))
    assert client.get("/api/v1/lives").json() == []


@needs_ffmpeg
def test_a_recording_that_is_too_long_or_has_no_sound_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, recording: bytes, tmp_path: Path
) -> None:
    monkeypatch.setattr("ai_content.domains.marketing.products.lives.MAX_SECONDS", 10)
    too_long = client.put(UPLOAD, content=recording, headers=MP4)
    assert too_long.status_code == 422 and "between" in too_long.json()["detail"]
    monkeypatch.setattr("ai_content.domains.marketing.products.lives.MAX_SECONDS", 3 * 3600)
    silent = tmp_path / "silent.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=160x90:d={SECONDS}:r=5",
         "-pix_fmt", "yuv420p", str(silent)],
        check=True,
    )  # fmt: skip
    mute = client.put(UPLOAD, content=silent.read_bytes(), headers=MP4)
    assert mute.status_code == 422 and "no sound" in mute.json()["detail"]
    assert client.get("/api/v1/lives").json() == []


def test_unknown_recordings_are_not_found(client: TestClient) -> None:
    assert client.get("/api/v1/lives/nope").status_code == 404
    assert client.post("/api/v1/lives/nope/analyze").status_code == 404
    assert client.delete("/api/v1/lives/nope").status_code == 404


def test_only_one_of_two_simultaneous_requests_claims_a_recording() -> None:
    async def race() -> list[bool]:
        repository = live_repository()
        await repository.create("race1", "Live", 100)
        return await asyncio.gather(*(repository.claim("race1", "Starting") for _ in range(5)))

    assert sorted(asyncio.run(race())) == [False] * 4 + [True]


def test_a_stale_partial_upload_is_removed_at_startup(tmp_path: Path) -> None:
    lives = tmp_path / "lives"
    lives.mkdir()
    old, fresh, kept = lives / "incoming-old", lives / "incoming-new", lives / "abc" / "source.mp4"
    kept.parent.mkdir()
    for path in (old, fresh, kept):
        path.write_bytes(b"x")
    two_days_ago = old.stat().st_mtime - 2 * 24 * 3600
    os.utime(old, (two_days_ago, two_days_ago))
    os.utime(kept, (two_days_ago, two_days_ago))
    assert remove_stale_uploads(tmp_path) == 1
    assert not old.exists() and fresh.exists() and kept.exists()
    assert remove_stale_uploads(tmp_path / "missing") == 0


@needs_ffmpeg
def test_a_live_goes_from_upload_to_a_clip_package_ready_to_post(
    client: TestClient, service: LiveService, started: list, tmp_path: Path, recording: bytes
) -> None:
    created = client.put(UPLOAD, content=recording, headers=MP4).json()
    live_id = created["live_id"]
    assert created["status"] == "uploaded" and created["title"] == "Live toi"
    assert created["seconds"] == SECONDS and created["transcribed"] is False
    assert client.get(f"/api/v1/lives/{live_id}/source").status_code == 200
    cut_body = {"candidate_ids": ["x"]}
    assert client.post(f"/api/v1/lives/{live_id}/cut", json=cut_body).status_code == 409
    assert (
        client.post(f"/api/v1/lives/{live_id}/candidates", json={"start": 1, "end": 20}).status_code
        == 409
    )

    assert client.post(f"/api/v1/lives/{live_id}/analyze").json()["status"] == "running"
    assert client.post(f"/api/v1/lives/{live_id}/analyze").status_code == 409
    assert client.delete(f"/api/v1/lives/{live_id}").status_code == 409
    media = tmp_path / "media"
    asyncio.run(started.pop()[1](service))

    found = client.get(f"/api/v1/lives/{live_id}").json()
    assert found["status"] == "ready" and found["transcribed"] and found["language"] == "vi"
    (candidate,) = found["candidates"]
    assert candidate["product_id"] == "p1" and candidate["source"] == "auto"
    assert candidate["mentions"] >= 2 and "Anessa" in candidate["text"]
    assert 20 <= candidate["seconds"] <= 60
    assert not (media / "lives" / live_id / "audio.wav").exists()

    manual = client.post(
        f"/api/v1/lives/{live_id}/candidates", json={"start": 25, "end": 31.5, "product_id": "p1"}
    ).json()
    added = [c for c in manual["candidates"] if c["source"] == "manual"]
    assert added[0]["id"] == "m1" and "Hẹn gặp lại" in added[0]["text"]
    for wrong in (
        {"start": 1, "end": 3},
        {"start": 20, "end": 90},
        {"start": 1, "end": 20, "product_id": "no"},
    ):
        assert client.post(f"/api/v1/lives/{live_id}/candidates", json=wrong).status_code == 422
    assert (
        client.post(f"/api/v1/lives/{live_id}/cut", json={"candidate_ids": ["nope"]}).status_code
        == 422
    )

    options = {"candidate_ids": [candidate["id"], "m1"], "price": True}
    assert client.post(f"/api/v1/lives/{live_id}/cut", json=options).json()["status"] == "running"
    asyncio.run(started.pop()[1](service))
    done = client.get(f"/api/v1/lives/{live_id}").json()
    assert done["status"] == "ready" and [c["n"] for c in done["clips"]] == [1, 2]
    first, second = done["clips"]
    assert first["product_id"] == "p1" and first["flagged"] == ["tốt nhất"]
    assert first["hashtags"][0] == "#quangcao" and first["options"]["ad_label"] is True
    assert first["caption"].splitlines()[0] == "Kem Chống Nắng Anessa SPF50 nữ"
    assert first["checklist"][0].startswith("Sửa trước khi đăng")
    assert all("Nội dung do AI tạo" not in step for step in first["checklist"])
    folder = media / "lives" / live_id / "clip_1"
    assert asyncio.run(picture_size(folder / "clip.mp4")) == (1080, 1920)
    assert asyncio.run(video_seconds(folder / "clip.mp4")) == pytest.approx(
        first["seconds"], abs=0.4
    )
    assert (folder / "cover.jpg").exists() and not (folder / "live_price.png").exists()
    assert second["seconds"] == 7 or second["seconds"] == 6

    # cutting the same stretch again replaces its clip instead of adding one
    client.post(f"/api/v1/lives/{live_id}/cut", json={"candidate_ids": [candidate["id"]]})
    asyncio.run(started.pop()[1](service))
    again = client.get(f"/api/v1/lives/{live_id}").json()["clips"]
    assert [c["n"] for c in again] == [1, 2] and again[0]["options"]["price"] is False

    assert client.get(f"/api/v1/lives/{live_id}/clips/1/video").status_code == 200
    assert (
        "attachment"
        in client.get(f"/api/v1/lives/{live_id}/clips/1/video?download=true").headers[
            "content-disposition"
        ]
    )
    assert client.get(f"/api/v1/lives/{live_id}/clips/1/cover").status_code == 200
    assert client.get(f"/api/v1/lives/{live_id}/clips/9/video").status_code == 404
    assert client.get(f"/api/v1/lives/{live_id}/clips/9/package").status_code == 404

    check = client.get(f"/api/v1/lives/{live_id}/clips/1/originality").json()
    assert check["level"] in ("different", "near", "duplicate")
    package = client.get(f"/api/v1/lives/{live_id}/clips/1/package")
    assert package.status_code == 200 and package.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert sorted(archive.namelist()) == [
            "caption.txt",
            "checklist.txt",
            "cover.jpg",
            "video.mp4",
        ]
        assert "#quangcao" in archive.read("caption.txt").decode()
        checklist = archive.read("checklist.txt").decode()
        assert "Kiểm tra trùng lặp" in checklist and "[ ] Sửa trước khi đăng" in checklist

    assert client.delete(f"/api/v1/lives/{live_id}").json() == {"deleted": True}
    assert not (media / "lives" / live_id).exists()


@pytest.fixture
def ledger() -> TestClient:
    asyncio.run(live_repository().create("live1", "Live", 100))
    results = ResultService(result_repository(), MediaStore(Path("unused")))
    app = FastAPI()
    app.include_router(results_router)

    async def provide() -> AsyncIterator[ResultService]:
        yield results

    app.dependency_overrides[get_result_service] = provide
    return TestClient(app)


def _post(**changes) -> dict:
    return {
        "source_kind": "live",
        "source_id": "live1",
        "variant_id": "clip_2",
        "platform": "tiktok",
        "post_url": "https://www.tiktok.com/@me/video/7300000000000000001",
        "posted_at": datetime(2026, 12, 1, 20, tzinfo=UTC).isoformat(),
        **changes,
    }


def test_a_live_clip_can_be_posted_to_the_results_ledger(ledger: TestClient) -> None:
    saved = ledger.post("/api/v1/results/posts", json=_post())
    assert saved.status_code == 201
    body = saved.json()
    assert (body["source_kind"], body["variant_id"]) == ("live", "clip_2")
    assert body["video_format"] == body["selling_angle"] == ""


def test_a_live_post_needs_its_clip_and_an_existing_recording(ledger: TestClient) -> None:
    assert ledger.post("/api/v1/results/posts", json=_post(variant_id=None)).status_code == 422
    assert ledger.post("/api/v1/results/posts", json=_post(variant_id="hook_1")).status_code == 422
    assert ledger.post("/api/v1/results/posts", json=_post(source_id="nope")).status_code == 404
