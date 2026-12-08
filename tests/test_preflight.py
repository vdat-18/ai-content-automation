import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import dub_repository, product_repository, runtime_container

from ai_content.domains.marketing.products.dubs import DubService
from ai_content.domains.marketing.products.preflight import (
    Context,
    _originality,
    checklist_line,
    dub_checks,
    product_checks,
    summarize,
)
from ai_content.domains.marketing.products.service import ProductCatalogService
from ai_content.entrypoints.api import dubs as dubs_api
from ai_content.entrypoints.api import products as products_api
from ai_content.entrypoints.api.dependencies import get_dub_service, get_product_catalog_service

PRODUCT_ID = "77"
WORDS = ("tốt nhất", "100%", "cam kết")
PACKAGE: dict[str, Any] = {
    "search_keyword": "kem chống nắng cho da dầu",
    "captions": ["Kem chống nắng cho da dầu thấm nhanh. Thử xem."],
    "hashtags": ["#quangcao", "#kemchongnang", "#dadau"],
    "cover_text": "Kem chống nắng cho da dầu",
    "pinned_comment": "Kem chống nắng cho da dầu: link ở giỏ hàng",
}
BUILT = {
    "disclosure": {"ai_mark": True, "ad_label": True},
    "music_track": {"title": "Calm", "licence": "CC0"},
    "voice": None,
}
GOOD = {"level": "different", "verdict": "Khác biệt", "fixes": []}


def _context(**changes: Any) -> Context:
    base: dict[str, Any] = {
        "kind": "video",
        "package": dict(PACKAGE),
        "built": dict(BUILT),
        "first_line": "Da dầu đi nắng là bết cả ngày",
        "first_text": "Kem chống nắng cho da dầu?",
        "has_cover": True,
        "originality": GOOD,
        "flagged_words": WORDS,
    }
    return Context(**{**base, **changes})


def _by_id(context: Context) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in product_checks(context)}


def _status(context: Context) -> dict[str, str]:
    return {name: c["status"] for name, c in _by_id(context).items()}


def test_a_complete_video_is_ready() -> None:
    result = summarize(product_checks(_context()))
    assert result["verdict"] == "Ready" and result["counts"]["pass"] == len(result["checks"])
    assert result["counts"]["warn"] == result["counts"]["fail"] == 0
    assert checklist_line(result).startswith("Kiểm tra trước khi đăng: Sẵn sàng đăng (")


def test_the_search_phrase_must_be_set_and_repeated() -> None:
    assert _status(_context(package={**PACKAGE, "search_keyword": ""}))["keyword"] == "fail"
    status = _status(_context(first_line="Da dầu bết", first_text="Hỏi nhanh"))
    assert status["keyword_shot"] == "warn" and status["keyword_captions"] == "pass"
    package = {
        **PACKAGE,
        "captions": ["Thử ngay. Kem chống nắng cho da dầu"],
        "cover_text": "Một",
        "pinned_comment": "Link ở giỏ",
    }
    status = _status(_context(package=package))
    assert status["keyword_captions"] == status["keyword_cover"] == "warn"
    assert status["keyword_pinned"] == "warn" and status["keyword_shot"] == "pass"
    where = _by_id(_context(first_text="", first_line=""))["keyword_shot"]
    assert where["fix_step"] == "idea" and where["fix_where"]


def test_a_missing_package_fails_the_text_checks() -> None:
    status = _status(_context(package=None))
    assert status["keyword"] == status["hashtags"] == "fail"


def test_a_hook_is_warned_above_four_seconds() -> None:
    assert _status(_context())["hook_length"] == "pass"
    long_line = " ".join(["từ"] * 15)  # 15 words at 3.5 a second
    assert _status(_context(first_line=long_line))["hook_length"] == "warn"
    heard = {"voice": {"speech_seconds": {"1": 2.5, "0": 5.2}}}
    measured = _by_id(_context(built={**BUILT, **heard}))["hook_length"]
    assert measured["status"] == "warn" and "5.2" in measured["reason"]  # shot 0, as heard


def test_the_first_shot_needs_text_and_no_promised_effect() -> None:
    assert _status(_context(first_text=" "))["first_text"] == "warn"
    assert _status(_context())["promised_effect"] == "pass"
    for line in ("Trắng da sau 3 ngày", "Hết mụn nhanh", "Đảm bảo hiệu quả", "Cam kết hoàn tiền"):
        assert _status(_context(first_line=line))["promised_effect"] == "warn", line


def test_hashtags_need_the_ad_tag_and_three_to_five() -> None:
    assert (
        _status(_context(package={**PACKAGE, "hashtags": ["#a", "#b", "#c"]}))["hashtags"] == "fail"
    )
    assert (
        _status(_context(package={**PACKAGE, "hashtags": ["#quangcao", "#a"]}))["hashtags"]
        == "warn"
    )
    six = ["#quangcao", *(f"#t{i}" for i in range(5))]
    assert _status(_context(package={**PACKAGE, "hashtags": six}))["hashtags"] == "warn"
    assert (
        _status(_context(package={**PACKAGE, "hashtags": ["#QuangCao", "#a", "#b"]}))["hashtags"]
        == "pass"
    )


def test_banned_words_fail_the_post() -> None:
    found = [{"where": "caption 1", "words": ["tốt nhất"]}]
    check = _by_id(_context(flagged_found=found))["banned_words"]
    assert check["status"] == "fail" and "caption 1 (tốt nhất)" in check["reason"]


def test_a_cover_is_picked_or_a_picture_exists() -> None:
    variants = {"variants": [{"id": "hook"}], "picked": None}
    assert _status(_context(covers=variants))["cover"] == "warn"
    assert _status(_context(covers={**variants, "picked": "hook"}))["cover"] == "pass"
    assert _status(_context())["cover"] == "pass"
    assert _status(_context(has_cover=False))["cover"] == "fail"


def test_the_ai_mark_is_read_from_the_built_file() -> None:
    assert _status(_context(built={**BUILT, "disclosure": {"ai_mark": False}}))["ai_mark"] == "fail"
    assert (
        _status(_context(built={**BUILT, "disclosure": {"ai_mark": True, "ad_label": False}}))[
            "ai_mark"
        ]
        == "warn"
    )
    assert _status(_context(built={"music_track": None}))["ai_mark"] == "warn"  # an older video


def test_the_music_licence_must_be_known() -> None:
    assert _status(_context())["music"] == "pass"
    assert _status(_context(built={**BUILT, "music_track": None}))["music"] == "pass"
    unknown = {"music_track": {"title": "X", "licence": "unknown"}}
    assert _status(_context(built={**BUILT, **unknown}))["music"] == "warn"


def test_the_originality_verdict_sets_the_status() -> None:
    near = {"level": "near", "verdict": "Gần giống video X (70%)", "fixes": ["Đổi câu mở đầu"]}
    duplicate = {"level": "duplicate", "verdict": "Trùng với X (95%)", "fixes": []}
    assert _status(_context(originality=near))["originality"] == "warn"
    assert _status(_context(originality=duplicate))["originality"] == "fail"
    assert _status(_context(originality=None))["originality"] == "warn"


def test_the_screen_shows_the_english_verdict_of_the_originality_check() -> None:
    near = {
        "level": "near",
        "verdict": "Gần giống video X (70%)",
        "fixes": ["Đổi câu mở đầu"],
        "en": {"verdict": "Close to video X (70%)", "fixes": ["Change the opening line"]},
    }
    check = _originality(near)
    assert (check["reason"], check["fix_where"]) == (
        "Close to video X (70%)",
        "Change the opening line",
    )


def test_a_series_needs_its_playlist() -> None:
    assert "series" not in _status(_context())
    series = {"enabled": True, "playlist_name": "Kem"}
    assert _status(_context(series=series))["series"] == "warn"
    package = {**PACKAGE, "playlist": "Kem"}
    assert _status(_context(series=series, package=package))["series"] == "pass"


def test_only_the_checks_that_apply_to_each_kind_run() -> None:
    silent = _status(_context(kind="silent", first_line="", first_text="Da dầu?", built={**BUILT}))
    assert "hook_length" not in silent and "first_text" in silent and "music" in silent
    reply = _status(_context(kind="reply", package=None))
    assert set(reply) == {"banned_words", "cover", "ai_mark", "music", "originality"}
    photos = _status(_context(kind="photos", built={}))
    assert "hook_length" not in photos and "ai_mark" not in photos and "keyword" in photos
    assert "first_text" not in photos and "music" not in photos


def test_the_verdict_counts_follow_the_worst_check() -> None:
    assert summarize(product_checks(_context(has_cover=False)))["verdict"] == "Fix first"
    warned = summarize(
        product_checks(_context(first_text="", first_line=PACKAGE["search_keyword"]))
    )
    assert warned["verdict"] == "Ready with warnings" and warned["counts"]["warn"] == 1
    assert "Cần xem: Text on screen in shot 1" in checklist_line(warned)


def _dub(**changes: Any) -> dict[str, Any]:
    credit = "Nguồn: @linh (Douyin)"
    package = {
        "captions": [f"Xin chào\n\n{credit}"],
        "hashtags": ["#quangcao", "#a", "#b"],
        "credit": credit,
        "disclosure": {"ai_mark": True, "ad_label": True},
        "too_fast_pieces": [],
    }
    return {
        "package": package,
        "segments": [{"vi": "Xin chào các bạn"}],
        "own_seconds": 4,
        **changes,
    }


def _dub_status(record: dict[str, Any], found: list[Any] | None = None) -> dict[str, str]:
    result = dub_checks(record, found or [], GOOD, True)
    return {c["id"]: c["status"] for c in result}


def test_a_dub_with_its_own_part_and_a_credit_is_ready() -> None:
    statuses = _dub_status(_dub())
    assert set(statuses.values()) == {"pass"}
    assert set(statuses) >= {"rights", "credit", "own_part", "transcript", "banned_words"}


def test_a_dub_is_checked_for_credit_own_part_words_and_transcript() -> None:
    assert _dub_status(_dub(own_seconds=0))["own_part"] == "fail"
    assert _dub_status(_dub(segments=[]))["transcript"] == "fail"
    nameless = _dub()
    nameless["package"]["captions"] = ["Xin chào"]
    assert _dub_status(nameless)["credit"] == "fail"
    assert (
        _dub_status(_dub(), [{"where": "line 1", "words": ["tốt nhất"]}])["banned_words"] == "fail"
    )
    slow = _dub()
    slow["package"]["too_fast_pieces"] = [2]
    assert _dub_status(slow)["pace"] == "warn"


# The endpoints


def _provider(service: Any) -> Any:
    async def provide() -> AsyncIterator[Any]:
        yield service

    return provide


def _app(**services: Any) -> TestClient:
    app = FastAPI()
    app.include_router(products_api.router)
    app.include_router(dubs_api.router)
    app.state.postgres_runtime = runtime_container()
    dependencies = {"product": get_product_catalog_service, "dub": get_dub_service}
    for name, service in services.items():
        app.dependency_overrides[dependencies[name]] = _provider(service)
    return TestClient(app)


async def _product(media: Path, package: dict[str, Any] | None) -> ProductCatalogService:
    repository = product_repository()
    await repository.upsert_detail(
        {"product_id": PRODUCT_ID, "title": "Kem", "price": {"sale": "159000"}, "images": ["u"]}
    )
    shots = [{"voiceover": "Da dầu đi nắng", "on_screen_text": "Kem chống nắng cho da dầu?"}]
    brief: dict[str, Any] = {"title": "Kem", "shots": shots}
    if package:
        brief["post_package"] = package
    await repository.save_brief(PRODUCT_ID, "idea", brief, "approved")
    folder = media / "videos" / PRODUCT_ID
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "video.mp4").write_bytes(b"x")
    (folder / "cover.jpg").write_bytes(b"x")
    (folder / "video.json").write_text(json.dumps(BUILT))
    return ProductCatalogService(repository, flagged_words=WORDS)


def test_the_product_preflight_endpoint_gives_checks_counts_and_a_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    service = asyncio.run(
        _product(tmp_path / "media", {**PACKAGE, "pinned_comment": "100% tốt nhất"})
    )
    client = _app(product=service)
    base = f"/api/v1/products/{PRODUCT_ID}/preflight"

    found = client.get(base)
    assert found.status_code == 200, found.text
    body = found.json()
    assert body["verdict"] == "Fix first" and body["counts"]["fail"] >= 1
    by_id = {c["id"]: c for c in body["checks"]}
    assert (
        by_id["banned_words"]["status"] == "fail"
        and "pinned comment" in by_id["banned_words"]["reason"]
    )
    assert by_id["originality"]["status"] == "warn"  # no fingerprint is stored yet
    assert sum(body["counts"].values()) == len(body["checks"])
    assert client.get(f"{base}?output=hook_1").status_code == 404
    assert client.get(f"{base}?output=photos").status_code == 404
    assert client.get(f"{base}?output=other").status_code == 422
    assert client.get("/api/v1/products/nope/preflight").status_code == 404


def test_a_hook_variant_is_checked_with_its_own_opening_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    media = tmp_path / "media"
    service = asyncio.run(_product(media, PACKAGE))
    hook = media / "videos" / PRODUCT_ID / "hook_1"
    hook.mkdir()
    (hook / "video.mp4").write_bytes(b"x")
    (hook / "cover.jpg").write_bytes(b"x")
    line = "Cam kết trắng da sau ba ngày"
    (hook / "video.json").write_text(json.dumps({**BUILT, "hook": line}))
    client = _app(product=service)

    body = client.get(f"/api/v1/products/{PRODUCT_ID}/preflight?output=hook_1").json()
    by_id = {c["id"]: c for c in body["checks"]}
    assert by_id["promised_effect"]["status"] == "warn"
    assert by_id["banned_words"]["status"] == "fail" and "hook" in by_id["banned_words"]["reason"]


async def _dub_service(media: Path) -> tuple[DubService, str]:
    repository = dub_repository()
    service = DubService(repository, flagged_words=WORDS)
    dub_id = uuid.uuid4().hex[:12]
    await repository.create(dub_id, "https://douyin.com/video/1", "@linh", "Áo")
    record = _dub()
    await repository.update(
        dub_id, status="ready", package=record["package"], segments=record["segments"],
        own_seconds=4,
    )  # fmt: skip
    folder = media / "dubs" / dub_id
    folder.mkdir(parents=True)
    (folder / "cover.jpg").write_bytes(b"x")
    return service, dub_id


def test_the_dub_preflight_endpoint_checks_the_dubbed_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    service, dub_id = asyncio.run(_dub_service(tmp_path / "media"))
    client = _app(dub=service)

    body = client.get(f"/api/v1/dubs/{dub_id}/preflight").json()
    by_id = {c["id"]: c for c in body["checks"]}
    assert by_id["credit"]["status"] == "pass" and by_id["own_part"]["status"] == "pass"
    assert by_id["originality"]["status"] == "warn" and body["verdict"] == "Ready with warnings"
    assert client.get("/api/v1/dubs/nope/preflight").status_code == 404

    asyncio.run(service._repository.update(dub_id, own_seconds=0))
    assert client.get(f"/api/v1/dubs/{dub_id}/preflight").json()["verdict"] == "Fix first"
