import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import capture_repository, product_repository, result_repository

from ai_content.domains.marketing.products.comments import (
    CommentService,
    analyse,
    comment_ideas,
    is_doubt,
    is_question,
    topics_of,
)
from ai_content.domains.marketing.products.keywords import (
    KeywordService,
    clean_terms,
    merge,
    seed_ideas,
)
from ai_content.entrypoints.api.comments import router as comments_router
from ai_content.entrypoints.api.dependencies import get_comment_service, get_keyword_service
from ai_content.entrypoints.api.keywords import router as keywords_router
from ai_content.entrypoints.api.products import router as products_router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
VIDEO = "https://www.tiktok.com/@me/video/7445566778899001122"
SEARCH = "https://www.tiktok.com/search?q=kem%20ch%E1%BB%91ng%20n%E1%BA%AFng"


# Search suggestions


def test_suggestions_lose_blanks_repeats_and_the_query_itself() -> None:
    kept = clean_terms(
        "Kem chống nắng",
        [
            {"term": " kem  chống nắng cho da dầu ", "kind": "suggestion"},
            {"term": "kem chống nắng", "kind": "related"},
            {"term": "Kem chống nắng cho da dầu", "kind": "related"},
            {"term": "  ", "kind": "related"},
        ],
    )
    assert kept == [{"term": "kem chống nắng cho da dầu", "kind": "suggestion"}]


def test_captures_of_one_query_are_merged_and_the_term_seen_most_comes_first() -> None:
    captures = [
        {
            "seed": "Kem chống nắng",
            "seed_key": "kem chống nắng",
            "captured_at": NOW,
            "suggestions": [
                {"term": "kem chống nắng la roche", "kind": "suggestion"},
                {"term": "kem chống nắng da dầu", "kind": "related"},
            ],
        },
        {
            "seed": "kem chống nắng",
            "seed_key": "kem chống nắng",
            "captured_at": NOW,
            "suggestions": [{"term": "kem chống nắng da dầu", "kind": "suggestion"}],
        },
    ]
    (entry,) = merge(captures)
    assert entry["captures"] == 2
    assert [(s["term"], s["seen"]) for s in entry["suggestions"]] == [
        ("kem chống nắng da dầu", 2),
        ("kem chống nắng la roche", 1),
    ]


def test_seed_ideas_come_from_titles_and_categories_without_sales_words() -> None:
    ideas = seed_ideas(
        [
            {
                "product_id": "1",
                "title": "[Freeship] Kem chống nắng nâng tông SPF50 chính hãng 50ml giá rẻ",
                "categories": ["Làm đẹp", "Kem chống nắng"],
            },
            {
                "product_id": "2",
                "title": "Áo thun nam",
                "categories": ["Làm đẹp", "Kem chống nắng"],
            },
            {"product_id": "3", "title": None, "categories": None},
        ]
    )
    assert ideas == [
        {"seed": "kem chống nắng", "kind": "category", "product_id": "1"},
        {"seed": "kem chống nắng nâng tông", "kind": "title", "product_id": "1"},
        {"seed": "áo thun nam", "kind": "title", "product_id": "2"},
    ]


def test_a_seed_drops_quantities_and_does_not_end_on_a_connecting_word() -> None:
    (idea,) = seed_ideas(
        [{"product_id": "1", "title": "Combo 5 quần lót nữ 85kg cho", "categories": None}]
    )
    assert idea["seed"] == "quần lót nữ"


@pytest.fixture
def keywords() -> TestClient:
    asyncio.run(
        product_repository().upsert_detail(
            {
                "product_id": "1729384756102938475",
                "title": "Sữa rửa mặt dịu nhẹ 100ml",
                "categories": ["Làm đẹp", "Sữa rửa mặt"],
            }
        )
    )
    service = KeywordService(capture_repository(), now=lambda: NOW)
    app = FastAPI()
    app.include_router(keywords_router)

    async def provide() -> AsyncIterator[KeywordService]:
        yield service

    app.dependency_overrides[get_keyword_service] = provide
    return TestClient(app)


def test_a_capture_is_listed_by_its_seed(keywords: TestClient) -> None:
    body = {
        "seed": "kem chống nắng",
        "page_url": SEARCH,
        "suggestions": [
            {"term": "kem chống nắng cho da dầu", "kind": "suggestion"},
            {"term": "kem chống nắng la roche posay", "kind": "related"},
        ],
    }
    assert keywords.post("/api/v1/keywords/capture", json=body).json() == {
        "seed": "kem chống nắng",
        "saved": 2,
    }
    other = {
        **body,
        "seed": "sữa rửa mặt",
        "suggestions": [{"term": "sữa rửa mặt cerave", "kind": "related"}],
    }
    assert keywords.post("/api/v1/keywords/capture", json=other).status_code == 200

    everything = keywords.get("/api/v1/keywords").json()
    assert {entry["seed"] for entry in everything} == {"kem chống nắng", "sữa rửa mặt"}
    (one,) = keywords.get("/api/v1/keywords", params={"seed": "Kem  chống nắng"}).json()
    assert [s["term"] for s in one["suggestions"]] == [
        "kem chống nắng cho da dầu",
        "kem chống nắng la roche posay",
    ]
    assert one["captured_at"].startswith("2026-12-07")


def test_a_capture_with_only_the_query_is_refused(keywords: TestClient) -> None:
    body = {
        "seed": "kem chống nắng",
        "page_url": SEARCH,
        "suggestions": [{"term": "Kem chống nắng", "kind": "suggestion"}],
    }
    assert keywords.post("/api/v1/keywords/capture", json=body).status_code == 422
    assert (
        keywords.post("/api/v1/keywords/capture", json={**body, "suggestions": []}).status_code
        == 422
    )


def test_seed_ideas_are_listed_from_collected_products(keywords: TestClient) -> None:
    ideas = keywords.get("/api/v1/keywords/seed-ideas").json()
    assert [idea["seed"] for idea in ideas] == ["sữa rửa mặt", "sữa rửa mặt dịu nhẹ"]


# Reading comments


@pytest.mark.parametrize(
    ("text", "topics"),
    [
        ("Giá bao nhiêu vậy shop?", ["price"]),
        ("gia bn a", ["price"]),
        ("Ship về Đà Nẵng mấy ngày", ["shipping"]),
        ("Size M có mặc vừa không", ["size", "yes_no"]),
        ("còn màu hồng không ạ", ["color"]),
        ("Dùng sao vậy shop", ["usage"]),
        ("cho xin link với", ["where"]),
        ("Mua ở đâu", ["where"]),
        ("co dung duoc cho da dau khong", ["usage", "yes_no"]),
        ("Sao lại thế?", ["other"]),
        ("Đẹp quá", []),
        ("Gia đình mình dùng rất ổn", []),
    ],
)
def test_a_question_is_grouped_by_what_it_asks(text: str, topics: list[str]) -> None:
    assert topics_of(text) == topics
    assert is_question(text) is bool(topics)


@pytest.mark.parametrize(
    ("text", "doubt"),
    [
        ("Lừa đảo hả shop", True),
        ("hàng giả đúng không", True),
        ("Thật không vậy", True),
        ("dùng xong bị dị ứng", True),
        ("scam", True),
        ("Giá bao nhiêu", False),
        ("Sản phẩm tốt", False),
    ],
)
def test_a_doubt_is_found_by_its_words(text: str, doubt: bool) -> None:
    assert is_doubt(text) is doubt


def _comment(number: int, text: str, likes: int | None = None, replied: bool = False) -> dict:
    return {
        "comment_id": f"c{number}",
        "text": text,
        "likes": likes,
        "time_text": "2d ago",
        "author_replied": replied,
        "captured_at": NOW,
    }


def test_analysis_counts_topics_and_lists_the_most_liked_unanswered_questions() -> None:
    result = analyse(
        [
            _comment(1, "Giá bao nhiêu?", 3),
            _comment(2, "Giá sao shop", 12),
            _comment(3, "Giá bao nhiêu vậy", 50, replied=True),
            _comment(4, "Ship tỉnh được không", 1),
            _comment(5, "Đẹp quá"),
            _comment(6, "Lừa đảo, hàng giả", 7),
            _comment(7, "Thật không shop?", 2, replied=True),
        ]
    )
    assert (result["total"], result["questions"], result["unanswered_questions"]) == (7, 5, 3)
    assert [c["comment_id"] for c in result["top_unanswered"]] == ["c2", "c1", "c4"]
    topics = {t["topic"]: (t["count"], t["unanswered"]) for t in result["topics"]}
    assert topics["price"] == (3, 2)
    assert topics["shipping"] == (1, 1)
    assert result["doubts"] == 2
    assert [c["comment_id"] for c in result["top_doubts"]] == ["c6"]


# Comments under a video


@pytest.fixture
def comments() -> TestClient:
    service = CommentService(capture_repository(), now=lambda: NOW)
    app = FastAPI()
    app.include_router(comments_router)

    async def provide() -> AsyncIterator[CommentService]:
        yield service

    app.dependency_overrides[get_comment_service] = provide
    return TestClient(app)


def _add_post(post_id: str = "p1", url: str = VIDEO) -> None:
    asyncio.run(
        result_repository().create_post(
            {
                "post_id": post_id,
                "source_kind": "video",
                "source_id": "P1",
                "platform": "tiktok",
                "post_url": url,
                "platform_post_id": "7445566778899001122",
                "posted_at": NOW,
            }
        )
    )


CAPTURE = {
    "video_url": VIDEO + "?lang=vi",
    "comments": [
        {"text": "Giá bao nhiêu shop?", "likes": "1.2K", "time_text": "2d ago"},
        {"text": "Da dầu dùng được không", "likes": "3", "author_replied": True},
        {"text": "  giá  bao nhiêu shop? ", "likes": "5"},
        {"text": "Lừa đảo"},
        {"text": "   "},
    ],
}


def test_comments_of_a_ledger_post_are_kept_once_and_analysed(comments: TestClient) -> None:
    _add_post()
    saved = comments.post("/api/v1/comments/capture", json=CAPTURE)
    assert saved.json() == {"saved": 3, "post_id": "p1"}

    result = comments.get("/api/v1/comments/posts/p1").json()
    assert (result["total"], result["unanswered_questions"], result["doubts"]) == (3, 1, 1)
    (top,) = result["top_unanswered"]
    assert (top["text"], top["likes"], top["time_text"]) == ("Giá bao nhiêu shop?", 1200, "2d ago")


def test_reading_a_video_again_updates_its_comments_instead_of_repeating_them(
    comments: TestClient,
) -> None:
    _add_post()
    comments.post("/api/v1/comments/capture", json=CAPTURE)
    again = {
        "video_url": VIDEO,
        "comments": [{"text": "Giá bao nhiêu shop?", "likes": "2K", "author_replied": True}],
    }
    comments.post("/api/v1/comments/capture", json=again)

    result = comments.get("/api/v1/comments/posts/p1").json()
    assert result["total"] == 3
    assert result["unanswered_questions"] == 0


def test_comments_read_before_the_post_was_added_are_found_by_the_video_id(
    comments: TestClient,
) -> None:
    saved = comments.post("/api/v1/comments/capture", json=CAPTURE).json()
    assert saved["post_id"] is None
    _add_post()
    assert comments.get("/api/v1/comments/posts/p1").json()["total"] == 3


def test_a_post_without_comments_and_an_unknown_post(comments: TestClient) -> None:
    _add_post()
    assert comments.get("/api/v1/comments/posts/p1").json()["total"] == 0
    assert comments.get("/api/v1/comments/posts/nope").status_code == 404
    empty = {"video_url": VIDEO, "comments": [{"text": "  "}]}
    assert comments.post("/api/v1/comments/capture", json=empty).status_code == 422


# Comment answers as video ideas


def test_ideas_group_the_same_question_and_rank_by_likes_and_askers() -> None:
    ideas = comment_ideas(
        [
            _comment(1, "Giá bao nhiêu?", 3),
            _comment(2, "gia bao nhieu vậy shop", 4),
            _comment(3, "Bao nhiêu giá", 0),
            _comment(4, "Da dầu dùng được không?", 20),
            _comment(5, "Ship tỉnh được không", 1, replied=True),
            _comment(6, "Đẹp quá", 99),
        ]
    )
    assert [(i["question"], i["likes"], i["count"]) for i in ideas] == [
        ("Da dầu dùng được không?", 20, 1),
        ("gia bao nhieu vậy shop", 7, 3),
    ]
    assert ideas[0]["seed"] == (
        "Reply to this viewer question as the hook: Da dầu dùng được không?"
    )
    assert len(comment_ideas([_comment(n, f"Câu {n} bao nhiêu?") for n in range(9)], limit=2)) == 2


def test_ideas_treat_decomposed_and_composed_accents_alike() -> None:
    decomposed = "Giá bao nhiêu?".replace("á", "á")
    ideas = comment_ideas([_comment(1, "Giá bao nhiêu?"), _comment(2, decomposed)])
    assert [(i["count"], i["question"]) for i in ideas] == [(2, "Giá bao nhiêu?")]


def test_product_ideas_endpoint_reads_the_comments_of_its_own_posts(comments: TestClient) -> None:
    _add_post()
    comments.post("/api/v1/comments/capture", json=CAPTURE)
    app = comments.app
    app.include_router(products_router)
    found = comments.get("/api/v1/products/P1/comment-ideas").json()
    assert [(i["question"], i["likes"], i["count"]) for i in found] == [
        ("Giá bao nhiêu shop?", 1200, 1)
    ]
    assert comments.get("/api/v1/products/OTHER/comment-ideas").json() == []
