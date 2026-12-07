"""Find the stretches of a LIVE recording that talk about a collected product.

Plain code on the time-stamped transcript, no model and no score that claims to predict views. A
product is "talked about" where its name, or words that belong to its title alone, are said again
and again. Neighbouring mentions are merged into a window of 20 to 60 seconds, the window starts and
ends at sentence boundaries of the transcript, and windows are ranked by how much of their speech is
about the product. Matching ignores case and Vietnamese tone marks, since a transcript may spell a
brand either way.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .dubbing import Segment

MIN_SECONDS = 20.0
MAX_SECONDS = 60.0
MERGE_GAP = 20.0  # mentions closer than this belong to the same stretch
JOIN_GAP = 4.0  # a longer pause is not bridged when a window grows to finish a sentence
MIN_MENTIONS = 2  # "said repeatedly"
MIN_DENSITY = 1.0  # mentions per 100 words
MIN_SPEECH = 0.5  # share of the window in which somebody speaks
MAX_FILLER = 0.5  # share of the words that are filler
MIN_CONTENT_WORDS = 20
_SENTENCE_END = (".", "?", "!", "…")
# Words that say nothing about a product, folded (no tone marks): function words and the generic
# nouns of a title ("nữ", "chính hãng", "combo")
_GENERIC_WORDS = """
cho va cua voi cac nhung mot hai ba bon nam sau bay tam chin muoi la co khong duoc nay do kia
nu be loai moi chinh hang combo set size mau ban hot sale gia re tot dep free ship cao cap
the bo hop goi tui chai tuyp cai chiec gram ml kg cm pcs sp shop tiktok an toan nhap khau
gia dinh phien
"""
_FILLER_WORDS = "da vang uh um uhm u a o oi alo ok oke okay hello hi chao nhe nha nhi ha hen roi"
_GENERIC = frozenset(_GENERIC_WORDS.split())
_FILLER = frozenset(_FILLER_WORDS.split())
# A Vietnamese syllable without tone marks: [initial] vowels [final]. A word of a title that is
# none (a brand, a model such as "SPF50") names the product by itself; one that is a plain syllable
# ("nắng", "khoác") is an everyday word and only counts inside a pair of title words.
_SYLLABLE = re.compile(
    r"(ngh|ng|nh|gh|kh|ch|gi|th|tr|ph|qu|[bcdghklmnpqrstvx])?[aeiouy]+(ng|nh|ch|[cmnpt])?"
)


@dataclass(frozen=True)
class Product:
    product_id: str
    title: str


@dataclass(frozen=True)
class Candidate:
    product_id: str | None
    title: str
    start: float
    end: float
    mentions: int  # how many times the product is named
    density: float  # mentions per 100 words said in the window
    share: float  # share of the window's sentences that name the product
    text: str  # the transcript of the window, for a person to judge


def fold(text: str) -> list[str]:
    """Words in lowercase without tone marks ("Áo khoác" -> ["ao", "khoac"])."""
    plain = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    stripped = "".join(c for c in plain if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", stripped)


def _terms(
    products: Sequence[Product],
) -> dict[str, tuple[frozenset[str], frozenset[tuple[str, str]]]]:
    """For each product the single words and the pairs of neighbouring words that identify it:
    from its title, left out when generic or when more than a quarter of the products share
    them (with one product, none is left out for that reason). A single word identifies a product
    only when it is not an everyday Vietnamese syllable."""
    titles = {p.product_id: fold(p.title) for p in products}
    words: dict[str, set[str]] = {}
    pairs: dict[tuple[str, str], set[str]] = {}
    for product_id, tokens in titles.items():
        for token in tokens:
            words.setdefault(token, set()).add(product_id)
        for pair in zip(tokens, tokens[1:], strict=False):
            pairs.setdefault(pair, set()).add(product_id)
    limit = max(1, len(products) // 4)
    found = {}
    for product_id, tokens in titles.items():
        single = frozenset(
            t
            for t in tokens
            if len(t) >= 3
            and t not in _GENERIC
            and not _SYLLABLE.fullmatch(t)
            and len(words[t]) <= limit
        )
        double = frozenset(
            pair
            for pair in zip(tokens, tokens[1:], strict=False)
            if not set(pair) & _GENERIC and len(pairs[pair]) <= limit
        )
        found[product_id] = (single, double)
    return found


def count_mentions(
    tokens: Sequence[str], single: frozenset[str], double: frozenset[tuple[str, str]]
) -> int:
    """How many times the words say the product; neighbouring matching words count once."""
    count, position, last_end = 0, 0, -1
    while position < len(tokens):
        if position + 1 < len(tokens) and (tokens[position], tokens[position + 1]) in double:
            size = 2
        elif tokens[position] in single:
            size = 1
        else:
            position += 1
            continue
        if position != last_end:
            count += 1
        position += size
        last_end = position
    return count


def _ends_sentence(text: str) -> bool:
    return text.rstrip().endswith(_SENTENCE_END)


class _Transcript:
    """The sentences of the recording in time order, with the arithmetic windows need."""

    def __init__(self, segments: Iterable[Segment]) -> None:
        self.segments = sorted((s for s in segments if s.text.strip()), key=lambda s: s.start)
        self.tokens = [fold(s.text) for s in self.segments]

    def span(self, low: int, high: int) -> float:
        return self.segments[high].end - self.segments[low].start

    def gap(self, before: int, after: int) -> float:
        return self.segments[after].start - self.segments[before].end

    def snap(self, low: int, high: int) -> tuple[int, int]:
        """Widen the window to whole sentences: a sentence the transcript broke in two is kept
        together while the pause between the halves is short and the window stays short."""
        n = len(self.segments)
        while (
            high + 1 < n
            and not _ends_sentence(self.segments[high].text)
            and self.gap(high, high + 1) <= JOIN_GAP
            and self.span(low, high + 1) <= MAX_SECONDS
        ):
            high += 1
        while (
            low > 0
            and not _ends_sentence(self.segments[low - 1].text)
            and self.gap(low - 1, low) <= JOIN_GAP
            and self.span(low - 1, high) <= MAX_SECONDS
        ):
            low -= 1
        return low, high

    def grow(self, low: int, high: int) -> tuple[int, int]:
        """Add the nearest neighbouring sentences until the window is long enough."""
        n = len(self.segments)
        while self.span(low, high) < MIN_SECONDS:
            after = (
                self.gap(high, high + 1)
                if high + 1 < n and self.span(low, high + 1) <= MAX_SECONDS
                else None
            )
            before = (
                self.gap(low - 1, low)
                if low > 0 and self.span(low - 1, high) <= MAX_SECONDS
                else None
            )
            if after is not None and after <= JOIN_GAP and (before is None or after <= before):
                high += 1
            elif before is not None and before <= JOIN_GAP:
                low -= 1
            else:
                break
        return low, high

    def text(self, low: int, high: int) -> str:
        return " ".join(" ".join(s.text.split()) for s in self.segments[low : high + 1])


def _stretches(transcript: _Transcript, hits: list[int]) -> list[tuple[int, int]]:
    """Index ranges of sentences that hold mentions: neighbouring mentions are merged, and a
    stretch longer than the longest window is cut where it holds the most mentions."""
    remaining = [i for i, count in enumerate(hits) if count]
    ranges = []
    while remaining:
        cluster = [remaining[0]]
        for index in remaining[1:]:
            if transcript.gap(cluster[-1], index) > MERGE_GAP:
                break
            cluster.append(index)
        remaining = remaining[len(cluster) :]
        low, high = cluster[0], cluster[-1]
        if transcript.span(low, high) <= MAX_SECONDS:
            ranges.append((low, high))
            continue
        best = None
        for start in cluster:
            last = max(
                (
                    i
                    for i in range(start, cluster[-1] + 1)
                    if transcript.span(start, i) <= MAX_SECONDS
                ),
                default=start,
            )
            total = sum(hits[start : last + 1])
            if best is None or total > best[0]:
                best = (total, start, last)
        assert best is not None
        _, first, last = best
        ranges.append((first, last))
        remaining = sorted(i for i in cluster if not first <= i <= last) + remaining
    return ranges


def _speech_share(transcript: _Transcript, low: int, high: int) -> float:
    spoken = sum(s.end - s.start for s in transcript.segments[low : high + 1])
    return spoken / max(transcript.span(low, high), 0.001)


def _filler_share(transcript: _Transcript, low: int, high: int) -> tuple[float, int]:
    tokens = [t for words in transcript.tokens[low : high + 1] for t in words]
    filler = sum(1 for t in tokens if t in _FILLER)
    return filler / max(len(tokens), 1), len(tokens) - filler


def find_candidates(segments: Iterable[Segment], products: Sequence[Product]) -> list[Candidate]:
    """The windows of the recording that talk about a product, best first inside each product."""
    transcript = _Transcript(segments)
    if not transcript.segments:
        return []
    terms = _terms([p for p in products if fold(p.title)])
    titles = {p.product_id: p.title for p in products}
    found: list[Candidate] = []
    for product_id, (single, double) in terms.items():
        hits = [count_mentions(tokens, single, double) for tokens in transcript.tokens]
        windows = []
        for low, high in _stretches(transcript, hits):
            low, high = transcript.snap(low, high)
            low, high = transcript.grow(low, high)
            low, high = transcript.snap(low, high)
            windows.append((low, high))
        kept: list[Candidate] = []
        for low, high in windows:
            mentions = sum(hits[low : high + 1])
            words = sum(len(t) for t in transcript.tokens[low : high + 1])
            filler, content = _filler_share(transcript, low, high)
            density = mentions / max(words, 1) * 100
            if (
                not MIN_SECONDS <= transcript.span(low, high) <= MAX_SECONDS
                or mentions < MIN_MENTIONS
                or density < MIN_DENSITY
                or _speech_share(transcript, low, high) < MIN_SPEECH
                or filler > MAX_FILLER
                or content < MIN_CONTENT_WORDS
            ):
                continue
            talking = sum(1 for count in hits[low : high + 1] if count)
            kept.append(
                Candidate(
                    product_id=product_id,
                    title=titles[product_id],
                    start=transcript.segments[low].start,
                    end=transcript.segments[high].end,
                    mentions=mentions,
                    density=round(density, 2),
                    share=round(talking / (high - low + 1), 2),
                    text=transcript.text(low, high),
                )
            )
        found += _without_overlaps(kept)
    return sorted(found, key=lambda c: (c.title, -c.density, c.start))


def _without_overlaps(windows: list[Candidate]) -> list[Candidate]:
    """Keep the better ranked of two windows of one product that share some seconds."""
    kept: list[Candidate] = []
    for window in sorted(windows, key=lambda c: (-c.density, -c.mentions, c.start)):
        if all(window.end <= other.start or window.start >= other.end for other in kept):
            kept.append(window)
    return kept


def window_text(segments: Iterable[Segment], start: float, end: float) -> str:
    """What is said between two times: the sentences that are mostly inside them."""
    return " ".join(
        " ".join(s.text.split())
        for s in sorted(segments, key=lambda s: s.start)
        if s.text.strip() and min(s.end, end) - max(s.start, start) >= (s.end - s.start) / 2
    )
