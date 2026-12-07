import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import product_repository, sample_repository, trend_repository

from ai_content.domains.marketing.products.trends import (
    DEFAULT_SETTINGS,
    TrendService,
    count,
    flag,
    latest_keywords,
    merge,
    percent,
    price,
    product_signal,
    rank,
    score,
)
from ai_content.entrypoints.api.dependencies import get_trend_service
from ai_content.entrypoints.api.trends import router

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
API = "/api/v1/trends"
SUNSCREEN = "1729384756102938475"


# Reading values as the pages show them


@pytest.mark.parametrize(
    ("text", "value"),
    [("3.4K", 3400), ("12.1K", 12100), ("1,234", 1234), ("800", 800), ("--", None), ("", None)],
)
def test_counts_are_read_as_shown(text: str, value: int | None) -> None:
    assert count(text) == value


@pytest.mark.parametrize(
    ("text", "value"),
    [("+45.2%", 45.2), ("-3.1%", -3.1), ("−12%", -12), ("8,5%", 8.5), ("12%", 12), ("--", None)],
)
def test_percentages_keep_their_sign(text: str, value: float | None) -> None:
    assert percent(text) == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("₫159.000", 159_000),
        ("₫89.000 - ₫129.000", 89_000),
        ("₫159K", 159_000),
        ("159.000đ", 159_000),
        ("$12.5", 12.5),
        ("N/A", None),
    ],
)
def test_a_price_is_its_first_amount(text: str, value: float | None) -> None:
    assert price(text) == value


def test_a_free_sample_flag_is_yes_no_or_unknown() -> None:
    assert (flag("Yes"), flag("Có"), flag("No"), flag("không"), flag("maybe"), flag(None)) == (
        True,
        True,
        False,
        False,
        None,
        None,
    )


def test_a_product_row_is_known_by_its_tiktok_id_from_the_row_or_its_shop_link() -> None:
    by_shop_link = product_signal(
        {"name": "Kem", "url": f"https://shop.tiktok.com/vn/pdp/kem/{SUNSCREEN}"}
    )
    assert by_shop_link["product_ref"] == SUNSCREEN
    assert product_signal({"name": "Kem", "product_ref": "abc"})["product_ref"] is None


# The opportunity score


def _product(**fields: Any) -> dict[str, Any]:
    empty = dict.fromkeys(
        (
            "price",
            "commission_rate",
            "sales_7d",
            "sales_30d",
            "growth_rate",
            "videos",
            "creators",
            "livestreams",
            "free_sample",
        )
    )
    return {"name": "Kem", "product_ref": None, **empty, **fields}


def test_the_score_adds_up_the_published_parts_and_shows_each_one() -> None:
    scored = score(
        _product(
            sales_7d=5010,
            creators=9,
            growth_rate=25.0,
            commission_rate=10.0,
            price=159_000,
            in_sample_ledger=True,
        ),
        DEFAULT_SETTINGS,
    )
    why = {part["factor"]: part for part in scored["why"]}
    # 501 sales a week per creator is full room: 40; growth 25% is half: 10; 10% commission is
    # half: 10; inside the price band: 10; sample: 10
    assert why["room"]["points"] == 40.0
    assert why["room"]["detail"] == "501 sales a week per creator"
    assert why["growth"]["points"] == 10.0
    assert why["commission"]["points"] == 10.0
    assert why["price"]["points"] == 10.0
    assert why["sample"]["detail"] == "in the sample ledger"
    assert scored["score"] == 80.0
    assert sum(part["max_points"] for part in scored["why"]) == 100


def test_missing_numbers_count_nothing_and_say_so() -> None:
    scored = score(_product(commission_rate=40.0), DEFAULT_SETTINGS)
    why = {part["factor"]: part for part in scored["why"]}
    assert scored["score"] == 20.0
    assert why["room"]["detail"].startswith("unknown")
    assert (why["growth"]["value"], why["price"]["value"], why["sample"]["value"]) == (
        None,
        None,
        0,
    )


def test_growth_and_saturation_fall_back_to_the_30_day_pace_and_the_video_count() -> None:
    why = {
        p["factor"]: p
        for p in score(_product(sales_7d=700, sales_30d=1500, videos=99), DEFAULT_SETTINGS)["why"]
    }
    # 100 a day this week against 50 a day over 30 days: +100%
    assert (why["growth"]["detail"], why["growth"]["value"]) == ("+100%", 1.0)
    assert why["room"]["detail"] == "7 sales a week per video"


def test_the_users_weights_and_price_band_change_the_ranking() -> None:
    cheap_and_open = _product(name="Ốp lưng", price=35_000, sales_7d=800, creators=1)
    crowded = _product(name="Quạt", price=109_000, sales_7d=12_100, creators=620)
    assert [p["name"] for p in rank([crowded, cheap_and_open], DEFAULT_SETTINGS)] == [
        "Ốp lưng",
        "Quạt",
    ]
    only_price = {**DEFAULT_SETTINGS, "weights": dict.fromkeys(DEFAULT_SETTINGS["weights"], 0)}
    only_price["weights"]["price"] = 1
    assert [p["name"] for p in rank([cheap_and_open, crowded], only_price)] == ["Quạt", "Ốp lưng"]


def test_one_product_per_id_each_number_from_its_newest_capture() -> None:
    newer = {
        **_product(name="Kem new", product_ref=SUNSCREEN, sales_7d=3400),
        "source": "fastmoss",
        "url": None,
        "captured_at": NOW,
    }
    older_same_source = {**newer, "sales_7d": 1, "captured_at": NOW - timedelta(days=1)}
    other_source = {
        **_product(name="Kem", product_ref=SUNSCREEN, sales_7d=9, creators=57),
        "source": "kalodata",
        "url": None,
        "captured_at": NOW - timedelta(days=2),
    }
    [merged] = merge([newer, older_same_source, other_source])
    assert (merged["name"], merged["sales_7d"], merged["creators"], merged["sources"]) == (
        "Kem new",
        3400,
        57,
        ["fastmoss", "kalodata"],
    )


def test_a_keyword_is_listed_once_per_source_with_its_newest_numbers() -> None:
    rows = [
        {"source": "creative_center", "name": "Kem chống nắng", "posts": 2},
        {"source": "creative_center", "name": "kem chong nang", "posts": 1},
        {"source": "search_insights", "name": "kem chống nắng", "posts": None},
    ]
    assert [r["posts"] for r in latest_keywords(rows)] == [2, None]


# API


@pytest.fixture
def client() -> TestClient:
    products = product_repository()
    asyncio.run(
        products.upsert_listing([{"product_id": SUNSCREEN, "title": "Kem chống nắng 50ml"}])
    )
    asyncio.run(
        sample_repository().create(
            {
                "sample_id": "s1",
                "product_id": SUNSCREEN,
                "requested_on": date(2026, 12, 1),
                "received_on": None,
                "post_by": None,
                "collaboration": "open",
                "commission_rate": None,
                "status": "requested",
                "posted_on": None,
                "note": "",
            }
        )
    )
    service = TrendService(trend_repository(), now=lambda: NOW)
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[TrendService]:
        yield service

    app.dependency_overrides[get_trend_service] = provide
    return TestClient(app)


FASTMOSS_PAGE = {
    "source": "fastmoss",
    "page_url": "https://www.fastmoss.com/e-commerce/saleslist?region=VN",
    "products": [
        {
            "name": "Kem chống nắng nâng tông 50ml",
            "url": f"https://www.fastmoss.com/e-commerce/detail/{SUNSCREEN}",
            "product_ref": SUNSCREEN,
            "price": "₫159.000",
            "commission": "12%",
            "sales_7d": "3.4K",
            "growth": "+45.2%",
            "videos": "86",
            "creators": "41",
            "livestreams": "3",
            "raw": {"Rank": "1", "GMV": "₫540.6M"},
        },
        {"name": "Ốp lưng điện thoại", "url": None, "product_ref": None, "price": "₫35.000"},
    ],
}


def test_rows_of_a_page_are_kept_matched_and_ranked_with_why(client: TestClient) -> None:
    saved = client.post(f"{API}/capture", json=FASTMOSS_PAGE)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"products": 2, "matched": 1, "keywords": 0}

    overview = client.get(API).json()
    first, second = overview["products"]
    assert first["product_id"] == SUNSCREEN
    assert first["product_title"] == "Kem chống nắng 50ml"
    assert first["in_sample_ledger"] is True
    assert (first["sales_7d"], first["growth_rate"], first["price"]) == (3400, 45.2, 159_000)
    assert first["score"] > second["score"]
    assert second["product_id"] is None
    assert [part["factor"] for part in first["why"]] == [
        "room",
        "growth",
        "commission",
        "price",
        "sample",
    ]
    assert overview["settings"] == DEFAULT_SETTINGS
    assert overview["formula"]["room_full"] == 500


def test_keywords_and_topics_are_listed(client: TestClient) -> None:
    page = {
        "source": "search_insights",
        "page_url": "https://www.tiktok.com/inspiration",
        "keywords": [
            {"name": "kem chống nắng cho da dầu", "kind": "topic", "popularity": "High"}
            | {"content_gap": True, "raw": {"Popularity": "High"}},
        ],
    }
    assert client.post(f"{API}/capture", json=page).json()["keywords"] == 1
    hashtags = {
        "source": "creative_center",
        "page_url": "https://ads.tiktok.com/business/creativecenter/hashtag",
        "keywords": [{"name": "#kemchongnang", "kind": "hashtag", "posts": "12K"}],
    }
    client.post(f"{API}/capture", json=hashtags)
    keywords = client.get(API).json()["keywords"]
    # newest capture first
    assert [(k["name"], k["keyword_kind"], k["posts"], k["content_gap"]) for k in keywords] == [
        ("#kemchongnang", "hashtag", 12000, None),
        ("kem chống nắng cho da dầu", "topic", None, True),
    ]


def test_weights_are_saved_and_change_the_score(client: TestClient) -> None:
    client.post(f"{API}/capture", json=FASTMOSS_PAGE)
    weights = {"room": 0, "growth": 0, "commission": 0, "price": 1, "sample": 0}
    saved = client.put(
        f"{API}/settings", json={"weights": weights, "price_min": 10_000, "price_max": 50_000}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["weights"] == weights
    ranked = client.get(API).json()["products"]
    assert [(p["name"], p["score"]) for p in ranked] == [
        ("Ốp lưng điện thoại", 100.0),
        ("Kem chống nắng nâng tông 50ml", 0.0),
    ]


def test_only_known_sources_and_sensible_settings_are_accepted(client: TestClient) -> None:
    assert client.post(f"{API}/capture", json={**FASTMOSS_PAGE, "source": "x"}).status_code == 422
    empty = {**FASTMOSS_PAGE, "products": []}
    assert client.post(f"{API}/capture", json=empty).status_code == 422
    weights = {"room": 0, "growth": 0, "commission": 0, "price": 0, "sample": 0}
    band = {"price_min": 1, "price_max": 2}
    assert client.put(f"{API}/settings", json={"weights": weights, **band}).status_code == 422
    weights["room"] = 1
    reversed_band = {"weights": weights, "price_min": 5, "price_max": 2}
    assert client.put(f"{API}/settings", json=reversed_band).status_code == 422
    assert client.put(f"{API}/settings", json={"weights": weights, **band}).status_code == 200
