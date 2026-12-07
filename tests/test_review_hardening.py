"""Defects found reviewing the new endpoints: numbers that do not fit their column, bodies read
whole before the size check, a hung ffmpeg, and the date in Vietnam."""

import asyncio
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import Request

from ai_content.domains.marketing.products import clips
from ai_content.domains.marketing.products.result_metrics import read_export, read_labels
from ai_content.domains.marketing.products.samples import vietnam_today
from ai_content.domains.marketing.products.trends import count, percent, price
from ai_content.entrypoints.api.results import PageCapture
from ai_content.entrypoints.api.trends import ProductRow
from ai_content.entrypoints.api.uploads import read_capped


def test_a_number_beyond_its_column_is_unreadable_not_an_error() -> None:
    """Postgres refuses 10**30 views or 1500 % completion, which would fail the whole import."""
    pairs = [
        ("Video views", "9" * 30),
        ("Likes", "12"),
        ("Watched full video", "1500%"),
        ("Average watch time", "99999999s"),
        ("GMV", "9" * 20),
    ]
    metrics = read_labels(pairs).rows[0]["metrics"]
    assert metrics == {"likes": 12.0}

    export = read_export(
        "Video link,Views,Likes\nhttps://www.tiktok.com/@a/video/123456789," + "9" * 30 + ",5\n"
    )
    assert export.rows[0]["metrics"] == {"likes": 5.0}


def test_a_page_number_beyond_its_column_is_read_as_missing() -> None:
    assert count("9" * 30) is None
    assert count("1.2K") == 1200
    assert percent("100000%") is None
    assert percent("-50%") == -50.0
    assert price("9" * 20) is None
    assert price("₫89.000") == 89000.0


def test_a_cell_larger_than_the_csv_reader_allows_is_a_clear_error() -> None:
    with pytest.raises(ValueError, match="CSV"):
        read_export("Views\n" + "1" * 200_000 + "\n")


def test_long_lines_of_a_page_are_cut_not_refused() -> None:
    capture = PageCapture.model_validate(
        {"page_url": "https://www.tiktok.com/analytics/1", "pairs": [["a" * 5000, "b" * 5000]]}
    )
    assert len(capture.pairs[0][0]) == 200
    assert len(capture.pairs[0][1]) == 300
    row = ProductRow.model_validate({"raw": {"k" * 900: "v" * 9000}})
    assert [(len(k), len(v)) for k, v in row.raw.items()] == [(200, 500)]
    with pytest.raises(ValidationError):
        PageCapture.model_validate({"page_url": "https://x.test/", "pairs": [["a", "b"]] * 301})


def test_a_body_over_the_limit_is_refused_while_it_is_read() -> None:
    app = FastAPI()
    seen: list[int] = []

    @app.put("/up")
    async def up(request: Request) -> dict[str, int]:
        body = await read_capped(request, 10, "too big")
        seen.append(len(body))
        return {"size": len(body)}

    client = TestClient(app)
    assert client.put("/up", content=b"x" * 10).json() == {"size": 10}
    assert client.put("/up", content=b"x" * 11).status_code == 413

    def chunks():
        for _ in range(4):
            yield b"xxx"  # no content-length: only the stream shows it is too long

    assert client.put("/up", content=chunks()).status_code == 413
    assert seen == [10]


async def test_a_hung_ffmpeg_is_stopped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(clips, "_FFMPEG_SECONDS", 0.2)
    script = tmp_path / "hang.py"
    script.write_text("import time\ntime.sleep(30)\n")
    started = asyncio.get_running_loop().time()
    with pytest.raises(clips.StitchUnavailable, match="too long"):
        await clips._run(sys.executable, str(script))
    assert asyncio.get_running_loop().time() - started < 5


def test_today_is_the_date_in_vietnam_not_in_utc() -> None:
    late_evening_utc = datetime(2026, 12, 8, 20, 0, tzinfo=UTC)  # 03:00 on the 9th in Vietnam
    assert vietnam_today(late_evening_utc) == date(2026, 12, 9)
    assert vietnam_today(datetime(2026, 12, 8, 16, 59, tzinfo=UTC)) == date(2026, 12, 8)
