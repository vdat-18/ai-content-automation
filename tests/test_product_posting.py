from pathlib import Path
from types import SimpleNamespace

import pytest
from baml_py.baml_py import BamlClientError
from tests.pgstore import product_repository

from ai_content.domains.marketing.products.posting import (
    CROSS_POST_CHECKLIST,
    PostingPackageError,
    PostingPackageWriter,
    cross_posts,
    search_problems,
)
from ai_content.domains.marketing.products.service import (
    KeyframeUnavailable,
    ProductCatalogService,
)

PRODUCT_ID = "1730000000000000001"


def _draft(captions: list[str], hashtags: list[str], **text: str) -> SimpleNamespace:
    return SimpleNamespace(
        search_keyword=text.get("search_keyword", "giỏ đựng đồ"),
        captions=captions,
        hashtags=hashtags,
        cover_text=text.get("cover_text", " Giỏ đựng đồ gọn nhà "),
        pinned_comment=text.get("pinned_comment", " Giỏ đựng đồ gấp lại được nha. "),
    )


class _FakeBaml:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.seen: list[tuple[str, str]] = []

    async def WritePostingPackage(self, product_json, brief_json):
        if self.fail:
            raise BamlClientError("503", "503", "503")
        self.seen.append((product_json, brief_json))
        return _draft([" Một ", "", "Hai"], ["#TikTokShop", "gọn gàng", "#tiktokshop", " "])


async def test_writer_cleans_hashtags_and_keeps_only_text_the_model_should_see() -> None:
    client = _FakeBaml()
    brief = {
        "title": "T",
        "scene": "s",
        "image_prompt": "NEVER SENT",
        "shots": [{"role": "hook", "keyframe_prompt": "NEVER SENT", "voiceover": "v"}],
    }
    package = await PostingPackageWriter(client).write(
        {"title": "Giỏ", "url": "https://shop/p/1"}, brief
    )
    assert package == {
        "search_keyword": "giỏ đựng đồ",
        "captions": ["Một", "Hai"],
        "hashtags": ["#tiktokshop", "#gọngàng"],
        "cover_text": "Giỏ đựng đồ gọn nhà",
        "pinned_comment": "Giỏ đựng đồ gấp lại được nha.",
        "product_url": "https://shop/p/1",
    }
    assert "NEVER SENT" not in client.seen[0][1] and '"voiceover": "v"' in client.seen[0][1]


async def test_writer_keeps_the_search_phrase_of_the_brief() -> None:
    client = _FakeBaml()
    brief = {"search_keyword": " giỏ tre đựng đồ ", "shots": []}
    package = await PostingPackageWriter(client).write({}, brief)
    assert package["search_keyword"] == "giỏ tre đựng đồ"
    assert '"search_keyword": " giỏ tre đựng đồ "' in client.seen[0][1]


def test_search_problems_name_every_place_without_the_phrase() -> None:
    brief = {"shots": [{"on_screen_text": "Giỏ Đựng  Đồ", "voiceover": "x"}, {"voiceover": "y"}]}
    package = {
        "search_keyword": "giỏ đựng đồ",
        "captions": ["Mẹo nhỏ: giỏ đựng đồ gấp gọn. Mua ngay", "Gọn nhà. Có giỏ đựng đồ"],
        "cover_text": "giỏ đựng đồ cho nhà nhỏ gọn đẹp",
        "pinned_comment": "Gấp lại được nha",
    }
    assert search_problems(brief, package) == [
        "The first sentence of caption 2 lacks the search phrase",
        "The cover text is longer than 6 words",
        "The pinned comment lacks the search phrase",
    ]
    assert search_problems({}, {**package, "search_keyword": ""}) == ["There is no search phrase"]
    assert "Shot 1 does not say the search phrase" in search_problems({}, package)


def test_cross_posts_drop_the_link_keep_five_hashtags_and_put_the_phrase_first() -> None:
    package = {
        "search_keyword": "giỏ đựng đồ",
        "captions": ["Không có từ khoá.", "Giỏ đựng đồ gấp gọn! Xem ngay"],
        "hashtags": ["#quangcao", "#giỏđựngđồ", "#a", "#b", "#c", "#d"],
        "product_url": "https://shop/p/1",
    }
    texts = cross_posts({"selling_angle": "Gấp gọn " + "rất " * 40 + "nhanh."}, package)
    caption = "Giỏ đựng đồ gấp gọn! Xem ngay\n\n#quangcao #giỏđựngđồ #a #b #c"
    assert texts["facebook"] == {"caption": caption}
    youtube = texts["youtube"]
    assert youtube["description"] == caption
    assert youtube["title"].startswith("Giỏ đựng đồ – Gấp gọn rất")
    assert len(youtube["title"]) <= 100 and not youtube["title"].endswith(" ")
    assert "https://" not in caption
    assert cross_posts({}, package)["youtube"]["title"] == "Giỏ đựng đồ"


def test_shopee_caption_is_short_with_five_hashtags_and_the_checklist_names_shopee() -> None:
    package = {
        "search_keyword": "giỏ đựng đồ",
        "captions": ["Giỏ đựng đồ " + "rất gọn " * 60 + "xem ngay."],
        "hashtags": ["#a", "#b", "#c", "#d", "#e", "#f"],
    }
    caption = cross_posts({}, package)["shopee"]["caption"]
    assert len(caption) <= 150 and caption.endswith("#a #b #c #d #e")
    assert any("Shopee" in step and "AI" in step for step in CROSS_POST_CHECKLIST)


def test_share_message_has_a_call_to_action_the_disclosure_and_no_banned_words() -> None:
    from ai_content.domains.marketing.products.disclosure import flagged, load_flagged_words

    message = cross_posts({}, {"search_keyword": "giỏ đựng đồ", "captions": ["x"]})["share"]
    assert "giỏ đựng đồ" in message and "[dán link video" in message
    assert "quảng cáo" in message and "AI" in message
    words = load_flagged_words(Path("config/flagged_words.json"))
    assert flagged(message, words) == []


async def test_writer_reports_model_errors() -> None:
    with pytest.raises(PostingPackageError):
        await PostingPackageWriter(_FakeBaml(fail=True)).write({}, {})


async def test_service_keeps_the_package_on_the_brief_across_edits(tmp_path) -> None:
    repository = product_repository()
    service = ProductCatalogService(repository, poster=PostingPackageWriter(_FakeBaml()))
    assert await service.create_post_package(PRODUCT_ID) is None
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Giỏ", "images": []})
    await repository.save_brief(PRODUCT_ID, "ý", {"title": "T", "scene": "a"}, "approved")

    package = await service.create_post_package(PRODUCT_ID)
    assert package is not None and package["captions"] == ["Một", "Hai"]
    edited = await service.update_brief(PRODUCT_ID, {"scene": "b"}, "approved")
    assert edited is not None
    assert edited["brief"]["post_package"] == package and edited["brief"]["scene"] == "b"


async def test_service_needs_the_llm(tmp_path) -> None:
    repository = product_repository()
    service = ProductCatalogService(repository)
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Giỏ", "images": []})
    await repository.save_brief(PRODUCT_ID, "", {"title": "T"}, "approved")
    with pytest.raises(KeyframeUnavailable, match="not configured"):
        await service.create_post_package(PRODUCT_ID)


async def test_package_carries_the_ai_label_reminder_and_no_word_warnings(tmp_path) -> None:
    repository = product_repository()

    class _Risky(_FakeBaml):
        async def WritePostingPackage(self, product_json, brief_json):
            return _draft(["Sọt tốt nhất!"], ["#sot"])

    service = ProductCatalogService(repository, poster=PostingPackageWriter(_Risky()))
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Giỏ", "images": []})
    await repository.save_brief(PRODUCT_ID, "", {"title": "T"}, "approved")
    package = await service.create_post_package(PRODUCT_ID)
    assert package is not None
    assert "warnings" not in package
    assert "AI" in package["ai_label_reminder"]

    edited = await service.update_brief(PRODUCT_ID, {"selling_angle": "Rẻ nhất"}, "draft")
    assert edited is not None
    assert edited["brief"]["selling_angle"] == "Rẻ nhất"
    assert "warnings" not in edited["brief"]


async def test_package_marks_the_ad_and_names_words_tiktok_does_not_allow(tmp_path) -> None:
    repository = product_repository()

    class _Risky(_FakeBaml):
        async def WritePostingPackage(self, product_json, brief_json):
            return _draft(["Sọt tốt nhất!"], ["#sot"])

    service = ProductCatalogService(
        repository, poster=PostingPackageWriter(_Risky()), flagged_words=("tốt nhất", "Shopee")
    )
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Giỏ", "images": []})
    shots = [{"voiceover": "Mua trên Shopee nha", "on_screen_text": "Gọn"}]
    await repository.save_brief(PRODUCT_ID, "", {"title": "T", "shots": shots}, "approved")
    package = await service.create_post_package(PRODUCT_ID)
    assert package is not None
    assert package["hashtags"] == ["#quangcao", "#sot"]
    assert package["flagged"] == [
        {"where": "shot 1 voiceover", "words": ["Shopee"]},
        {"where": "caption 1", "words": ["tốt nhất"]},
    ]
    assert package["checklist"][0].startswith("Sửa trước khi đăng")


async def test_package_adds_the_search_text_and_the_text_for_other_platforms(tmp_path) -> None:
    repository = product_repository()

    class _Searchable(_FakeBaml):
        async def WritePostingPackage(self, product_json, brief_json):
            return _draft(
                ["Giỏ đựng đồ gấp gọn. Mở giỏ hàng nha"],
                ["#giỏđựngđồ", "#a", "#b", "#c", "#d"],
                pinned_comment="Giỏ đựng đồ gấp lại được, Shopee không có.",
            )

    service = ProductCatalogService(
        repository, poster=PostingPackageWriter(_Searchable()), flagged_words=("Shopee",)
    )
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Giỏ", "images": []})
    brief = {
        "title": "T",
        "search_keyword": "giỏ đựng đồ",
        "shots": [{"on_screen_text": "Giỏ đựng đồ gọn", "voiceover": "Nhà chật?"}],
    }
    await repository.save_brief(PRODUCT_ID, "", brief, "approved")
    package = await service.create_post_package(PRODUCT_ID)
    assert package is not None
    assert package["hashtags"] == ["#quangcao", "#giỏđựngđồ", "#a", "#b", "#c"]
    assert package["search_problems"] == []
    assert package["flagged"] == [{"where": "pinned comment", "words": ["Shopee"]}]
    assert package["facebook"]["caption"].startswith("Giỏ đựng đồ gấp gọn.")
    assert package["youtube"]["title"] == "Giỏ đựng đồ"
    assert any("YouTube Shorts" in step for step in package["cross_post_checklist"])
    assert any("Trial Reel" in step for step in package["cross_post_checklist"])
    assert any("không có hoa hồng" in step for step in package["cross_post_checklist"])
