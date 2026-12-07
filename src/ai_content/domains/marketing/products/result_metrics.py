"""Reading a post's numbers from a TikTok Studio CSV export or from the labels on its analytics page.

The real export's columns are not documented, so headers are matched loosely against plausible
English and Vietnamese names; unknown columns are ignored and reported back.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

METRICS = (
    "views",
    "likes",
    "comments",
    "shares",
    "saves",
    "avg_watch_seconds",
    "completion_rate",
    "search_share",
    "for_you_share",
    "new_followers",
    "orders",
    "gmv",
)
COUNTS = frozenset({"views", "likes", "comments", "shares", "saves", "new_followers", "orders"})
PERCENTS = frozenset({"completion_rate", "search_share", "for_you_share"})

# Normalized names (lowercase, no accents, no punctuation, no part in brackets)
_NAMES: dict[str, tuple[str, ...]] = {
    "views": (
        "views",
        "video views",
        "total views",
        "total video views",
        "plays",
        "play count",
        "luot xem",
        "luot xem video",
        "so luot xem",
        "tong luot xem",
    ),
    "likes": ("likes", "total likes", "luot thich", "so luot thich", "thich"),
    "comments": ("comments", "total comments", "binh luan", "luot binh luan", "so binh luan"),
    "shares": ("shares", "total shares", "chia se", "luot chia se", "so luot chia se"),
    "saves": (
        "saves",
        "favorites",
        "favourites",
        "add to favorites",
        "luot luu",
        "da luu",
        "luu",
        "yeu thich",
        "luot yeu thich",
    ),
    "avg_watch_seconds": (
        "average watch time",
        "avg watch time",
        "average time watched",
        "avg time watched",
        "thoi gian xem trung binh",
        "thoi luong xem trung binh",
    ),
    "completion_rate": (
        "watched full video",
        "completion rate",
        "full video watched",
        "finish rate",
        "da xem het video",
        "xem het video",
        "ty le xem het",
        "ti le xem het",
        "ty le hoan thanh",
    ),
    "search_share": ("search", "from search", "search traffic", "tim kiem", "tu tim kiem"),
    "for_you_share": (
        "for you",
        "for you feed",
        "for you page",
        "fyp",
        "danh cho ban",
        "trang danh cho ban",
    ),
    "new_followers": ("new followers", "followers gained", "nguoi theo doi moi"),
    "orders": ("orders", "sku orders", "total orders", "don hang", "so don hang"),
    "gmv": ("gmv", "revenue", "doanh thu", "tong gia tri hang hoa"),
    "post_url": ("video link", "link", "url", "post link", "video url", "lien ket", "link video"),
    "video_id": ("video id", "id video", "post id", "ma video"),
}
_FIELD_OF = {name: target for target, names in _NAMES.items() for name in names}
# K, M, B and the Vietnamese nghìn (N), triệu (Tr) and tỷ
_MULTIPLIERS = {"k": 1e3, "n": 1e3, "nghin": 1e3, "m": 1e6, "tr": 1e6, "trieu": 1e6}
_MULTIPLIERS |= {"b": 1e9, "ty": 1e9}
_TIME_UNITS = {"h": 3600, "gio": 3600, "m": 60, "min": 60, "phut": 60, "s": 1, "sec": 1, "giay": 1}
_TIKTOK_ID = re.compile(r"/(?:video|photo|analytics)/(\d{8,})")
_MAX_ROWS = 2000
# The columns' room, as the API accepts them: a number beyond it is unreadable, not an error
_MAX_COUNT = 10**15
_MAX_PERCENT = 100.0
_MAX_SECONDS = 36000.0
_MAX_GMV = 10**13


def _ascii(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "d")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def normalize(label: str) -> str:
    """Lowercase ASCII words: accents, punctuation and anything in brackets removed."""
    label = re.sub(r"\(.*?\)|\[.*?\]", " ", label)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _ascii(label)).split())


def field_of(label: str) -> str | None:
    return _FIELD_OF.get(normalize(label))


def _plain_number(digits: str, grouping: bool) -> float:
    """A number written with dots or commas: the last of two different marks is the decimal one;
    a mark used twice groups thousands, and so does a single one before three digits when the
    value cannot have decimals."""
    dots, commas = digits.count("."), digits.count(",")
    if dots and commas:
        decimal = "." if digits.rfind(".") > digits.rfind(",") else ","
        digits = digits.replace("," if decimal == "." else ".", "").replace(decimal, ".")
    elif dots + commas > 1 or (grouping and re.fullmatch(r"\d+[.,]\d{3}", digits)):
        digits = digits.replace(".", "").replace(",", "")
    else:
        digits = digits.replace(",", ".")
    return float(digits)


def _seconds(compact: str) -> float | None:
    clock = re.fullmatch(r"(?:(\d+):)?(\d+):(\d{1,2}(?:[.,]\d+)?)", compact)
    if clock:
        hours, minutes, seconds = clock.groups()
        return int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds.replace(",", "."))
    parts = re.findall(r"(\d+(?:[.,]\d+)?)([a-z]*)", compact)
    if "".join(n + unit for n, unit in parts) != compact:
        return None
    if len(parts) == 1 and not parts[0][1]:
        return float(parts[0][0].replace(",", "."))
    if not all(unit in _TIME_UNITS for _, unit in parts):
        return None
    return sum(float(n.replace(",", ".")) * _TIME_UNITS[unit] for n, unit in parts)


def parse_value(name: str, text: str) -> float | None:
    """The value of one metric as shown or exported, or None when it cannot be read."""
    compact = re.sub(r"\s+|%", "", _ascii(text))
    compact = re.sub(r"^(?:vnd|d)(?=\d)", "", compact)  # a currency written before the amount
    if name == "avg_watch_seconds":
        return _seconds(compact)
    found = re.fullmatch(r"([0-9][0-9.,]*)([a-z]*)", compact)
    if found is None:
        return None
    digits, suffix = found.groups()
    if suffix in {"d", "vnd"}:
        suffix = ""
    if suffix and suffix not in _MULTIPLIERS:
        return None
    grouping = name not in PERCENTS and not suffix
    value = _plain_number(digits, grouping) * _MULTIPLIERS.get(suffix, 1)
    return float(round(value)) if name in COUNTS else value


def tiktok_video_id(url: str) -> str | None:
    found = _TIKTOK_ID.search(urlsplit(url.strip()).path)
    return found.group(1) if found else None


def same_url(url: str) -> str:
    """An address without its query, fragment or trailing slash, to compare two links."""
    parts = urlsplit(url.strip())
    return f"{parts.netloc.lower().removeprefix('www.')}{parts.path.rstrip('/')}"


@dataclass
class Reading:
    """What was read: which labels matched a metric, which were ignored, and the rows."""

    matched: dict[str, str] = field(default_factory=dict)
    ignored: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)


def _columns(labels: list[str]) -> tuple[dict[int, str], dict[str, str], list[str]]:
    """Column index -> field for the first label of each field; later duplicates are ignored."""
    columns: dict[int, str] = {}
    matched: dict[str, str] = {}
    ignored: list[str] = []
    for index, label in enumerate(labels):
        target = field_of(label)
        if target is None or target in columns.values():
            if label.strip():
                ignored.append(label.strip())
            continue
        columns[index] = target
        matched[label.strip()] = target
    return columns, matched, ignored


def _fits(name: str, value: float) -> bool:
    if name in COUNTS:
        return value <= _MAX_COUNT
    if name in PERCENTS:
        return value <= _MAX_PERCENT
    return value <= (_MAX_SECONDS if name == "avg_watch_seconds" else _MAX_GMV)


def _row(columns: dict[int, str], cells: list[str]) -> dict[str, Any]:
    row: dict[str, Any] = {"post_url": None, "video_id": None, "metrics": {}}
    for index, target in columns.items():
        cell = cells[index].strip() if index < len(cells) else ""
        if target == "post_url":
            row["post_url"] = cell or None
        elif target == "video_id":
            row["video_id"] = re.sub(r"\D", "", cell) or None
        elif (value := parse_value(target, cell)) is not None and _fits(target, value):
            row["metrics"][target] = value
    if row["video_id"] is None and row["post_url"]:
        row["video_id"] = tiktok_video_id(row["post_url"])
    return row


def read_export(text: str) -> Reading:
    """Read a CSV export (comma, semicolon or tab separated): one row per post."""
    text = text.lstrip("﻿")
    try:
        dialect: Any = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    try:
        lines = [
            line for line in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in line)
        ]
    except csv.Error as error:
        raise ValueError(f"This is not a CSV file this tool can read: {error}") from error
    if not lines:
        return Reading()
    columns, matched, ignored = _columns(lines[0])
    rows = []
    for number, cells in enumerate(lines[1 : _MAX_ROWS + 1], start=2):
        rows.append({**_row(columns, cells), "line": number})
    return Reading(matched, ignored, rows)


def read_labels(pairs: list[tuple[str, str]]) -> Reading:
    """Read label and value pairs shown on one post's analytics page."""
    columns, matched, ignored = _columns([label for label, _ in pairs])
    row = _row(columns, [value for _, value in pairs])
    return Reading(matched, ignored, [row])
