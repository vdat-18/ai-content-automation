import json
from pathlib import Path

import pytest
from tests.pgstore import product_repository

from ai_content.domains.marketing.products.reviews import checked_themes, split_reviews
from ai_content.domains.marketing.products.service import KeyframeUnavailable, ProductCatalogService

PRODUCT_ID = "77"
REVIEWS = """@linh.nguyen Thoa mỏng nhẹ, không bết dính gì cả

Đi nắng cả ngày không bị đỏ, thấm nhanh lắm

Mùi hơi hắc lúc đầu nhưng bay nhanh. Gọi 0912345678 để đổi

Thấm nhanh, không bết dính, ưng lắm"""


def test_reviews_are_split_and_lose_names_and_phone_numbers() -> None:
    reviews = split_reviews(REVIEWS)
    assert len(reviews) == 4
    assert reviews[0] == "Thoa mỏng nhẹ, không bết dính gì cả"
    assert "0912345678" not in reviews[2] and "@" not in " ".join(reviews)
    assert split_reviews("một\n\nhai\nba") == ["một", "hai ba"]
    assert split_reviews("một\nhai\n  \nba") == ["một hai", "ba"]
    assert split_reviews("một\nhai\nba") == ["một", "hai", "ba"]


def _theme(**changes):
    return {
        "kind": "praise",
        "label": "Không bết",
        "quotes": ["không bết dính"],
        "angle": "Nói rõ kem thấm nhanh, không bết",
        "hook": "Kem chống nắng mà không bết dính?",
        **changes,
    }


def test_only_quotes_found_in_the_reviews_count_and_the_proof_is_counted_here() -> None:
    reviews = split_reviews(REVIEWS)
    themes = checked_themes(
        [
            _theme(label="Mùi", kind="complaint", quotes=["Mùi hơi hắc lúc đầu"]),
            _theme(quotes=["KHÔNG BẾT DÍNH", "thấm như nước"]),  # the second was never written
            _theme(label="Bịa", quotes=["da trắng sau 3 ngày"]),
            _theme(label="Kiểu lạ", kind="other"),
            _theme(label="Quá dài", quotes=["Đi nắng cả ngày không bị đỏ, thấm nhanh lắm " * 2]),
        ],
        reviews,
        {"title": "Kem"},
        ("tốt nhất",),
    )
    assert [(t["label"], t["mentions"]) for t in themes] == [("Không bết", 2), ("Mùi", 1)]
    assert themes[0]["quotes"] == ["KHÔNG BẾT DÍNH"]


def test_a_hook_that_does_not_fit_is_dropped_and_flagged_words_are_named() -> None:
    [theme] = checked_themes(
        [_theme(angle="Kem tốt nhất cho đi nắng", hook="Giảm 50% hôm nay thôi")],
        split_reviews(REVIEWS),
        {"title": "Kem"},
        ("tốt nhất",),
    )
    assert theme["hook"] == "" and theme["flags"] == ["tốt nhất"]


class _Miner:
    model = "writer"

    def __init__(self, themes) -> None:
        self.themes = themes
        self.seen: list[list[str]] = []

    async def mine(self, product, reviews):
        self.seen.append(reviews)
        return self.themes


async def _service(miner) -> ProductCatalogService:
    repository = product_repository()
    await repository.upsert_detail({"product_id": PRODUCT_ID, "title": "Kem", "images": ["u"]})
    return ProductCatalogService(repository, review_miner=miner)  # type: ignore[arg-type]


async def test_themes_are_kept_without_the_pasted_text(tmp_path: Path) -> None:
    miner = _Miner([_theme()])
    service = await _service(miner)
    assert await service.review_insights(PRODUCT_ID, tmp_path) is None
    found = await service.mine_reviews(PRODUCT_ID, tmp_path, REVIEWS)
    assert found is not None and found["reviews"] == 4
    assert found["themes"][0]["mentions"] == 2
    assert all("@linh" not in review for review in miner.seen[0])
    saved = (tmp_path / "reviews" / f"{PRODUCT_ID}.json").read_text(encoding="utf-8")
    assert "Gọi" not in saved and "linh" not in saved
    assert await service.review_insights(PRODUCT_ID, tmp_path) == json.loads(saved)

    assert await service.mine_reviews("missing", tmp_path, REVIEWS) is None
    with pytest.raises(ValueError, match="at least 3"):
        await service.mine_reviews(PRODUCT_ID, tmp_path, "một\nhai")
    miner.themes = None
    with pytest.raises(KeyframeUnavailable, match="did not answer"):
        await service.mine_reviews(PRODUCT_ID, tmp_path, REVIEWS)
    unset = await _service(None)
    with pytest.raises(KeyframeUnavailable, match="not configured"):
        await unset.mine_reviews(PRODUCT_ID, tmp_path, REVIEWS)
