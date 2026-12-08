"""The "Ready to post?" checklist of a finished output: plain checks, no model call.

Each check is pass, warn or fail with a short reason and where to fix it. A fail is something
TikTok or the law asks for that is missing (no ad hashtag, a banned word, no AI mark, a duplicate);
a warn is a weaker signal for views. The checklist never blocks a download, like the originality
guard it reads (from its stored fingerprints: nothing is computed again here).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .disclosure import AD_HASHTAG, flagged
from .dubbing import WORDS_PER_SECOND
from .posting import search_problems

PASS, WARN, FAIL = "pass", "warn", "fail"
READY, READY_WITH_WARNINGS, FIX_FIRST = "Ready", "Ready with warnings", "Fix first"
HASHTAGS_MIN, HASHTAGS_MAX = 3, 5
HOOK_SECONDS = 4.0  # the hook should be said in about 3 seconds
# Promised effects a first shot should not open with; the banned words of config/flagged_words.json
# (100%, cam kết, chữa khỏi, ...) are checked there as well
EFFECT_CLAIMS = ("trắng da sau", "hết mụn", "đảm bảo", "chữa", "khỏi", "biến mất sau")
_WRITE_PACKAGE = "Write the caption and hashtags"
# (start of the problem from search_problems, check id, label, step that fixes it, where)
_PHRASE_PLACES = (
    ("Shot 1", "keyword_shot", "Search phrase in shot 1", "idea", "Edit shot 1 in the script"),
    ("The first sentence", "keyword_captions", "Search phrase in the captions", None, "Captions"),
    ("The cover text", "keyword_cover", "Search phrase in the cover text", None, "Cover text"),
    ("The pinned comment", "keyword_pinned", "Search phrase in the pinned comment", None, "Pinned comment"),
)  # fmt: skip


@dataclass
class Context:
    """What the checks read about one output."""

    kind: str  # video, hook, silent, reply, photos or dub
    package: dict[str, Any] | None = None  # the posting package; None before it is written
    built: dict[str, Any] = field(default_factory=dict)  # video.json of the output
    first_line: str = ""  # what the first shot says (the hook line for a hook variant)
    first_text: str = ""  # the first shot's text on screen
    flagged_found: list[dict[str, Any]] = field(default_factory=list)  # {"where", "words"}
    has_cover: bool = False
    covers: dict[str, Any] | None = None  # the cover variants and the one picked
    originality: dict[str, Any] | None = None  # the stored verdict; None when not compared yet
    series: dict[str, Any] | None = None
    flagged_words: tuple[str, ...] = ()


def _check(
    name: str, label: str, status: str = PASS, reason: str = "", step: str | None = None,
    where: str = "",
) -> dict[str, Any]:  # fmt: skip
    return {
        "id": name,
        "label": label,
        "status": status,
        "reason": reason,
        "fix_step": step,
        "fix_where": where,
    }


def _tags(package: dict[str, Any] | None) -> list[str]:
    return [str(tag).lower() for tag in (package or {}).get("hashtags") or []]


def _where(items: list[dict[str, Any]]) -> str:
    return "; ".join(f"{item['where']} ({', '.join(item['words'])})" for item in items)


def _first_measured(built: dict[str, Any]) -> float | None:
    heard = (built.get("voice") or {}).get("speech_seconds") or {}
    return float(heard[min(heard, key=int)]) if heard else None


def _keywords(c: Context) -> list[dict[str, Any]]:
    package = c.package or {}
    if not package.get("search_keyword"):
        reason = "There is no search phrase" if c.package else "No caption and hashtags yet"
        return [_check("keyword", "Search phrase set", FAIL, reason, None, _WRITE_PACKAGE)]
    first = {"on_screen_text": c.first_text, "voiceover": c.first_line}
    problems = search_problems({"shots": [first]}, package)
    checks = [_check("keyword", "Search phrase set")]
    for start, name, label, step, where in _PHRASE_PLACES:
        found = [p for p in problems if p.startswith(start)]
        if name == "keyword_cover":
            found += [p for p in problems if p.startswith("The cover text is longer")]
        if found:
            checks.append(_check(name, label, WARN, "; ".join(found), step, where))
        else:
            checks.append(_check(name, label))
    return checks


def _hook_length(c: Context) -> dict[str, Any]:
    measured = _first_measured(c.built)
    seconds = measured or len(c.first_line.split()) / WORDS_PER_SECOND
    label = "Hook said in about 3 seconds"
    if seconds > HOOK_SECONDS:
        reason = f"The first line takes about {seconds:.1f} s to say"
        return _check(
            "hook_length", label, WARN, reason, "idea", "Shorten the first voice-over line"
        )
    return _check("hook_length", label, PASS, f"About {seconds:.1f} s")


def _first_text(c: Context) -> dict[str, Any]:
    label = "Text on screen in shot 1"
    if c.first_text.strip():
        return _check("first_text", label)
    return _check(
        "first_text", label, WARN, "Shot 1 has no text on screen", "idea", "Add text to shot 1"
    )


def _promised_effect(c: Context) -> dict[str, Any]:
    label, text = "Shot 1 shows a result, not a promise", f"{c.first_text} {c.first_line}"
    found = list(dict.fromkeys([*flagged(text, EFFECT_CLAIMS), *flagged(text, c.flagged_words)]))
    if found:
        return _check(
            "promised_effect", label, WARN, f"Shot 1 says: {', '.join(found)}", "idea",
            "Rewrite shot 1 to show what is visible",
        )  # fmt: skip
    return _check("promised_effect", label)


def _hashtags(package: dict[str, Any] | None) -> dict[str, Any]:
    label, tags = "3-5 hashtags with #quangcao", _tags(package)
    if package is None:
        return _check("hashtags", label, FAIL, "No caption and hashtags yet", None, _WRITE_PACKAGE)
    if AD_HASHTAG not in tags:
        return _check("hashtags", label, FAIL, "No #quangcao", None, "Caption and hashtags")
    if not HASHTAGS_MIN <= len(tags) <= HASHTAGS_MAX:
        reason = f"{len(tags)} hashtags; use {HASHTAGS_MIN} to {HASHTAGS_MAX}"
        return _check("hashtags", label, WARN, reason, None, "Caption and hashtags")
    return _check("hashtags", label, PASS, f"{len(tags)} hashtags")


def _banned_words(found: list[dict[str, Any]]) -> dict[str, Any]:
    label = "No banned words"
    if found:
        return _check(
            "banned_words", label, FAIL, _where(found), None, "Rewrite the text that says them"
        )
    return _check("banned_words", label)


def _cover(c: Context) -> dict[str, Any]:
    label, where = "Cover chosen", "Cover picker"
    picked = (c.covers or {}).get("picked")
    if picked:
        return _check("cover", label, PASS, f"Variant {picked} picked")
    if (c.covers or {}).get("variants"):
        return _check(
            "cover", label, WARN, "Cover variants are made but none is picked", None, where
        )
    if c.has_cover:
        return _check("cover", label, PASS, "The cover picture of the video")
    return _check("cover", label, FAIL, "There is no cover picture", None, where)


def _ai_mark(c: Context) -> dict[str, Any]:
    label, disclosure = "AI mark in the file", c.built.get("disclosure")
    if disclosure is None:
        reason = "Made before the mark was kept"
        return _check("ai_mark", label, WARN, reason, "images", "Make the video again")
    if not disclosure.get("ai_mark"):
        return _check(
            "ai_mark", label, FAIL, "The file has no AI mark", "images", "Make the video again"
        )
    if not disclosure.get("ad_label", True):
        return _check(
            "ai_mark", label, WARN, "The mark is in, but no ad label is on the picture", "images",
            "Install a font that draws Vietnamese, then make the video again",
        )  # fmt: skip
    return _check("ai_mark", label)


def _music(c: Context) -> dict[str, Any]:
    label, track = "Music licence known", c.built.get("music_track")
    if not track:
        return _check("music", label, PASS, "No music")
    if str(track.get("licence") or "unknown") == "unknown":
        reason = f"The licence of {track.get('title', 'the track')} is not known"
        return _check("music", label, WARN, reason, None, "Post the version without music")
    return _check("music", label, PASS, f"Licence {track['licence']}")


def _originality(result: dict[str, Any] | None) -> dict[str, Any]:
    label = "Not a duplicate of your other outputs"
    if result is None:
        return _check("originality", label, WARN, "Not compared yet; open the originality note")
    shown = result.get("en", result)  # the screen reads English; an older stored verdict has none
    fix = shown["fixes"][0] if shown["fixes"] else ""
    if result["level"] == "duplicate":
        return _check("originality", label, FAIL, shown["verdict"], None, fix)
    if result["level"] == "near":
        return _check("originality", label, WARN, shown["verdict"], None, fix)
    return _check("originality", label, PASS, shown["verdict"])


def _series(c: Context) -> dict[str, Any] | None:
    if not (c.series or {}).get("enabled"):
        return None
    label, where = "Series playlist set", "Series card"
    if not c.series["playlist_name"] or not (c.package or {}).get("playlist"):  # type: ignore[index]
        return _check("series", label, WARN, "The playlist name is not on this post", None, where)
    return _check("series", label, PASS, c.series["playlist_name"])  # type: ignore[index]


def product_checks(c: Context) -> list[dict[str, Any]]:
    """The checks that apply to one output of a product: a reply has no posting package of its
    own, the silent version and a photo post have no voice, and a photo post no file mark."""
    checks: list[dict[str, Any]] = []
    if c.kind != "reply":
        checks += _keywords(c)
        checks.append(_hashtags(c.package))
    if c.kind in ("video", "hook"):
        checks.append(_hook_length(c))
    if c.kind in ("video", "hook", "silent"):
        checks += [_first_text(c), _promised_effect(c)]
    checks.append(_banned_words(c.flagged_found))
    if c.kind != "photos":
        checks += [_cover(c), _ai_mark(c), _music(c)]
    checks.append(_originality(c.originality))
    series = _series(c)
    if series and c.kind != "reply":
        checks.append(series)
    return checks


def dub_checks(
    record: dict[str, Any], flagged_found: list[dict[str, Any]], originality: dict[str, Any] | None,
    has_cover: bool,
) -> list[dict[str, Any]]:  # fmt: skip
    """The checks of a dubbed video, from its stored record."""
    package, segments = record["package"] or {}, record["segments"] or []
    credit, captions = package.get("credit") or "", package.get("captions") or []
    own = float(record["own_seconds"] or 0)
    checks = [_check("rights", "Rights to reuse confirmed", PASS, "Confirmed when it was uploaded")]
    if credit and captions and all(credit in caption for caption in captions):
        checks.append(_check("credit", "Source credit in the captions", PASS, credit))
    else:
        checks.append(
            _check(
                "credit", "Source credit in the captions", FAIL, "A caption lacks the credit line",
                None, "Dub again to write the captions",
            )
        )  # fmt: skip
    if own:
        checks.append(_check("own_part", "Your own part added", PASS, f"{own:.0f} s"))
    else:
        checks.append(
            _check(
                "own_part", "Your own part added", FAIL,
                "A video with only a new voice counts as not original", None, "Add your own part above",
            )
        )  # fmt: skip
    checks += [_hashtags(package or None), _banned_words(flagged_found)]
    if segments:
        checks.append(_check("transcript", "Transcript exists", PASS, f"{len(segments)} lines"))
    else:
        checks.append(_check("transcript", "Transcript exists", FAIL, "There are no lines"))
    if package.get("too_fast_pieces"):
        pieces = ", ".join(str(n) for n in package["too_fast_pieces"])
        checks.append(
            _check(
                "pace",
                "Lines fit their time",
                WARN,
                f"Lines {pieces} are read too fast",
                None,
                "Shorten those lines",
            )  # fmt: skip
        )
    if (package.get("disclosure") or {}).get("ai_mark"):
        checks.append(_check("ai_mark", "AI mark in the file"))
    else:
        checks.append(_check("ai_mark", "AI mark in the file", FAIL, "The file has no AI mark"))
    if has_cover:
        checks.append(_check("cover", "Cover picture"))
    else:
        checks.append(_check("cover", "Cover picture", FAIL, "There is no cover picture"))
    checks.append(_originality(originality))
    return checks


def summarize(checks: list[dict[str, Any]]) -> dict[str, Any]:
    """The checks with the overall verdict and how many passed, warned and failed."""
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in (PASS, WARN, FAIL)}
    verdict = FIX_FIRST if counts[FAIL] else READY_WITH_WARNINGS if counts[WARN] else READY
    return {"verdict": verdict, "counts": counts, "checks": checks}


def checklist_line(result: dict[str, Any]) -> str:
    """The verdict as a line of the posting checklist, in Vietnamese."""
    counts = result["counts"]
    label = {READY: "Sẵn sàng đăng", READY_WITH_WARNINGS: "Sẵn sàng, còn cảnh báo"}.get(
        result["verdict"], "Sửa trước khi đăng"
    )
    todo = [c["label"] for c in result["checks"] if c["status"] != PASS]
    tail = f" Cần xem: {', '.join(todo)}." if todo else ""
    return (
        f"Kiểm tra trước khi đăng: {label} ({counts[PASS]} đạt, {counts[WARN]} cảnh báo, "
        f"{counts[FAIL]} lỗi).{tail}"
    )
