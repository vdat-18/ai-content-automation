import json
import shutil
import subprocess
from pathlib import Path

import pytest
from tests.pgstore import product_repository

from ai_content.domains.marketing.products import service as service_module
from ai_content.domains.marketing.products.hooks import usable_hooks
from ai_content.domains.marketing.products.service import (
    KeyframeUnavailable,
    ProductCatalogService,
    video_folder,
)
from ai_content.domains.marketing.products.word_timing import Timing

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
PRODUCT_ID = "42"
OPENING = "Áo này mặc mát lắm"
FACTS = {"title": "Áo", "price_vnd": "99000", "sold_count": 3200}


def _hook(text: str, angle: str = "question") -> dict[str, str]:
    return {"angle": angle, "text": text}


def test_only_short_new_hooks_without_flagged_words_or_invented_numbers_are_kept() -> None:
    kept = usable_hooks(
        [
            _hook(" Áo  mát không? "),
            _hook("Một hai ba bốn năm sáu bảy tám chín mười mười một"),  # 11 words
            _hook("Áo tốt nhất mùa hè"),
            _hook("Giảm 50% hôm nay"),  # not in the product data
            _hook("Chỉ 99.000 đồng thôi", "pain_benefit"),
            _hook("áo này MẶC mát lắm"),  # the current opening
            _hook("Áo mát không?"),  # said already
        ],
        FACTS,
        ("tốt nhất",),
        OPENING,
    )
    assert kept == [_hook("Áo mát không?"), _hook("Chỉ 99.000 đồng thôi", "pain_benefit")]
    lines = ["Áo mát quá", "Mặc là mê", "Đi nắng thoải mái", "Hết nóng rồi", "Mát cả ngày"]
    many = usable_hooks([_hook(line) for line in lines], {}, (), OPENING)
    assert [h["text"] for h in many] == lines[:3]


def test_a_hook_variant_keeps_its_files_in_its_own_folder() -> None:
    assert video_folder(PRODUCT_ID) == "videos/42"
    assert video_folder(PRODUCT_ID, "hook_2") == "videos/42/hook_2"


class _Writer:
    model = "writer"

    def __init__(self, hooks) -> None:
        self.hooks = hooks
        self.asked: list[str] = []

    async def write(self, product, brief, opening, rules=""):
        self.asked.append(opening)
        return self.hooks


async def _service(writer, delivery: str = "") -> ProductCatalogService:
    repository = product_repository()
    await repository.upsert_detail(
        {"product_id": PRODUCT_ID, "title": "Áo", "price": {"sale": "99000"}, "images": ["u"]}
    )
    shot = {"voiceover": OPENING, "on_screen_text": "Mát", "delivery": delivery}
    await repository.save_brief(
        PRODUCT_ID, "idea", {"title": "Áo", "shots": [shot, {"voiceover": "Mua đi"}]}, "approved"
    )
    await repository.save_keyframe(
        {
            "product_id": PRODUCT_ID, "shot_index": 0, "status": "approved", "prompt": "p",
            "image_path": "k.jpg", "attempts": 1, "error": None, "qa_problem": "",
        }
    )  # fmt: skip
    return ProductCatalogService(
        repository,
        hook_writer=writer,  # type: ignore[arg-type]
        flagged_words=("tốt nhất",),
    )


async def test_hooks_are_saved_listed_replaced_and_need_the_model(tmp_path: Path) -> None:
    writer = _Writer([_hook("Áo mát không?"), _hook("Áo tốt nhất"), _hook("Mặc là mê ngay")])
    service = await _service(writer)
    saved = await service.write_hooks(PRODUCT_ID, tmp_path)
    assert writer.asked == [OPENING]
    assert [(h["id"], h["text"], h["built"]) for h in saved] == [
        ("hook_1", "Áo mát không?", False),
        ("hook_2", "Mặc là mê ngay", False),
    ]
    stale = tmp_path / "videos" / PRODUCT_ID / "hook_2" / "video.mp4"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    assert [h["built"] for h in await service.hooks(PRODUCT_ID, tmp_path)] == [False, True]

    writer.hooks = [_hook("Nóng quá phải không?")]
    [again] = await service.write_hooks(PRODUCT_ID, tmp_path)
    assert again["id"] == "hook_1" and not stale.exists()
    assert await service.build_hook_video(PRODUCT_ID, tmp_path, "hook_9") is None
    with pytest.raises(KeyframeUnavailable, match="main video first"):
        await service.build_hook_video(PRODUCT_ID, tmp_path, "hook_1")

    writer.hooks = [_hook("Áo tốt nhất")]
    with pytest.raises(KeyframeUnavailable, match="No hook passed"):
        await service.write_hooks(PRODUCT_ID, tmp_path)
    writer.hooks = None  # the model did not answer
    with pytest.raises(KeyframeUnavailable, match="did not answer"):
        await service.write_hooks(PRODUCT_ID, tmp_path)
    unset = await _service(None)
    with pytest.raises(KeyframeUnavailable, match="not configured"):
        await unset.write_hooks(PRODUCT_ID, tmp_path)


async def test_an_opening_where_the_person_speaks_gets_no_hooks(tmp_path: Path) -> None:
    writer = _Writer([_hook("Áo mát không?")])
    service = await _service(writer, delivery="talking")
    with pytest.raises(KeyframeUnavailable, match="speaking"):
        await service.write_hooks(PRODUCT_ID, tmp_path)
    assert writer.asked == []


def _tone(seconds: float) -> bytes:
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}",
         "-f", "mp3", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip


class _Speaker:
    model = "tts"

    def __init__(self) -> None:
        self.read: list[str] = []

    async def speak(self, text, voice=None):
        self.read.append(text)
        return _tone(2.0)


@needs_ffmpeg
async def test_a_hook_video_reuses_the_clips_and_changes_only_the_opening_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def heard(audio, text, model_dir):
        return Timing([0.3 * i for i, _ in enumerate(text.split())], 1.0)

    monkeypatch.setattr(service_module, "word_starts", heard)
    service = await _service(_Writer([_hook("Áo mát không?")]))
    speaker = _Speaker()
    service._speaker = speaker  # type: ignore[assignment]
    clip = tmp_path / "clips" / PRODUCT_ID / "shot_0.mp4"
    clip.parent.mkdir(parents=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=360x640:d=4",
         "-pix_fmt", "yuv420p", str(clip)],
        check=True,
    )  # fmt: skip
    await service._repository.save_clip(
        {
            "product_id": PRODUCT_ID, "shot_index": 0, "status": "ready", "job_id": "j",
            "job_model": "m", "video_path": f"clips/{PRODUCT_ID}/shot_0.mp4", "seconds": 5,
            "attempts": 1, "error": None, "qa_problem": "",
        }
    )  # fmt: skip
    await service.create_voiceover(PRODUCT_ID, tmp_path)
    await service.build_video(PRODUCT_ID, tmp_path, captions=True, music=False)
    folder = tmp_path / "videos" / PRODUCT_ID
    main = (folder / "video.mp4").read_bytes()
    await service.write_hooks(PRODUCT_ID, tmp_path)
    speaker.read.clear()

    made = await service.build_hook_video(PRODUCT_ID, tmp_path, "hook_1")
    assert made == f"videos/{PRODUCT_ID}/hook_1/video.mp4"
    assert speaker.read == ["Áo mát không?"]
    assert (folder / "hook_1" / "voiceover.mp3").is_file()
    assert (folder / "video.mp4").read_bytes() == main
    built = json.loads((folder / "hook_1" / "video.json").read_text(encoding="utf-8"))
    assert built["hook"] == "Áo mát không?"
    assert (built["captions"], built["music"]) == (True, False)  # as the main video
    assert built["disclosure"]["ai_mark"] is True
    record = await service._repository.get_brief(PRODUCT_ID)
    assert record["brief"]["shots"][0]["voiceover"] == OPENING
    assert [h["built"] for h in await service.hooks(PRODUCT_ID, tmp_path)] == [True]
