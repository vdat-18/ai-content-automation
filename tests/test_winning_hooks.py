import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import product_repository, result_repository

from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService
from ai_content.domains.marketing.products.winning_hooks import (
    hook_hint,
    hook_lists,
    product_ids,
    winning_patterns,
)
from ai_content.entrypoints.api.dependencies import get_result_service
from ai_content.entrypoints.api.results import router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


def _post(n: int, ratio: float | None, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": f"p{n}",
        "source_kind": "video",
        "source_id": f"{100 + n}-vabc",
        "ratio": ratio,
        "hook_text": "",
        "hook_type": "",
        "video_format": "",
        **fields,
    }


def test_winning_hooks_are_ranked_by_ratio_and_weak_ones_listed_to_avoid() -> None:
    posts = [
        _post(1, 2.0, hook_text="A", hook_type="shock", video_format="review"),
        _post(2, 3.5, hook_text="B", hook_type="question", video_format="hands_on"),
        _post(3, 1.0, hook_text="Middle"),  # neither a win nor weak
        _post(4, 0.2, hook_text="Weak"),
        _post(5, 0.4, hook_text="Weaker still"),
        _post(6, 9.0, hook_text="   "),  # no hook text
        _post(7, None, hook_text="No numbers yet"),
    ]
    lists = hook_lists(posts, {"101": "Quạt mini"}, 0.5)
    assert [h["text"] for h in lists["wins"]] == ["B", "A"]
    assert lists["wins"][1] == {
        "text": "A",
        "hook_type": "shock",
        "format": "review",
        "ratio": 2.0,
        "product_title": "Quạt mini",
    }
    assert [h["text"] for h in lists["avoid"]] == ["Weak", "Weaker still"]
    assert lists["wins"][0]["product_title"] is None


def test_the_same_hook_text_is_listed_once_with_its_best_ratio() -> None:
    posts = [_post(1, 2.0, hook_text="Nóng quá?"), _post(2, 4.0, hook_text=" nóng quá? ")]
    wins = hook_lists(posts, {}, 0.5)["wins"]
    assert [(h["text"], h["ratio"]) for h in wins] == [("nóng quá?", 4.0)]


def test_the_ratio_bound_is_inclusive_for_wins_and_exclusive_for_weak() -> None:
    posts = [_post(1, 1.5, hook_text="Win"), _post(2, 0.5, hook_text="Edge")]
    lists = hook_lists(posts, {}, 0.5)
    assert [h["text"] for h in lists["wins"]] == ["Win"]
    assert lists["avoid"] == []


def test_dubs_and_live_clips_have_no_product() -> None:
    posts = [
        _post(1, 2.0, source_id="111-vabc"),
        _post(2, 2.0, source_kind="dub", source_id="dub1"),
        _post(3, 2.0, source_kind="live", source_id="live1"),
        _post(4, 2.0, source_id="111-vxyz"),
    ]
    assert product_ids(posts) == ["111"]


def test_the_hint_names_the_top_three_patterns_never_a_hook_text() -> None:
    posts = [
        _post(1, 2.0, hook_text="Secret words", hook_type="shock", video_format="review"),
        _post(2, 4.0, hook_text="Other words", hook_type="question", video_format="hands_on"),
        _post(3, 3.0, hook_text="More", hook_type="story", video_format="tutorial"),
        _post(4, 1.6, hook_text="Least", hook_type="bold_claim"),
        _post(5, 1.0, hook_type="pain_point"),  # not a win
    ]
    assert [p[:2] for p in winning_patterns(posts)] == [
        ("question", "hands_on"),
        ("story", "tutorial"),
        ("shock", "review"),
    ]
    hint = hook_hint(posts)
    assert "Question" in hint and "Hands using the product" in hint and "4x" in hint
    assert "Bold claim" not in hint and "Pain point" not in hint
    assert "Secret words" not in hint and "Other words" not in hint


def test_a_pattern_may_name_only_a_hook_type_or_only_a_format() -> None:
    posts = [_post(1, 2.0, video_format="unboxing"), _post(2, 3.0, hook_type="shock")]
    hint = hook_hint(posts)
    assert "hook type Shock (3x" in hint and "video format Unboxing (2x" in hint


def test_there_is_no_hint_until_a_post_wins() -> None:
    assert hook_hint([]) == ""
    assert hook_hint([_post(1, 1.4, hook_type="shock"), _post(2, None, hook_type="shock")]) == ""
    assert hook_hint([_post(1, 3.0)]) == ""  # a win with no known pattern


def _stored(n: int, hook: str, views: int, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": f"p{n}",
        "source_kind": "video",
        "source_id": "111-vabc",
        "platform": "tiktok",
        "post_url": f"https://www.tiktok.com/@me/video/{n}",
        "posted_at": NOW - timedelta(days=5),
        "hook_text": hook,
        "selling_angle": "",
        "search_keyword": "",
        "video_format": "hands_on",
        "hook_type": "question",
        **fields,
    }


def test_the_hooks_endpoint_lists_wins_and_hooks_to_avoid_with_the_product_title(
    tmp_path: Path,
) -> None:
    results = result_repository()
    asyncio.run(product_repository().upsert_listing([{"product_id": "111", "title": "Quạt mini"}]))
    views = [1000, 1000, 1000, 3000, 200]
    hooks = ["", "", "", "Nóng quá?", "Mua ngay"]
    for n, (hook, count) in enumerate(zip(hooks, views, strict=True)):
        asyncio.run(results.create_post(_stored(n, hook, count)))
        shot = {
            "snapshot_id": f"s{n}",
            "post_id": f"p{n}",
            "captured_at": NOW - timedelta(days=4),
            "source": "form",
            "views": count,
        }
        asyncio.run(results.add_snapshots([shot]))
    service = ResultService(results, MediaStore(tmp_path), now=lambda: NOW)
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[ResultService]:
        yield service

    app.dependency_overrides[get_result_service] = provide
    body = TestClient(app).get("/api/v1/results/hooks").json()
    assert body["wins"] == [
        {
            "text": "Nóng quá?",
            "hook_type": "question",
            "format": "hands_on",
            "ratio": 3.0,
            "product_title": "Quạt mini",
        }
    ]
    assert [(h["text"], h["ratio"]) for h in body["avoid"]] == [("Mua ngay", 0.2)]
    assert body["rules"] == {"win_ratio": 1.5, "low_ratio": 0.5}


async def test_the_brief_writer_gets_the_winning_patterns_after_the_approved_rules(
    tmp_path,
) -> None:
    from test_product_briefs import PRODUCT_ID, _make_reference_live, _service

    seen: list[str] = []

    class _Writer:
        async def write(self, product, user_idea, shot_count=1, rules="", **_other):
            seen.append(rules)
            return {"title": "Brief", "shots": [{"role": "hook", "keyframe_prompt": "x"}]}

    async def hint() -> str:
        return "- hint line"

    service = await _service(tmp_path, _Writer())
    await service._repository.select_product(PRODUCT_ID, "áo thun")
    await _make_reference_live(service)
    await service.create_brief(PRODUCT_ID, video_seconds=15, person_photos=[b"face"])
    service._winning_hint = hint
    await service.create_brief(PRODUCT_ID, video_seconds=15, person_photos=[b"face"])
    assert seen == ["", "- hint line"]
