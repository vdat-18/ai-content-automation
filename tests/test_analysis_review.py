"""Boundaries and invariants of the analysis code, found by reviewing it with random data.

Each test pins a defect that was real before it was fixed, or an invariant that held and must keep
holding (a post compared with a baseline made only of itself, an input order that must not matter).
"""

import random
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from ai_content.domains.marketing.products import originality, trends
from ai_content.domains.marketing.products.costs import cost_ledger
from ai_content.domains.marketing.products.disclosure import flagged
from ai_content.domains.marketing.products.experiments import judge
from ai_content.domains.marketing.products.learning import find_patterns
from ai_content.domains.marketing.products.posting import says
from ai_content.domains.marketing.products.result_metrics import parse_value
from ai_content.domains.marketing.products.results import analyse
from ai_content.domains.marketing.products.samples import vietnam_date
from ai_content.domains.marketing.products.subtitles import dub_transcript
from ai_content.domains.marketing.products.today import MEASURE_WINDOWS, measure_items

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


def _post(post_id: str, days_ago: float, **fields: Any) -> dict[str, Any]:
    return {
        "post_id": post_id,
        "source_kind": "video",
        "source_id": "111",
        "variant_id": None,
        "platform": "tiktok",
        "account_id": None,
        "post_url": f"https://www.tiktok.com/@me/video/{post_id}",
        "platform_post_id": post_id,
        "posted_at": NOW - timedelta(days=days_ago),
        "hook_text": "",
        "selling_angle": "",
        "music": None,
        "search_keyword": "",
        "duration_seconds": None,
        "video_format": "",
        "hook_type": "",
        **fields,
    }


def _shot(post: dict[str, Any], hours: float, views: int | None, **metrics: Any) -> dict[str, Any]:
    return {
        "snapshot_id": f"{post['post_id']}-{hours}",
        "post_id": post["post_id"],
        "captured_at": post["posted_at"] + timedelta(hours=hours),
        "views": views,
        **metrics,
    }


# Ratios and the 0.5 / 1.3 margins


def test_a_post_just_under_half_the_usual_views_is_flagged_even_though_its_ratio_rounds_to_half():
    posts = [_post(str(n), 5) for n in range(3)]
    views = [496, 1000, 1004]  # median 1000: the first is 0.496 of it, shown as 0.5
    snapshots = [_shot(p, 30, v) for p, v in zip(posts, views, strict=True)]
    first = next(p for p in analyse(posts, snapshots, NOW)["posts"] if p["post_id"] == "0")
    assert first["ratio"] == 0.5
    assert first["flag"]["reason"] == "low"


def test_a_post_of_exactly_half_the_usual_views_is_not_flagged():
    posts = [_post(str(n), 5) for n in range(3)]
    snapshots = [_shot(p, 30, v) for p, v in zip(posts, [500, 1000, 1500], strict=True)]
    assert analyse(posts, snapshots, NOW)["posts"][0]["flag"] is None


def _ratios(group: str, values: list[float], products: int = 2) -> list[dict[str, Any]]:
    return [
        {
            "post_id": f"{group}{n}",
            "source_kind": "video",
            "source_id": f"P{n % products}-v1",
            "ratio": ratio,
            "hook_type": group,
            "video_format": "",
            "music": None,
            "duration_seconds": None,
        }
        for n, ratio in enumerate(values)
    ]


@pytest.mark.parametrize(("high", "low"), [(1.17, 0.9), (1.43, 1.1), (1.69, 1.3), (2.34, 1.8)])
def test_a_group_exactly_1_3_times_the_others_is_a_pattern(high: float, low: float) -> None:
    posts = _ratios("shock", [high] * 5) + _ratios("question", [low] * 5)
    assert {(p.value, p.direction) for p in find_patterns(posts)} == {
        ("Shock", "higher"),
        ("Question", "lower"),
    }


@pytest.mark.parametrize(("best", "second"), [(1.17, 0.9), (1.43, 1.1), (2.73, 2.1)])
def test_a_variant_exactly_1_3_times_the_next_wins(best: float, second: float) -> None:
    posts = lambda value: [{"ratio": value}, {"ratio": value}]  # noqa: E731
    verdict = judge([{"label": "a", "posts": posts(best)}, {"label": "b", "posts": posts(second)}])
    assert verdict["winner"] == "a"


def test_experiment_verdicts_do_not_depend_on_the_order_of_the_variants() -> None:
    rng = random.Random(7)
    for _ in range(200):
        variants = [
            {"label": name, "posts": [{"ratio": round(rng.uniform(0.2, 3), 2)} for _ in range(2)]}
            for name in "abc"
        ]
        shuffled = rng.sample(variants, len(variants))
        first, second = judge(variants), judge(shuffled)
        assert (first["status"], first["winner"]) == (second["status"], second["winner"])


# Baselines


def test_a_post_alone_on_its_account_is_compared_with_itself_and_is_never_flagged() -> None:
    post = _post("only", 9)
    result = analyse([post], [_shot(post, 30, 1234), _shot(post, 200, 99)], NOW)
    [only] = result["posts"]
    assert only["ratio"] == 1.0
    assert only["flag"] is None
    assert result["baselines"]["tiktok"]["posts"] == 1


def test_a_baseline_of_zero_views_gives_no_ratio_instead_of_a_division_error() -> None:
    posts = [_post(str(n), 5) for n in range(3)]
    result = analyse(posts, [_shot(p, 30, 0) for p in posts], NOW)
    assert [p["ratio"] for p in result["posts"]] == [None, None, None]


def test_the_median_of_an_even_number_of_posts_is_the_mean_of_the_middle_two() -> None:
    posts = [_post(str(n), 5) for n in range(4)]
    result = analyse(
        posts, [_shot(p, 30, v) for p, v in zip(posts, [10, 20, 30, 100], strict=True)], NOW
    )
    assert result["baselines"]["tiktok"]["median_views"] == 25


def test_a_snapshot_at_exactly_24_hours_counts_and_one_a_minute_earlier_does_not() -> None:
    post = _post("edge", 5)
    on_time = analyse([post], [_shot(post, 24, 500)], NOW)["posts"][0]
    early = analyse([post], [_shot(post, 23.98, 500)], NOW)["posts"][0]
    assert on_time["reference_views"] == 500
    assert early["reference_views"] is None


def test_the_result_does_not_depend_on_the_order_the_snapshots_arrive_in() -> None:
    rng = random.Random(3)
    for _ in range(100):
        posts = [_post(str(n), rng.uniform(0, 12)) for n in range(rng.randint(1, 6))]
        snapshots = [
            _shot(p, rng.uniform(1, 200), rng.choice([None, rng.randint(0, 5000)]))
            for p in posts
            for _ in range(rng.randint(0, 5))
        ]
        # a distinct moment per snapshot: equal times may legitimately keep the order of arrival
        for number, snapshot in enumerate(snapshots):
            snapshot["snapshot_id"] = str(number)
        reference = analyse(posts, snapshots, NOW)
        again = analyse(posts, rng.sample(snapshots, len(snapshots)), NOW)
        assert again == reference


def test_analyse_does_not_change_its_inputs() -> None:
    posts = [_post(str(n), 5) for n in range(3)]
    snapshots = [_shot(p, 30, 100 * (n + 1)) for n, p in enumerate(posts)]
    before = repr((posts, snapshots))
    analyse(posts, list(reversed(snapshots)), NOW)
    assert repr((posts, snapshots)) == before


def test_the_ratio_of_a_post_scales_with_its_views_and_never_with_the_other_posts_order() -> None:
    rng = random.Random(11)
    for _ in range(100):
        count = rng.randint(2, 7)
        posts = [_post(str(n), 5) for n in range(count)]
        views = [rng.randint(1, 10_000) for _ in range(count)]
        result = analyse(posts, [_shot(p, 30, v) for p, v in zip(posts, views, strict=True)], NOW)
        by_views = sorted(result["posts"], key=lambda p: p["reference_views"])
        ratios = [p["ratio"] for p in by_views]
        assert ratios == sorted(ratios)


# Opportunity score


def test_the_score_is_the_rounded_exact_sum_not_a_sum_of_rounded_parts() -> None:
    settings = dict(trends.DEFAULT_SETTINGS)
    product = {
        "sales_7d": 233, "sales_30d": None, "creators": 199, "videos": None, "price": 200000.0,
        "free_sample": True, "in_sample_ledger": False, "growth_rate": 68.3,
        "commission_rate": 1.9,
    }  # fmt: skip
    scored = trends.score(product, settings)
    exact = sum(
        settings["weights"][part["factor"]] * (part["value"] or 0)
        for part in trends.parts(product, settings)
    )
    assert scored["score"] == round(exact, 1)
    assert abs(scored["score"] - sum(p["points"] for p in scored["why"])) < 0.3


def test_a_better_number_never_lowers_the_score() -> None:
    settings = dict(trends.DEFAULT_SETTINGS)
    base = {
        "sales_7d": 100, "sales_30d": None, "creators": 20, "videos": None, "price": 200000.0,
        "free_sample": False, "in_sample_ledger": False, "growth_rate": 10.0,
        "commission_rate": 5.0,
    }  # fmt: skip
    for field, worse, better in [
        ("sales_7d", 50, 400),
        ("creators", 200, 2),
        ("growth_rate", -40.0, 90.0),
        ("commission_rate", 2.0, 18.0),
    ]:
        low = trends.score({**base, field: worse}, settings)["score"]
        high = trends.score({**base, field: better}, settings)["score"]
        assert low <= high, field


# Originality


def _print(hook: str = "h", voice: str = "mot hai ba") -> dict[str, Any]:
    return {
        "output_id": "video:a", "kind": "video", "group_id": "a", "title": "t", "clips": ["x"],
        "frames": [], "voiceover": voice, "hook": hook,
    }  # fmt: skip


def test_the_same_clips_and_the_same_voice_over_are_a_duplicate_whatever_the_hook() -> None:
    result = originality.verdict(_print("one"), [_print("two")])
    assert result["level"] == "duplicate"
    assert result["percent"] == 90


def test_a_percent_shown_as_49_or_89_never_reads_as_the_next_level() -> None:
    assert originality.percent(0.496) == 49
    assert originality.percent(0.899999) == 89
    assert originality.percent(0.9) == 90


def test_the_score_never_falls_when_more_is_shared() -> None:
    rng = random.Random(5)
    for _ in range(100):
        target = _print("a", " ".join(rng.choices("abcdef", k=8)))
        low, high = _print("b", target["voiceover"]), _print("a", target["voiceover"])
        assert (
            originality.compare(target, low)["score"] <= originality.compare(target, high)["score"]
        )


# Costs


def test_a_step_that_used_two_backends_prices_each_on_its_own() -> None:
    rows = [
        {"operation": "clip", "backend": "cheap", "status": "succeeded", "requests": 2},
        {"operation": "clip", "backend": "dear", "status": "succeeded", "requests": 3},
        {"operation": "clip", "backend": "dear", "status": "failed", "requests": 5},
    ]
    ledger = cost_ledger(rows, 0, {"cheap": 10, "dear": 100})
    assert ledger["vnd"] == 2 * 10 + 3 * 100
    assert ledger["unpriced_requests"] == 0


def test_a_backend_with_no_price_is_unpriced_even_after_a_priced_one_in_the_same_step() -> None:
    rows = [
        {"operation": "clip", "backend": "cheap", "status": "succeeded", "requests": 2},
        {"operation": "clip", "backend": "new", "status": "succeeded", "requests": 4},
    ]
    ledger = cost_ledger(rows, 0, {"cheap": 10})
    assert (ledger["vnd"], ledger["unpriced_requests"]) == (20, 4)


# Dates and windows


def test_the_vietnam_date_runs_seven_hours_ahead_of_utc() -> None:
    late = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)  # 01:00 on the 8th in Vietnam
    assert vietnam_date(late) == date(2026, 12, 8)
    assert vietnam_date(datetime(2026, 12, 7, 16, 59, tzinfo=UTC)) == date(2026, 12, 7)


def test_a_snapshot_a_few_hours_before_the_24_hour_mark_does_not_stop_the_reminder() -> None:
    assert MEASURE_WINDOWS[0][:2] == (24, 24)
    post = _post("p", 1.5, source_id="111")
    post["snapshots"] = [_shot(post, 21, 300)]
    items = measure_items([post], NOW, {})
    assert [item["id"] for item in items] == ["measure:p:24"]


# Vietnamese text


def test_banned_words_are_found_in_text_typed_with_separate_tone_marks() -> None:
    for form in ("NFC", "NFD"):
        text = unicodedata.normalize(form, "Cam kết trắng da")
        word = unicodedata.normalize("NFC" if form == "NFD" else "NFD", "cam kết")
        assert flagged(text, (word,)) == [word]


def test_the_search_phrase_is_found_whichever_way_its_letters_are_encoded() -> None:
    nfd = unicodedata.normalize("NFD", "kem chống nắng")
    assert says("Review Kem Chống Nắng này", nfd)


def test_a_transcript_time_just_under_a_minute_does_not_read_00_60() -> None:
    line = dub_transcript([{"start": 59.96, "end": 61.04, "text": "a", "vi": "b"}])
    assert "[1] 01:00.0 - 01:01.0" in line


@pytest.mark.parametrize("text", ["đ450.000", "VND 450.000", "₫450.000", "450.000đ", "450,000 VND"])
def test_an_amount_is_read_with_its_currency_before_or_after_it(text: str) -> None:
    assert parse_value("gmv", text) == 450_000


def test_counts_written_with_thousand_marks_read_back_whichever_mark_is_used() -> None:
    rng = random.Random(2)
    for _ in range(300):
        number = rng.randint(0, 20_000_000)
        for written in (
            f"{number:,}",
            f"{number:,}".replace(",", "."),
            f"{number:,}".replace(",", " "),
        ):
            assert parse_value("views", written) == number


def test_live_windows_keep_their_limits_and_sentence_edges_on_random_recordings() -> None:
    from ai_content.domains.marketing.products.dubbing import Segment
    from ai_content.domains.marketing.products.live_clips import (
        MAX_SECONDS,
        MIN_SECONDS,
        Product,
        find_candidates,
    )

    rng = random.Random(9)
    products = [Product("a", "Kem Laneige Water Bank"), Product("b", "Serum Cocoon Nghệ Hưng Yên")]
    filler = [
        "chào",
        "các",
        "bạn",
        "hôm",
        "nay",
        "mình",
        "giới",
        "thiệu",
        "sản",
        "phẩm",
        "rất",
        "tốt",
        "cho",
        "da",
        "mặt",
        "nhé",
    ]
    total = 0
    for _ in range(60):
        clock, segments = 0.0, []
        for _ in range(rng.randint(10, 120)):
            words = rng.choices(filler, k=rng.randint(3, 12))
            if rng.random() < 0.4:
                words.insert(rng.randint(0, len(words)), rng.choice(["Laneige", "Cocoon"]))
            clock += rng.uniform(0, 6)
            length = rng.uniform(1.5, 9)
            text = " ".join(words) + rng.choice([".", "", "?", ","])
            segments.append(Segment(clock, clock + length, text))
            clock += length
        found = find_candidates(segments, products)
        total += len(found)
        edges = {(s.start, s.end) for s in segments}
        for candidate in found:
            assert MIN_SECONDS <= candidate.end - candidate.start <= MAX_SECONDS
            assert candidate.mentions >= 2
            assert candidate.start in {s for s, _ in edges}
            assert candidate.end in {e for _, e in edges}
        for product in ("a", "b"):
            own = sorted((c.start, c.end) for c in found if c.product_id == product)
            assert all(first[1] <= second[0] for first, second in zip(own, own[1:], strict=False))
    assert total > 10  # the loop above must not pass by finding nothing
