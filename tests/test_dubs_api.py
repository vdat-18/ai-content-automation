import asyncio
import io
import shutil
import subprocess
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import dub_repository, runtime_container, usage_repository
from tests.test_dubbing import _Client, _timer, _Tone, _video

from ai_content.domains.marketing.products import dubs as dubs_module
from ai_content.domains.marketing.products.clips import video_seconds
from ai_content.domains.marketing.products.disclosure import load_flagged_words
from ai_content.domains.marketing.products.dubbing import DubModel, Segment
from ai_content.domains.marketing.products.dubs import DubService
from ai_content.domains.marketing.products.word_timing import Timing
from ai_content.entrypoints.api import dubs as dubs_api
from ai_content.entrypoints.api.dependencies import get_dub_service
from ai_content.entrypoints.api.dubs import router
from ai_content.platform.ai_usage import AIUsageTracker

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
SOURCE = "https://www.douyin.com/video/7300000000000000000"
UPLOAD = f"/api/v1/dubs/upload?source_url={SOURCE}&creator=%40linh&title=Ao&rights=confirmed"
MP4 = {"content-type": "video/mp4"}
WORDS = load_flagged_words(Path(__file__).parents[1] / "config" / "flagged_words.json")


async def _transcriber(video: Path, model_dir: Path, total: float):
    return "zh", [Segment(0.5, 2.0, "你好"), Segment(3.0, 5.0, "买")]


class _Speaker(_Tone):
    pass


@pytest.fixture(autouse=True)
def _no_speech_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Word times come from a fake timer, so no test downloads the speech model."""

    async def heard(audio: Path, text: str, model_dir: Path) -> Timing:
        return await _timer(audio, text)

    monkeypatch.setattr(dubs_module, "word_starts", heard)


@pytest.fixture
def service() -> DubService:
    model = DubModel(_Client(["Xin chào các bạn", "Mua ngay đi"]))
    ledger = usage_repository()
    return DubService(
        dub_repository(),
        model,
        _Speaker(),  # type: ignore[arg-type]
        usage=AIUsageTracker(ledger),
        transcriber=_transcriber,
        ledger=ledger,
        flagged_words=WORDS,
    )


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list:
    """Background steps are recorded, not started, so a test runs them when it wants."""
    steps: list = []

    async def record(open_scope, dub_id, step) -> None:
        steps.append((dub_id, step))

    monkeypatch.setattr(dubs_api, "_background", record)
    return steps


@pytest.fixture
def client(
    tmp_path: Path, service: DubService, started: list, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[DubService]:
        yield service

    app.dependency_overrides[get_dub_service] = provide
    return TestClient(app)


def _silent_video(path: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=360x640:d=4:r=24",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip


@pytest.fixture
def video_bytes(tmp_path: Path) -> bytes:
    path = tmp_path / "clip.mp4"
    _video(path)
    return path.read_bytes()


def test_a_video_is_kept_only_with_the_right_to_reuse_it(client: TestClient) -> None:
    refused = client.put(UPLOAD.replace("&rights=confirmed", ""), content=b"x", headers=MP4)
    assert refused.status_code == 422 and "right" in refused.json()["detail"]
    assert (
        client.put(UPLOAD, content=b"x", headers={"content-type": "text/plain"}).status_code == 415
    )
    assert client.put(UPLOAD, content=b"", headers=MP4).status_code == 422
    assert (
        client.put("/api/v1/dubs/upload?rights=confirmed", content=b"x", headers=MP4).status_code
        == 422
    )


def test_a_source_that_is_not_a_web_address_is_refused(client: TestClient) -> None:
    url = "/api/v1/dubs/upload?source_url=file:///etc/passwd&rights=confirmed"
    response = client.put(url, content=b"x", headers=MP4)
    assert response.status_code == 422 and "web address" in response.json()["detail"]


def test_a_file_over_the_limit_is_refused(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(dubs_api, "MAX_SOURCE_BYTES", 3)
    assert client.put(UPLOAD, content=b"abcd", headers=MP4).status_code == 413


@needs_ffmpeg
def test_a_video_longer_than_the_limit_is_refused(
    client: TestClient, monkeypatch, video_bytes
) -> None:
    monkeypatch.setattr("ai_content.domains.marketing.products.dubs.MAX_SECONDS", 3)
    response = client.put(UPLOAD, content=video_bytes, headers=MP4)
    assert response.status_code == 409 and "between 1 and 3" in response.json()["detail"]
    assert client.get("/api/v1/dubs").json() == []


def test_unknown_dubs_are_not_found(client: TestClient) -> None:
    assert client.get("/api/v1/dubs/nope").status_code == 404
    assert client.post("/api/v1/dubs/nope/translate").status_code == 404
    assert client.delete("/api/v1/dubs/nope").status_code == 404


@needs_ffmpeg
def test_a_video_goes_from_upload_to_a_package_ready_to_post(
    client: TestClient, service: DubService, started: list, tmp_path: Path, video_bytes: bytes
) -> None:
    created = client.put(UPLOAD, content=video_bytes, headers=MP4).json()
    dub_id = created["dub_id"]
    assert created["status"] == "uploaded" and created["creator"] == "@linh"
    assert client.get(f"/api/v1/dubs/{dub_id}/source").status_code == 200
    assert client.post(f"/api/v1/dubs/{dub_id}/dub", json={}).status_code == 409  # not translated

    running = client.post(f"/api/v1/dubs/{dub_id}/translate").json()
    assert running["status"] == "running"
    assert client.post(f"/api/v1/dubs/{dub_id}/translate").status_code == 409
    assert client.delete(f"/api/v1/dubs/{dub_id}").status_code == 409
    media = tmp_path / "media"
    asyncio.run(started.pop()[1](service))

    translated = client.get(f"/api/v1/dubs/{dub_id}").json()
    assert translated["status"] == "translated" and translated["source_language"] == "zh"
    assert [p["vi"] for p in translated["segments"]] == ["Xin chào các bạn", "Mua ngay đi"]

    edited = client.put(
        f"/api/v1/dubs/{dub_id}/lines",
        json={"lines": [{"index": 1, "text": " Mua  liền, TỐT NHẤT luôn "}]},
    ).json()
    assert edited["segments"][1]["vi"] == "Mua liền, TỐT NHẤT luôn"
    assert [p["flags"] for p in edited["segments"]] == [[], ["tốt nhất"]]
    bad = client.put(f"/api/v1/dubs/{dub_id}/lines", json={"lines": [{"index": 9, "text": "x"}]})
    assert bad.status_code == 409

    assert (
        client.post(
            f"/api/v1/dubs/{dub_id}/dub", json={"captions": False, "original": True}
        ).json()["status"]
        == "running"
    )
    asyncio.run(started.pop()[1](service))
    ready = client.get(f"/api/v1/dubs/{dub_id}").json()
    assert ready["status"] == "ready"
    assert ready["package"]["credit"] == "Nguồn: @linh"
    assert all(SOURCE in caption for caption in ready["package"]["captions"])
    assert ready["package"]["hashtags"] == ["#quangcao", "#a"]
    assert ready["package"]["flagged_pieces"] == [2]
    assert ready["package"]["disclosure"] == {"ai_mark": True, "ad_label": True}
    assert "tốt nhất" in ready["package"]["checklist"][0]
    usage = client.get(f"/api/v1/dubs/{dub_id}/usage").json()
    assert usage["calls"] == {"translate": 1, "voice": 2, "post": 1}
    assert (media / "dubs" / dub_id / "dub.mp4").exists()
    assert not (media / "dubs" / dub_id / "voice.wav").exists()

    assert client.get(f"/api/v1/dubs/{dub_id}/video").status_code == 200
    for download in ("video?download=true", "package"):
        refused = client.get(f"/api/v1/dubs/{dub_id}/{download}")
        assert refused.status_code == 409 and "own part" in refused.json()["detail"]
    assert client.get(f"/api/v1/dubs/{dub_id}/originality").status_code == 404

    silent = tmp_path / "silent.mp4"
    _silent_video(silent)
    no_sound = client.put(f"/api/v1/dubs/{dub_id}/own", content=silent.read_bytes(), headers=MP4)
    assert no_sound.status_code == 422 and "sound" in no_sound.json()["detail"]
    own = tmp_path / "own.mp4"
    _video(own, seconds=4)
    with_own = client.put(f"/api/v1/dubs/{dub_id}/own", content=own.read_bytes(), headers=MP4)
    assert with_own.status_code == 200 and with_own.json()["own_seconds"] == 4
    final = media / "dubs" / dub_id / "final.mp4"
    assert asyncio.run(video_seconds(final)) == pytest.approx(
        4 + asyncio.run(video_seconds(media / "dubs" / dub_id / "dub.mp4")), abs=0.3
    )

    assert client.get(f"/api/v1/dubs/{dub_id}/video?download=true").status_code == 200
    final.unlink()  # dubbing again puts the own part first again
    client.post(f"/api/v1/dubs/{dub_id}/dub", json={"ad_label": False, "music": False})
    asyncio.run(started.pop()[1](service))
    again = client.get(f"/api/v1/dubs/{dub_id}").json()
    assert again["status"] == "ready" and final.exists()
    assert again["package"]["hashtags"] == ["#a"]
    assert client.get(f"/api/v1/dubs/{dub_id}/cover").headers["content-type"] == "image/jpeg"
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"/api/v1/dubs/{dub_id}/package").content))
    assert sorted(archive.namelist()) == [
        "caption.txt",
        "checklist.txt",
        "cover.jpg",
        "source.txt",
        "subtitles.srt",
        "transcript.txt",
        "video.mp4",
    ]
    srt = archive.read("subtitles.srt").decode()
    assert srt.startswith("1\n00:00:04,500 --> 00:00:06,000\n")  # 4 s own part + 0.5 s
    assert "Xin chào các bạn" in srt and "Mua liền, TỐT NHẤT luôn" in srt
    transcript = archive.read("transcript.txt").decode()
    assert "Việt: Mua liền, TỐT NHẤT luôn\nCẢNH BÁO từ cấm: tốt nhất" in transcript
    for name, kind in (("subtitles.srt", "x-subrip"), ("transcript.txt", "text/plain")):
        download = client.get(f"/api/v1/dubs/{dub_id}/{name}")
        assert download.status_code == 200 and kind in download.headers["content-type"]
        assert download.content == archive.read(name)
    assert client.get("/api/v1/dubs/nope/subtitles.srt").status_code == 404
    assert archive.read("checklist.txt").decode().startswith("[ ] ")
    assert "[ ] Kiểm tra trùng lặp: khác biệt" in archive.read("checklist.txt").decode()
    assert "[ ] Kiểm tra trước khi đăng:" in archive.read("checklist.txt").decode()
    checked = client.get(f"/api/v1/dubs/{dub_id}/originality").json()
    assert (checked["level"], checked["compared"]) == ("different", 0)
    assert SOURCE in archive.read("source.txt").decode()

    assert client.delete(f"/api/v1/dubs/{dub_id}").json() == {"deleted": True}
    assert client.get(f"/api/v1/dubs/{dub_id}").status_code == 404
    assert not (media / "dubs" / dub_id).exists()


@needs_ffmpeg
def test_a_step_that_stops_marks_the_dub_failed(
    client: TestClient, service: DubService, tmp_path: Path, video_bytes: bytes, monkeypatch
) -> None:
    monkeypatch.undo()  # run the real background wrapper
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    dub_id = client.put(UPLOAD, content=video_bytes, headers=MP4).json()["dub_id"]
    # no AI model: translating cannot start
    broken = DubService(dub_repository(), None, None, transcriber=_transcriber)

    class Scope:
        async def __aenter__(self) -> DubService:
            return broken

        async def __aexit__(self, *error) -> None:
            return None

    asyncio.run(
        dubs_api._background(Scope, dub_id, lambda s: s.translate(dub_id, tmp_path / "media"))
    )
    record = client.get(f"/api/v1/dubs/{dub_id}").json()
    assert record["status"] == "failed" and "not configured" in record["message"]


def test_unfinished_runs_are_failed_when_the_server_starts() -> None:
    repository = dub_repository()

    async def run() -> tuple[str, str]:
        await repository.create("d1", SOURCE, "", "")
        await repository.update("d1", status="running")
        await repository.interrupt_runs()
        record = await repository.get("d1")
        assert record is not None
        return record["status"], record["message"]

    status, message = asyncio.run(run())
    assert status == "failed" and message


def test_the_source_is_never_changed_through_the_repository() -> None:
    repository = dub_repository()

    async def run() -> None:
        await repository.create("d2", SOURCE, "", "")
        with pytest.raises(ValueError):
            await repository.update("d2", source_url="https://elsewhere.example/x")

    asyncio.run(run())


def test_ffprobe_is_needed_to_keep_a_video(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    response = client.put(UPLOAD, content=b"x", headers=MP4)
    assert response.status_code == 409 and "ffmpeg" in response.json()["detail"]


@needs_ffmpeg
def test_only_the_asked_part_of_a_long_video_is_kept(
    client: TestClient, video_bytes: bytes
) -> None:
    part = client.put(f"{UPLOAD}&start=1&end=4", content=video_bytes, headers=MP4)
    assert part.status_code == 200 and part.json()["seconds"] == 3
    wrong = client.put(f"{UPLOAD}&start=5&end=2", content=video_bytes, headers=MP4)
    assert wrong.status_code == 422 and "inside" in wrong.json()["detail"]
    past = client.put(f"{UPLOAD}&start=2&end=60", content=video_bytes, headers=MP4)
    assert past.status_code == 422
    assert len(client.get("/api/v1/dubs").json()) == 1


@needs_ffmpeg
def test_a_video_can_be_translated_and_dubbed_without_stopping(
    client: TestClient, service: DubService, started: list, video_bytes: bytes
) -> None:
    dub_id = client.put(UPLOAD, content=video_bytes, headers=MP4).json()["dub_id"]
    client.post(f"/api/v1/dubs/{dub_id}/translate", json={"then_dub": True, "music": False})
    asyncio.run(started.pop()[1](service))
    assert client.get(f"/api/v1/dubs/{dub_id}").json()["status"] == "ready"


def test_a_video_waits_while_another_one_is_worked_on(service: DubService) -> None:
    repository = dub_repository()
    ran: list[str] = []

    class Scope:
        async def __aenter__(self) -> DubService:
            return service

        async def __aexit__(self, *error) -> None:
            return None

    async def step(_: DubService) -> None:
        ran.append("second")

    async def run() -> str:
        await repository.create("w1", SOURCE, "", "")
        await dubs_api._lane.acquire()  # the first video is being worked on
        task = asyncio.create_task(dubs_api._background(Scope, "w1", step))
        await asyncio.sleep(0.2)
        record = await repository.get("w1")
        assert record is not None and not ran
        dubs_api._lane.release()
        await task
        return record["message"]

    assert asyncio.run(run()) == "Waiting for the video before it"
    assert ran == ["second"]
