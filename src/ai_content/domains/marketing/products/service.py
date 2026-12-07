"""Ingest browser captures and export collected products."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import unicodedata
import uuid
import zipfile
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlsplit

from baml_py.baml_py import BamlError
from loguru import logger
from openpyxl import Workbook
from openpyxl.styles import Font

from ai_content.domains.marketing.creative_knowledge.models import (
    KnowledgeAuthority,
    KnowledgeStage,
)
from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService
from ai_content.platform.ai_usage import (
    AIUsageCompletion,
    AIUsageFailure,
    AIUsageStart,
    AIUsageTracker,
)

from .briefing import (
    BriefUnavailable,
    ContentBriefWriter,
    earlier_videos,
    product_facts,
    reference_note,
    reference_search_text,
)
from .captions import Cue, line_cues, spoken_cues
from .carousel import MAX_SLIDES, MIN_SLIDES, render_slide
from .clip_check import ClipChecker
from .clips import (
    CLIP_SECONDS,
    ClipGenerationError,
    StitchClip,
    StitchUnavailable,
    VideoClient,
    caption_font,
    caption_measure,
    clip_frames,
    clip_seconds_for,
    cover_frame,
    find_bgm,
    music_licence,
    shot_seconds,
    still_tail_seconds,
    stitch,
    swap_audio,
    video_seconds,
)
from .costs import cost_ledger
from .covers import choose_shots, render_cover
from .disclosure import disclose, flagged, posting_checklist, with_ad_hashtag
from .embedding import ImageEmbedder, cosine, dhash, download_images, hamming
from .hooks import HookWriter, usable_hooks
from .identity import PIN_SIZE_DIR, media_source_fingerprint
from .image_review import ReferenceImageReviewer
from .jumpcuts import zoom_windows
from .keyframe_check import KeyframeChecker
from .keyframes import (
    KEEP_SKIN_NOTE,
    KeyframeGenerationError,
    KeyframeGenerator,
    fetch_images,
    story_note,
)
from .knowledge import approved_rules, propose_feedback
from .media import MediaDownloadReport, download_product_media
from .media_store import MediaStore, RemoteMedia
from .originality import OutputDraft
from .parsing import (
    category_from_page_url,
    is_feed_url,
    is_product_url,
    junk_reason,
    parse_feed_payload,
    parse_product_page,
)
from .posting import (
    CROSS_POST_CHECKLIST,
    TIKTOK_HASHTAGS,
    PostingPackageWriter,
    add_series,
    cross_posts,
    search_problems,
)
from .preflight import Context, product_checks, summarize
from .projects import next_stage, product_of
from .reference_ad import AdAnalyzer, ReferenceAdUnavailable
from .reference_picker import ReferencePickerError, ShotReferencePicker
from .references import GENERAL_TYPE, ProfileGenerationError, ReferenceProfile
from .replies import (
    REPLY_SHOTS,
    ReplyWriter,
    answer_lines,
    answer_problems,
    clean_question,
    script_of,
)
from .repositories import ProductRepository
from .reviews import MAX_REVIEW_CHARS, ReviewMiner, checked_themes, split_reviews
from .series import default_playlist, earlier_parts, series_parts
from .shortening import VoiceShortener, words_that_fit
from .shot_alignment import ShotAligner
from .silent import SILENT_VARIANT, scene_cue, scene_text
from .speech import (
    DEFAULT_VOICE,
    MAX_SPEEDUP,
    VOICES,
    Reading,
    SpeechClient,
    SpeechError,
    make_voiceover,
    spoken_seconds,
)
from .stickers import render_stickers, sticker_lines, sticker_start, stickers_by_shot
from .subtitles import srt_document
from .text_embedding import TextEmbedder, TextEmbeddingError
from .word_timing import MISREAD_BELOW, word_starts

# filter_genai asks Pinterest to show fewer AI pictures, whatever the account setting is
_PINTEREST_SEARCH = "https://www.pinterest.com/search/pins/?filter_genai=true&q="


def _duplicate_similarity() -> float:
    """Embedding similarity from which two images count as the same one (AIC_DUPLICATE_SIMILARITY)."""
    try:
        return min(max(float(os.environ.get("AIC_DUPLICATE_SIMILARITY", "0.80")), 0.5), 0.99)
    except ValueError:
        return 0.80


DUPLICATE_COSINE = _duplicate_similarity()
DUPLICATE_HAMMING = 4
KEYFRAME_CONCURRENCY = 3
CLIP_CHECK_PHOTOS = 4
STILL_TAIL_NOTE_SECONDS = 1.0  # a clip that ends this long without motion is noted in the run log
# Few inputs keep the face accurate: with many pictures the model loses the person among them
PERSONA_PHOTOS_PER_SHOT = 3
PRODUCT_PHOTOS_PER_SHOT = 3
# The check sees more of the product than the image model, so it can catch what the
# photos sent to the model do not show
KEYFRAME_CHECK_PHOTOS = 4
# Rules that ask for clearer skin than the person has; a product for the skin must not follow them
SKIN_RETOUCH_RULES = frozenset({"product-ad-clear-skin"})
# The voice-over is added later, so the picture only has to look right: a talking shot shows
# natural subtle speaking without exaggerated mouth movements, a narrated shot keeps lips closed.
_DELIVERY_RULE = {
    True: (
        "The person speaks naturally to the camera, subtle and gentle lip movement, "
        "relaxed facial expression, mouth does not open wide, no exaggerated mouth shapes. "
        "The lips move in exact sync with the spoken Vietnamese: every syllable gets its own "
        "matching mouth shape at the moment it is said, the lips close on b, m and p sounds and "
        "round on o and u vowels, and the mouth rests the moment a pause begins."
    ),
    False: "Nobody speaks: lips stay closed or relaxed, no lip movement.",
}
_NO_PERSON_VIDEO = (
    "No person appears in the picture: no face and no body, only the product, the place and, "
    "when needed, hands. "
)
VIDEO_LENGTHS = (15, 30, 45, 60, 75, 90)
_WORK_FOLDERS = ("keyframes", "clips", "videos", "photos")  # the media made from a script
PERSONA_FOLDER = "persona"  # the photos of the people a video can follow, one folder each
PEOPLE_FILE = f"{PERSONA_FOLDER}/people.json"  # their names, photos and which one is the default
_STALE_IMAGE = "The script of this scene changed after its image was made"
_STALE_CLIP = "The script of this scene changed after it was filmed"
# Kept as the problem of an image or clip whose AI check could not run, so a person looks at it
NOT_CHECKED = "Not checked: the AI check could not run"
AI_LABEL_REMINDER = "Video này do AI tạo. Hãy bật nhãn nội dung do AI tạo khi đăng lên TikTok."
_TALKING_OPENING = (
    "The opening scene shows the person speaking, so its words come from the filmed clip "
    "and another hook cannot be read over it"
)
KEYFRAME_REVIEW_STATUSES = frozenset({"approved", "ready", "rejected"})
BRIEF_FIELDS = (
    "title",
    "product_variant",
    "script",
    "scene",
    "product_placement",
    "product_size",
    "selling_angle",
    "target_audience",
    "search_keyword",
    "style",
    "colors",
    "shots",
    "shot_references",
)


SCREEN_BATCH = 20  # pictures reviewed before progress is reported
REFERENCE_CANDIDATES = 5  # pictures a model compares for one shot
CHECK_SECONDS = 90  # the check only advises, so a person never waits longer than this for it


def _scaled(scores: dict[str, float]) -> dict[str, float]:
    """Scores moved to 0..1, so two kinds of similarity can be added."""
    if not scores:
        return {}
    low, high = min(scores.values()), max(scores.values())
    return {
        key: (value - low) / (high - low) if high > low else 0.0 for key, value in scores.items()
    }


def _product_photo_urls(brief: dict[str, Any], detail: dict[str, Any]) -> list[str]:
    """The product photos the brief picked; the first photos of the product if it picked none."""
    urls = brief.get("product_photo_urls") or [u for u in detail.get("images") or [] if u]
    return urls


def _changed(old: dict[str, Any], new: dict[str, Any], *fields: str) -> bool:
    """Whether any of the fields of a scene differ, ignoring line breaks and extra spaces."""
    return any(
        " ".join(str(old.get(f) or "").split()) != " ".join(str(new.get(f) or "").split())
        for f in fields
    )


def _clean_pins(pins: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Keep distinct images served from the Pinterest CDN."""
    cleaned: dict[str, dict[str, str]] = {}
    for pin in pins:
        url = str(pin.get("image_url") or "")
        parsed = urlsplit(url)
        title = str(pin.get("title") or "")
        if (parsed.hostname or "").endswith("pinimg.com") is False:
            continue
        image_id = media_source_fingerprint(url)
        cleaned.setdefault(
            image_id,
            {
                "image_id": image_id,
                "image_url": parsed._replace(
                    path=PIN_SIZE_DIR.sub("/736x/", parsed.path, 1)
                ).geturl(),
                "pin_url": str(pin.get("pin_url") or ""),
                "title": title,
            },
        )
    return list(cleaned.values())


VOICEOVER_TYPES = {
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mp4": "m4a",
}


def _reviews_file(product_id: str) -> str:
    """Where the themes found in a product's reviews are kept; they outlive its scripts."""
    return f"reviews/{product_id}.json"


def _photo_file(product_id: str, name: str) -> str:
    """A file of a product's photo post: its slides and post.json."""
    return f"photos/{product_id}/{name}"


def _replies_file(product_id: str) -> str:
    """The answers to viewers' comments, kept beside the main video."""
    return f"videos/{product_id}/replies.json"


# The same video with the voice and sound effects but no background music, so the music can be
# picked in TikTok, from its Commercial Music Library for a business account
NO_MUSIC_VIDEO = "video_no_music.mp4"
# Subtitles of the voice-over next to the video, and the cover variants with the one picked
SUBTITLES_FILE = "subtitles.srt"
COVERS_FOLDER = "covers"
# The silent version in the posting zip, and the posting step that says when to post it
SILENT_ZIP_NAME = "video_silent.mp4"
SILENT_ZIP_NO_MUSIC = "video_silent_no_music.mp4"
SILENT_STEP = (
    f"Bản im lặng ({SILENT_ZIP_NAME}) không có giọng đọc, chỉ có chữ và nhạc, cho người xem tắt "
    "tiếng. Nó dùng lại các clip của video chính: đăng vào ngày khác, đừng đăng cả hai trong cùng "
    "một ngày."
)


def video_folder(product_id: str, variant: str = "") -> str:
    """Where a product's video files live; a hook variant keeps its own files in a sub-folder."""
    return f"videos/{product_id}" + (f"/{variant}" if variant else "")


def find_voiceover(media_root: Path, product_id: str, variant: str = "") -> Path | None:
    """The voice-over file kept beside the stitched video, if there is one."""
    folder = Path(media_root) / video_folder(product_id, variant)
    return next(
        (p for ext in VOICEOVER_TYPES.values() if (p := folder / f"voiceover.{ext}").is_file()),
        None,
    )


class KeyframeUnavailable(RuntimeError):
    """Keyframes cannot be made yet; the message says what to do first."""


_KEEP_PERSON = (
    "Keep the same person (face, teeth, clothes, body proportions; the hair may move naturally) and "
    "the product's exact shape, color and details in every frame; do not add, remove or change "
    "objects. "
)
_KEEP_PRODUCT = (
    "Keep the product's exact shape, color and details in every frame; do not add, remove or "
    "change objects. "
)
_NO_ARTIFACTS = (
    "One continuous take with no cuts or dissolves. No morphing, warping, flicker or ghosting, no extra, missing or fused fingers or limbs, "
    "no watermark, and no icon, symbol, logo or graphic drawn on the picture, even when the "
    "words mention a cart or a link. "
)


def _clip_prompt(shot: dict[str, Any], with_person: bool, fix: str = "") -> str:
    """What the video model is told to film for one shot.

    `fix` is what the quality check found wrong in the last version of this clip; it is asked
    to be fixed and nothing else changed.
    """
    if str(shot.get("delivery") or "narrated") == "talking":
        sound = (
            f"{_DELIVERY_RULE[True]} The person says in Vietnamese, in one go: "
            f'"{shot.get("voiceover") or ""}". '
            "Audio: clear spoken Vietnamese dialogue at a steady pace, no background music, no text on screen."
        )
    else:
        sound = (
            f"{_DELIVERY_RULE[False]} Audio: no sound, no dialogue, no music, no text on screen."
        )
    return (
        f"{shot.get('motion_prompt') or 'Slow gentle camera push-in.'} "
        f"{_KEEP_PERSON if with_person else _KEEP_PRODUCT}{_NO_ARTIFACTS}"
        "Natural, unhurried pace: movement at normal real-life speed and calm, steady camera moves, "
        "never slow motion. "
        f"{'' if with_person else _NO_PERSON_VIDEO}"
        f"{sound}"
        f"{f' Keep everything else as before and fix only this problem of the last version: {fix}' if fix else ''}"
    )


def _with_category(product: dict[str, Any]) -> dict[str, Any]:
    """The category of the page the product was collected from, else the first one of its page."""
    if product.get("category"):
        return product
    names = product.get("categories") or []
    plain = unicodedata.normalize("NFKD", str(names[0]).lower().replace("đ", "d")) if names else ""
    slug = re.sub(r"[^a-z0-9]+", "-", plain.encode("ascii", "ignore").decode()).strip("-")
    return {**product, "category": slug} if slug else product


class ProductCatalogService:
    # Every request makes its own service, so the clips being collected are kept for the process
    _collecting: set[tuple[str, int]] = set()

    def __init__(
        self,
        repository: ProductRepository,
        reviewer: ReferenceImageReviewer | None = None,
        briefer: ContentBriefWriter | None = None,
        embedder: ImageEmbedder | None = None,
        keyframer: KeyframeGenerator | None = None,
        checker: KeyframeChecker | None = None,
        videographer: VideoClient | None = None,
        poster: PostingPackageWriter | None = None,
        speaker: SpeechClient | None = None,
        remote_media: RemoteMedia | None = None,
        text_embedder: TextEmbedder | None = None,
        reference_picker: ShotReferencePicker | None = None,
        clip_checker: ClipChecker | None = None,
        knowledge: CreativeKnowledgeService | None = None,
        ad_analyzer: AdAnalyzer | None = None,
        voice_shortener: VoiceShortener | None = None,
        shot_aligner: ShotAligner | None = None,
        usage: AIUsageTracker | None = None,
        flagged_words: tuple[str, ...] = (),
        hook_writer: HookWriter | None = None,
        review_miner: ReviewMiner | None = None,
        prices: dict[str, int] | None = None,
        reply_writer: ReplyWriter | None = None,
        winning_hint: Callable[[], Awaitable[str]] | None = None,
    ) -> None:
        self._winning_hint = winning_hint
        self._prices = prices or {}
        self._hook_writer = hook_writer
        self._reply_writer = reply_writer
        self._review_miner = review_miner
        self._flagged_words = flagged_words
        self._usage = usage
        self._voice_shortener = voice_shortener
        self._shot_aligner = shot_aligner
        self._ad_analyzer = ad_analyzer
        self._repository = repository
        self._reviewer = reviewer
        self._briefer = briefer
        self._embedder = embedder
        self._keyframer = keyframer
        self._checker = checker
        self._videographer = videographer
        self._poster = poster
        self._speaker = speaker
        self._remote_media = remote_media
        self._text_embedder = text_embedder
        self._reference_picker = reference_picker
        self._clip_checker = clip_checker
        self._knowledge = knowledge

    async def learn_from_reference_ad(self, content: bytes) -> list[dict[str, str]]:
        """Describe how an example ad is built and propose that as rules for a human to approve.

        The video is analysed from a temporary file and never kept.
        """
        if self._ad_analyzer is None or self._knowledge is None:
            raise KeyframeUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        with tempfile.TemporaryDirectory() as scratch:
            video = Path(scratch) / "example_ad"
            video.write_bytes(content)
            try:
                rules = await self._ad_analyzer.analyze(video)
            except ReferenceAdUnavailable as error:
                raise KeyframeUnavailable(str(error)) from error
        if not rules:
            raise KeyframeUnavailable("The AI model could not describe that ad; try again")
        items = [
            await propose_feedback(
                self._knowledge,
                product_id="reference-ad",
                text=rule,
                contributor="reference-ad",
                authority=KnowledgeAuthority.EXTERNAL,
                asset_type="brief",
                once=True,
            )
            for rule in rules
        ]
        return [
            {"knowledge_id": item.knowledge_id, "text": item.content, "status": item.status.value}
            for item in items
        ]

    async def ingest(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Store whatever a captured page or feed response contains."""
        kind = payload.get("kind")
        url = str(payload.get("url") or "")
        if kind == "page" and is_product_url(url):
            detail = parse_product_page(str(payload.get("html") or ""), url)
            if detail is None:
                return {"stored": "ignored", "reason": "no product data in page"}
            await self._repository.upsert_detail(detail)
            return {"stored": "detail", "product_id": detail["product_id"]}
        if kind == "json" and is_feed_url(url):
            items = parse_feed_payload(str(payload.get("body") or ""))
            if not items:
                logger.warning("A product feed answered with no product we can read: {}", url[:120])
            category = category_from_page_url(str(payload.get("page_url") or ""))
            for item in items if category else []:
                item["category"] = category
            count = await self._repository.upsert_listing(items) if items else 0
            return {"stored": "listing", "count": count}
        if kind == "pinterest":
            return await self._ingest_pins(payload)
        return {"stored": "ignored", "reason": "unsupported capture"}

    async def _ingest_pins(self, payload: dict[str, Any]) -> dict[str, Any]:
        product_type = str(payload["product_type"])
        pins = _clean_pins(list(payload.get("pins") or []))
        pins, duplicates, check_failed = await self._drop_duplicates(product_type, pins)
        added = await self._repository.add_reference_images(
            product_type, str(payload["query"]), pins
        )
        return {
            "stored": "reference_images",
            "received": len(payload.get("pins") or []),
            "added": added - duplicates,
            "duplicates": duplicates,
            "check_failed": check_failed,
        }

    async def _drop_duplicates(
        self, product_type: str, pins: list[dict[str, str]]
    ) -> tuple[list[dict[str, Any]], int, int]:
        """Fingerprint new images and mark those that repeat a known image as duplicates.

        Duplicates are still stored (status "duplicate") so a later crawl skips them by id,
        but they never reach the vision model. An image that cannot be checked is stored as
        "check_failed" and never passes as new; when the check cannot run at all it raises.
        Returns the pins to store, the number of duplicates and the number that failed the check.
        """
        if not pins:
            return [], 0, 0
        if self._embedder is None:
            raise ProfileGenerationError(
                "The duplicate check is off, so no image was stored: set AIC_EMBEDDING_MODEL"
            )
        known_ids = await self._repository.existing_image_ids([pin["image_id"] for pin in pins])
        fresh = [pin for pin in pins if pin["image_id"] not in known_ids]
        downloaded = await download_images([pin["image_url"] for pin in fresh])
        known = await self._repository.fingerprints(product_type)
        for item in known:
            item["phash_int"] = int(item["phash"], 16)
        result: list[dict[str, Any]] = [pin for pin in pins if pin["image_id"] in known_ids]
        failed = 0
        checkable: list[tuple[dict[str, str], int, bytes]] = []
        for pin in fresh:
            content = downloaded.get(pin["image_url"])
            try:
                if content is None:
                    raise ValueError("the image could not be downloaded")
                checkable.append((pin, dhash(content), content))
            except Exception as error:  # noqa: BLE001
                logger.warning("Duplicate check failed for {}: {}", pin["image_url"], error)
                failed += 1
                result.append({**pin, "status": "check_failed"})
        try:
            vectors = await self._embedder.embed_many([content for _, _, content in checkable])
        except Exception as error:
            raise ProfileGenerationError(
                f"The duplicate check failed, so no image was stored: {str(error)[:200]}"
            ) from error
        duplicates = 0
        for (pin, phash, _), vector in zip(checkable, vectors, strict=True):
            twin = next(
                (
                    item
                    for item in known
                    if hamming(phash, item["phash_int"]) <= DUPLICATE_HAMMING
                    or (item["embedding"] and cosine(vector, item["embedding"]) >= DUPLICATE_COSINE)
                ),
                None,
            )
            if twin is not None:
                duplicates += 1
                result.append({**pin, "status": "duplicate", "duplicate_of": twin["image_id"]})
                continue
            known.append({"image_id": pin["image_id"], "phash_int": phash, "embedding": vector})
            result.append({**pin, "phash": f"{phash:016x}", "embedding": vector})
        return result, duplicates, failed

    async def recheck_duplicates(self) -> dict[str, int]:
        """Apply the current similarity threshold to images that are already stored.

        Oldest first, an image that looks like an earlier one becomes a duplicate. Removed and
        rejected images still count as the earlier one, so their copies do not come back.
        """
        images = await self._repository.list_reference_images(None, None)  # oldest first
        by_type: dict[str, list[dict[str, Any]]] = {}
        for image in images:
            by_type.setdefault(image["product_type"], []).append(image)
        checked = marked = 0
        for product_type, group in by_type.items():
            prints = {
                fp["image_id"]: fp for fp in await self._repository.fingerprints(product_type)
            }
            kept: list[dict[str, Any]] = []
            for image in group:
                fingerprint = prints.get(image["image_id"])
                if fingerprint is None or image["status"] in ("duplicate", "check_failed"):
                    continue
                checked += 1
                phash = int(fingerprint["phash"], 16)
                twin = any(
                    hamming(phash, int(other["phash"], 16)) <= DUPLICATE_HAMMING
                    or (
                        other["embedding"]
                        and fingerprint["embedding"]
                        and cosine(fingerprint["embedding"], other["embedding"]) >= DUPLICATE_COSINE
                    )
                    for other in kept
                )
                if twin and image["status"] in ("pending", "live"):
                    await self._repository.set_image_status(image["image_id"], "duplicate")
                    marked += 1
                else:
                    kept.append(fingerprint)
        return {"checked": checked, "marked_duplicate": marked}

    async def backfill_fingerprints(self, limit: int = 500) -> int:
        """Fingerprint images stored before deduplication existed."""
        if self._embedder is None:
            raise ProfileGenerationError("Embedding model is disabled (AIC_EMBEDDING_MODEL)")
        pending = await self._repository.images_without_fingerprint(limit)
        downloaded = await download_images([image["image_url"] for image in pending])
        done = [image for image in pending if image["image_url"] in downloaded]
        vectors = await self._embedder.embed_many([downloaded[i["image_url"]] for i in done])
        for image, vector in zip(done, vectors, strict=True):
            phash = dhash(downloaded[image["image_url"]])
            await self._repository.set_fingerprint(image["image_id"], f"{phash:016x}", vector)
            if image.get("status") == "check_failed":
                await self._repository.set_image_status(image["image_id"], "pending")
        return len(done)

    async def reference_queue(self, limit: int) -> list[dict[str, str]]:
        """Pinterest searches of approved profiles that were not crawled yet."""
        done = await self._repository.done_searches()
        queue = [
            {
                "url": _PINTEREST_SEARCH + quote_plus(query),
                "product_type": p.product_type,
                "query": query,
            }
            for p in await self._repository.list_profiles()
            if p.status == "approved"
            for query in p.keywords
            if (p.product_type, query) not in done
        ]
        return queue[:limit]

    async def reference_images(
        self, status: str | None, product_type: str | None
    ) -> list[dict[str, Any]]:
        images = await self._repository.list_reference_images(status, product_type)
        return list(reversed(images))

    async def _scene_pool(self) -> list[dict[str, Any]]:
        """Every live reference, whatever it was crawled for: all products draw from one pool."""
        return await self.reference_images("live", None)

    @property
    def can_review_images(self) -> bool:
        return self._reviewer is not None

    async def screen_images(self, limit: int) -> dict[str, int]:
        """Review pending images with the vision model: usable ones go live, the rest are rejected."""
        if self._reviewer is None:
            raise ProfileGenerationError("LLM is not configured (AIC_SCREENING_API_KEY)")
        pending = (await self._repository.list_reference_images("pending", None))[:limit]
        return await self._review_batch(pending)

    async def screen_pending(self, report: Callable[[dict[str, int]], None]) -> bool:
        """Review every pending image, one batch after another, and report the running totals.

        Stops early, returning False, when a whole batch got no answer (quota used up or the model
        is down): the images not reviewed stay pending, so the next run carries on from there.
        """
        if self._reviewer is None:
            raise ProfileGenerationError("LLM is not configured (AIC_SCREENING_API_KEY)")
        pending = await self._repository.list_reference_images("pending", None)
        totals = {"total": len(pending), "reviewed": 0, "usable": 0, "rejected": 0, "failed": 0}
        report(dict(totals))
        for start in range(0, len(pending), SCREEN_BATCH):
            counts = await self._review_batch(pending[start : start + SCREEN_BATCH])
            for key, value in counts.items():
                totals[key] += value
            report(dict(totals))
            if counts["reviewed"] == 0:
                return False
        return True

    async def _review_batch(self, pending: list[dict[str, Any]]) -> dict[str, int]:
        assert self._reviewer is not None
        reviews = await self._reviewer.review_all(pending)
        counts = {"reviewed": 0, "usable": 0, "rejected": 0, "failed": 0}
        described: list[tuple[str, str]] = []
        for image_id, review in reviews.items():
            if review is None:
                counts["failed"] += 1
                continue
            usable = bool(review["usable"])
            await self._repository.set_image_screening(
                image_id, review, "live" if usable else "rejected"
            )
            counts["reviewed"] += 1
            counts["usable" if usable else "rejected"] += 1
            if usable and (text := reference_search_text({"screening": review})):
                described.append((image_id, text))
        await self._embed_descriptions(described)
        return counts

    async def _embed_descriptions(self, described: list[tuple[str, str]]) -> None:
        """Keep the vector of each new description in the database right after its review.

        A failure only delays it: the vector is made when a shot first needs the picture.
        """
        if self._text_embedder is None or not described:
            return
        try:
            vectors = await self._text_embedder.embed([text for _, text in described])
        except TextEmbeddingError as error:
            logger.warning("Descriptions could not be embedded yet: {}", str(error)[:200])
            return
        for (image_id, _), vector in zip(described, vectors, strict=True):
            await self._repository.set_text_embedding(image_id, self._text_embedder.model, vector)

    async def redescribe_images(self, limit: int) -> dict[str, int]:
        """Describe in full the images reviewed before reviews carried detail; their status stays."""
        if self._reviewer is None:
            raise ProfileGenerationError("LLM is not configured (AIC_SCREENING_API_KEY)")
        todo = [
            image
            for image in await self._repository.list_reference_images(None, None)
            if image["status"] in ("live", "rejected")
            and image["screening"] is not None
            and not image["screening"].get("setting")
        ]
        images = todo[:limit]
        reviews = await self._reviewer.review_all(images)
        counts = {"described": 0, "failed": 0, "left": len(todo) - len(images)}
        for image_id, review in reviews.items():
            if review is None:
                counts["failed"] += 1
                continue
            await self._repository.set_image_screening(image_id, review, None)
            counts["described"] += 1
        return counts

    async def create_brief(
        self,
        product_id: str,
        user_idea: str = "",
        video_seconds: int = CLIP_SECONDS,
        person_photos: list[bytes] | None = None,
        persona_id: str | None = None,
        video_format: str = "review",
        hook_type: str = "",
    ) -> dict[str, Any] | None:
        """Draft one brief for a selected product from varied live reference scenes.

        Every shot becomes one 15 second clip, so the video length sets the number of shots.
        Every video follows one person of the library (persona_id), so there must be photos.
        In a series the brief knows its part number and the angles of the earlier parts.
        """
        if video_seconds not in VIDEO_LENGTHS:
            raise BriefUnavailable(f"Video length must be one of {list(VIDEO_LENGTHS)} seconds")
        detail = await self._repository.get_detail(product_id)
        if detail is None:
            return None
        if self._briefer is None:
            raise ProfileGenerationError("LLM is not configured (AIC_SCREENING_API_KEY)")
        product_type = (await self._repository.selections()).get(product_of(product_id))
        if not product_type:
            raise BriefUnavailable("Select this product for content before writing a brief")
        if not person_photos:
            raise BriefUnavailable("Upload the photo of the person first: every video shows them")
        shot_count = video_seconds // CLIP_SECONDS  # one 15 second clip per 15 seconds chosen
        rules = await approved_rules(self._knowledge, KnowledgeStage.PREPARATION, "brief")
        hint = await self._winning_hint() if self._winning_hint else ""
        others = {
            other["product_id"]: other["brief"]
            for other in await self._repository.list_briefs()
            if product_of(other["product_id"]) == product_of(product_id)
            and other["product_id"] != product_id
        }
        place = await self._series_place(product_id)
        part, parts = (place[0], place[1]) if place else (0, [])
        brief = await self._briefer.write(
            detail,
            user_idea,
            shot_count=shot_count,
            person_photos=person_photos,
            rules="\n".join(filter(None, (rules.text, hint))),
            earlier=earlier_videos(list(others.values())),
            video_format=video_format,
            hook_type=hook_type,
            series_part=part,
            earlier_parts=earlier_parts([others[p] for p in parts[: part - 1] if p in others]),
        )
        if part:
            brief["series_part"] = part
        brief["shot_references"] = [None] * len(brief.get("shots") or [])
        brief["selected_reference_ids"] = []
        brief["with_person"] = True
        brief["persona_id"] = persona_id  # later steps keep using this person, whatever the default
        brief["rule_ids"] = rules.ids
        await self._repository.save_brief(product_id, user_idea.strip(), brief, "draft")
        await self._log(
            product_id,
            "brief",
            "ok",
            f"Wrote a {video_seconds}s brief with {len(brief.get('shots') or [])} shot(s): "
            f"{brief.get('title', '')}",
        )
        return await self._repository.get_brief(product_id)

    async def _reference_vectors(self, live: list[dict[str, Any]]) -> dict[str, list[float]]:
        """The embedding of every live reference description; new ones are embedded and kept."""
        assert self._text_embedder is not None
        model = self._text_embedder.model
        stored = await self._repository.text_embeddings()
        vectors = {
            image_id: item["vector"] for image_id, item in stored.items() if item["model"] == model
        }
        missing = [
            (image["image_id"], note)
            for image in live
            if image["image_id"] not in vectors and (note := reference_search_text(image))
        ]
        if missing:
            fresh = await self._text_embedder.embed([note for _, note in missing])
            for (image_id, _), vector in zip(missing, fresh, strict=True):
                await self._repository.set_text_embedding(image_id, model, vector)
                vectors[image_id] = vector
        return vectors

    async def _product_look(
        self,
        product: dict[str, Any],
        brief: dict[str, Any],
        wanted: set[str],
    ) -> dict[str, float]:
        """How much each reference picture looks like the product photos, by image embedding.

        Empty when there is no image embedder or the product photos cannot be embedded; the
        references are then ranked by their text alone.
        """
        if self._embedder is None:
            return {}
        photos = await fetch_images(_product_photo_urls(brief, product))
        if not photos:
            return {}
        try:
            vectors = await self._embedder.embed_many(photos)
        except Exception as error:
            logger.warning("Product photos could not be embedded: {}", str(error)[:200])
            return {}
        stored = await self._repository.fingerprints()
        return _scaled(
            {
                item["image_id"]: max(cosine(vector, item["embedding"]) for vector in vectors)
                for item in stored
                if item["embedding"] and item["image_id"] in wanted
            }
        )

    async def _pick_shot_references(
        self,
        product_id: str,
        product: dict[str, Any],
        brief: dict[str, Any],
        live: list[dict[str, Any]],
    ) -> list[str]:
        """For every shot, the image id of the reference that fits it best.

        The text of the shot is matched to the written descriptions of the references by
        embedding, and references that look like the product photos rank higher; a model then
        looks at the closest few pictures and must keep one. When a shot cannot get one, the
        run stops with BriefUnavailable and says why.
        """
        shots = brief.get("shots") or []
        if self._text_embedder is None or self._reference_picker is None:
            raise BriefUnavailable(
                "No text embedding model is set up, so no reference can be chosen"
            )
        try:
            vectors = await self._reference_vectors(live)
            queries = await self._text_embedder.embed(
                [f"{shot.get('role', '')}. {shot.get('keyframe_prompt', '')}" for shot in shots]
            )
        except TextEmbeddingError as error:
            raise BriefUnavailable(
                f"The reference descriptions could not be embedded: {error}"
            ) from error
        pool = [image for image in live if image["image_id"] in vectors]
        if not pool:
            # A picture only counts once the review has described it
            raise BriefUnavailable(
                f"None of the {len(live)} live reference(s) has a description yet: "
                "review the references first"
            )
        looks = await self._product_look(product, brief, {i["image_id"] for i in pool})
        picker = self._reference_picker
        seen: set[str] = set()
        result: list[str] = []
        for number, (shot, query) in enumerate(zip(shots, queries, strict=True), start=1):
            text = _scaled({i["image_id"]: cosine(query, vectors[i["image_id"]]) for i in pool})
            # every shot gets its own picture while the pool has enough of them
            available = [i for i in pool if i["image_id"] not in seen] or pool
            closest = sorted(
                available,
                key=lambda image: text[image["image_id"]] + looks.get(image["image_id"], 0.0),
                reverse=True,
            )[:REFERENCE_CANDIDATES]
            try:
                image_id = await picker.choose(
                    product,
                    shot,
                    [
                        {
                            "image_id": i["image_id"],
                            "note": reference_note(i),
                            "url": i["image_url"],
                        }
                        for i in closest
                    ],
                )
            except ReferencePickerError as error:
                raise BriefUnavailable(
                    f"No reference could be chosen for shot {number}: {error}"
                ) from error
            if image_id is None:
                raise BriefUnavailable(
                    f"No reference could be chosen for shot {number}: "
                    "none of the candidate pictures could be downloaded"
                )
            result.append(image_id)
            seen.add(image_id)
        await self._log(
            product_id,
            "references",
            "ok",
            f"Matched references to {len(result)} of {len(shots)} shot(s) "
            f"from {len(pool)} described reference(s)",
        )
        return result

    async def match_references(self, product_id: str) -> dict[str, Any] | None:
        """Choose the reference of each shot again for the stored storyboard."""
        record = await self._repository.get_brief(product_id)
        detail = await self._repository.get_detail(product_id)
        product_type = (await self._repository.selections()).get(product_of(product_id))
        if record is None or detail is None or not product_type:
            return None
        brief = dict(record["brief"])
        live = await self._scene_pool()
        if not live:
            raise BriefUnavailable("No usable reference image yet; crawl Pinterest first")
        brief["shot_references"] = await self._pick_shot_references(product_id, detail, brief, live)
        brief["selected_reference_ids"] = list(
            dict.fromkeys(item for item in brief["shot_references"] if item)
        )
        await self._repository.save_brief(product_id, record["user_idea"], brief, record["status"])
        return await self._repository.get_brief(product_id)

    def media(self, media_root: Path) -> MediaStore:
        """The store of generated files: the local folder plus the remote copy, when set up."""
        return MediaStore(Path(media_root), self._remote_media)

    async def _count_call(
        self,
        product_id: str,
        operation: str,
        backend: str,
        client: object,
        *,
        count: int = 1,
        output_bytes: int | None = None,
        failure: str = "",
    ) -> None:
        """Write paid calls to the usage ledger; it must never break the step it counts."""
        if self._usage is None:
            return
        try:
            event = await self._usage.start(
                AIUsageStart(
                    workstream="product_ad",
                    operation=operation,
                    backend=backend,
                    model=str(getattr(client, "model", "unknown")),
                    run_id=product_id,
                )
            )
            if failure:
                await self._usage.fail(
                    event, AIUsageFailure(error_code=failure[:80], request_count=count)
                )
            else:
                await self._usage.succeed(
                    event,
                    AIUsageCompletion(
                        request_count=count, output_count=count, output_bytes=output_bytes
                    ),
                )
        except Exception as error:  # noqa: BLE001
            logger.warning("Could not write the usage of {}: {}", operation, error)

    async def _log(
        self, product_id: str, step: str, status: str, message: str, shot_index: int | None = None
    ) -> None:
        """Add a line to the run log; the log must never break the step it describes."""
        logger.info("Run log {} {}[{}] {}: {}", product_id, step, shot_index, status, message[:300])
        try:
            await self._repository.add_event(product_id, step, shot_index, status, message[:600])
        except Exception as error:  # noqa: BLE001
            logger.warning("Could not write the run log: {}", error)

    async def events(self, product_id: str) -> list[dict[str, Any]]:
        return await self._repository.list_events(product_id)

    async def get_brief(self, product_id: str) -> dict[str, Any] | None:
        return await self._repository.get_brief(product_id)

    async def _series_place(self, project_id: str) -> tuple[int, list[str], str] | None:
        """The part number of a project, every part in order and the playlist, when its product's
        videos are a series. A project without a brief yet is the next part."""
        product = product_of(project_id)
        series = await self._repository.get_series(product)
        if series is None:
            return None
        projects = await self._repository.projects_of(product)
        if project_id not in projects:
            projects.append(project_id)
        parts = series_parts(projects, series["project_order"])
        return parts.index(project_id) + 1, parts, series["playlist_name"]

    async def series(self, product_id: str) -> dict[str, Any] | None:
        """Whether a product's videos are a numbered series, its playlist and its parts."""
        product = product_of(product_id)
        if await self._repository.get_detail(product) is None:
            return None
        series = await self._repository.get_series(product)
        if series is None:
            return {"product_id": product, "enabled": False, "playlist_name": "", "parts": []}
        briefs = {r["product_id"]: r["brief"] for r in await self._repository.list_briefs()}
        projects = await self._repository.projects_of(product)
        parts = [
            {
                "project_id": project,
                "part": number,
                "title": briefs[project].get("title") or "",
                "selling_angle": briefs[project].get("selling_angle") or "",
                "format": briefs[project].get("format") or "",
                "hook_type": briefs[project].get("hook_type") or "",
            }
            for number, project in enumerate(series_parts(projects, series["project_order"]), 1)
        ]
        return {
            "product_id": product,
            "enabled": True,
            "playlist_name": series["playlist_name"],
            "parts": parts,
        }

    async def set_series(
        self, product_id: str, playlist_name: str | None, project_order: list[str] | None
    ) -> dict[str, Any] | None:
        """Make a product's videos a series, or change its playlist or the order of its parts."""
        product = product_of(product_id)
        detail = await self._repository.get_detail(product)
        if detail is None:
            return None
        if project_order is not None and any(product_of(p) != product for p in project_order):
            raise ValueError("Every part must be a video of this product")
        current = await self._repository.get_series(product) or {}
        name = playlist_name or current.get("playlist_name")
        if not name:
            briefs = {r["product_id"]: r["brief"] for r in await self._repository.list_briefs()}
            projects = await self._repository.projects_of(product)
            name = default_playlist(detail, [briefs[p] for p in projects])
        order = current.get("project_order", []) if project_order is None else project_order
        await self._repository.save_series(product, name, order)
        return await self.series(product)

    async def stop_series(self, product_id: str) -> bool:
        return await self._repository.delete_series(product_of(product_id))

    async def save_run(self, product_id: str, status: str, message: str = "") -> None:
        await self._repository.save_run(product_id, status, message)

    async def get_run(self, product_id: str) -> dict[str, str] | None:
        return await self._repository.get_run(product_id)

    async def list_briefs(self) -> list[dict[str, Any]]:
        return await self._repository.list_briefs()

    async def update_brief(
        self, product_id: str, changes: dict[str, Any], status: str
    ) -> dict[str, Any] | None:
        """Apply human edits to a brief and set its review status."""
        current = await self._repository.get_brief(product_id)
        if current is None:
            return None
        brief = {**current["brief"], **{k: v for k, v in changes.items() if k in BRIEF_FIELDS}}
        if "shot_references" in changes:
            brief["selected_reference_ids"] = list(
                dict.fromkeys(item for item in brief["shot_references"] if item)
            )
        if brief.get("shots") != current["brief"].get("shots"):
            # only a changed storyboard is worth a new review, which takes a minute
            await self._flag_changed_scenes(
                product_id, current["brief"].get("shots") or [], brief.get("shots") or []
            )
        await self._repository.save_brief(product_id, current["user_idea"], brief, status)
        return await self._repository.get_brief(product_id)

    async def _flag_changed_scenes(
        self, product_id: str, before: list[dict[str, Any]], after: list[dict[str, Any]]
    ) -> None:
        """Mark the image or clip of a scene whose script changed after it was made.

        The image needs a new approval and the clip a look, so nothing made from the old script
        goes into the video unnoticed.
        """
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        clips = {c["shot_index"]: c for c in await self._repository.list_clips(product_id)}

        for index, (old, new) in enumerate(zip(before, after, strict=False)):
            keyframe = keyframes.get(index)
            if (
                keyframe
                and keyframe.get("image_path")
                and _changed(old, new, "keyframe_prompt", "description")
            ):
                status = "ready" if keyframe["status"] == "approved" else keyframe["status"]
                await self._repository.save_keyframe(
                    {**keyframe, "status": status, "qa_problem": _STALE_IMAGE}
                )
            clip = clips.get(index)
            says_words = new.get("delivery") == "talking" and _changed(old, new, "voiceover")
            if (
                clip
                and clip["status"] == "ready"
                and (_changed(old, new, "motion_prompt") or says_words)
            ):
                await self._repository.save_clip({**clip, "qa_problem": _STALE_CLIP})

    async def list_keyframes(self, product_id: str) -> list[dict[str, Any]]:
        return await self._repository.list_keyframes(product_id)

    async def set_keyframe_status(self, product_id: str, shot_index: int, status: str) -> bool:
        if status not in KEYFRAME_REVIEW_STATUSES:
            raise ValueError(f"Keyframe status must be one of {sorted(KEYFRAME_REVIEW_STATUSES)}")
        changed = await self._repository.set_keyframe_status(product_id, shot_index, status)
        if changed:
            await self._log(product_id, "keyframe", status, f"Marked {status}", shot_index)
        return changed

    async def _people(self, media_root: Path) -> dict[str, Any]:
        return await self._read_json(media_root, PEOPLE_FILE) or {"default": None, "people": []}

    async def list_personas(self, media_root: Path) -> list[dict[str, Any]]:
        """The people a video can follow, with the default one marked."""
        data = await self._people(media_root)
        return [
            {
                "id": person["id"],
                "name": person["name"],
                "photos": len(person["image_paths"]),
                "attempts": person["attempts"],
                "default": person["id"] == data["default"],
            }
            for person in data["people"]
        ]

    async def get_persona(
        self, media_root: Path, persona_id: str | None = None
    ) -> dict[str, Any] | None:
        """One person of the library: the one asked for, else the default."""
        data = await self._people(media_root)
        wanted = persona_id or data["default"]
        return next((person for person in data["people"] if person["id"] == wanted), None)

    async def persona_photos(self, media_root: Path, persona_id: str | None = None) -> list[bytes]:
        persona = await self.get_persona(media_root, persona_id)
        store = self.media(media_root)
        return [await store.read(path) for path in persona["image_paths"]] if persona else []

    async def brief_persona(
        self, media_root: Path, persona_id: str | None = None
    ) -> tuple[str | None, list[bytes]]:
        """The id and photos of the person a new video follows (the default when none is named)."""
        persona = await self.get_persona(media_root, persona_id)
        if persona is None:
            return None, []
        return persona["id"], await self.persona_photos(media_root, persona["id"])

    async def create_persona(self, media_root: Path, name: str) -> dict[str, Any]:
        """Add a person to the library; the first one becomes the default."""
        data = await self._people(media_root)
        person = {
            "id": uuid.uuid4().hex[:8],
            "name": name.strip(),
            "image_paths": [],
            "attempts": 0,
        }
        data["people"].append(person)
        data["default"] = data["default"] or person["id"]
        await self._write_json(media_root, PEOPLE_FILE, data)
        return person

    async def upload_persona(
        self, media_root: Path, persona_id: str, content: bytes, add: bool = False
    ) -> dict[str, Any] | None:
        """Keep a photo of a person; with `add` it joins the photos already uploaded."""
        data = await self._people(media_root)
        person = next((p for p in data["people"] if p["id"] == persona_id), None)
        if person is None:
            return None
        store = self.media(media_root)
        if not add:
            for old in person["image_paths"]:
                await store.remove(old)
            person["image_paths"] = []
        relative = f"{PERSONA_FOLDER}/{persona_id}/photo_{person['attempts']}.jpg"
        await store.write(relative, content)
        person["image_paths"].append(relative)
        person["attempts"] += 1
        await self._write_json(media_root, PEOPLE_FILE, data)
        return person

    async def set_default_persona(self, media_root: Path, persona_id: str) -> bool:
        data = await self._people(media_root)
        if all(person["id"] != persona_id for person in data["people"]):
            return False
        data["default"] = persona_id
        await self._write_json(media_root, PEOPLE_FILE, data)
        return True

    async def delete_persona(self, media_root: Path, persona_id: str) -> bool:
        """Remove a person; the default moves to the next one. Videos that followed them lose them."""
        data = await self._people(media_root)
        remaining = [person for person in data["people"] if person["id"] != persona_id]
        if len(remaining) == len(data["people"]):
            return False
        await self.media(media_root).remove_tree(f"{PERSONA_FOLDER}/{persona_id}")
        data["people"] = remaining
        if data["default"] == persona_id:
            data["default"] = remaining[0]["id"] if remaining else None
        await self._write_json(media_root, PEOPLE_FILE, data)
        return True

    async def generate_keyframes(
        self, product_id: str, media_root: Path, shot_index: int | None = None, note: str = ""
    ) -> list[dict[str, Any]] | None:
        """Make the master keyframe first; after a human approves it, make the other shots.

        With shot_index None the next step runs: the master when it is not approved yet, else
        every other shot that is not approved. An explicit shot_index regenerates only that shot.
        """
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        if self._keyframer is None:
            raise KeyframeUnavailable("Image model is not configured (AIC_IMAGE_MODEL)")
        shots = record["brief"].get("shots") or []
        if not shots:
            raise KeyframeUnavailable("This brief has no storyboard; regenerate the brief first")
        existing = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        master_ready = existing.get(0, {}).get("status") == "approved"
        if shot_index is not None and not 0 <= shot_index < len(shots):
            raise KeyframeUnavailable(f"Shot {shot_index} does not exist")
        if shot_index is not None:
            wanted = [shot_index]
        elif master_ready:
            wanted = [
                i
                for i in range(1, len(shots))
                if existing.get(i, {}).get("status") not in ("approved", "ready")
            ]
        else:
            wanted = [0]
        if any(i > 0 for i in wanted) and not master_ready:
            raise KeyframeUnavailable("Approve the master keyframe (shot 0) first")
        persona_images: list[bytes] | None = None
        if record["brief"].get("with_person"):
            persona_images = (
                await self.persona_photos(media_root, record["brief"].get("persona_id"))
            )[:PERSONA_PHOTOS_PER_SHOT]
            if not persona_images:
                raise KeyframeUnavailable(
                    "Upload the photos of the person again, or write a new brief without a person"
                )
        detail = await self._repository.get_detail(product_id)
        photos = await fetch_images(
            _product_photo_urls(record["brief"], detail or {})[:PRODUCT_PHOTOS_PER_SHOT]
        )
        if not photos:
            raise KeyframeUnavailable("No product photo could be downloaded")
        references = await self._shot_references(record["brief"], wanted)
        master = (
            await self.media(media_root).read(existing[0]["image_path"]) if master_ready else None
        )
        size = str(record["brief"].get("product_size") or "")
        variant = str(record["brief"].get("product_variant") or "")
        sensitive = bool(record["brief"].get("skin_sensitive"))
        skip = SKIN_RETOUCH_RULES if sensitive else frozenset()
        rules = await approved_rules(
            self._knowledge, KnowledgeStage.ORCHESTRATION, "keyframe", skip
        )
        limit = asyncio.Semaphore(KEYFRAME_CONCURRENCY)

        async def make(index: int) -> None:
            async with limit:
                await self._make_keyframe(
                    product_id,
                    index,
                    {
                        **shots[index],
                        "product_size": size,
                        "product_variant": variant,
                        "retouch": not sensitive,
                        "rules": rules.text,
                        "rule_ids": rules.ids,
                        "story": story_note(record["brief"], index),
                    },
                    existing.get(index),
                    media_root,
                    photos,
                    references.get(index),
                    master,
                    persona_images,
                    note,
                )

        async with asyncio.TaskGroup() as group:
            for index in wanted:
                group.create_task(make(index))
        if note.strip() and shot_index is not None:
            await self._align_shot(product_id, shot_index, note, media_root)
        return await self._repository.list_keyframes(product_id)

    async def _align_shot(self, product_id: str, index: int, note: str, media_root: Path) -> None:
        """After a reviewer's change, rewrite the shot's description and motion for the new picture.

        The clip is filmed from the motion text and checked against the description, so both
        must describe the picture that was approved. The picture itself is not touched.
        """
        if self._shot_aligner is None:
            return
        record = await self._repository.get_brief(product_id)
        frame = next(
            (
                k
                for k in await self._repository.list_keyframes(product_id)
                if k["shot_index"] == index
            ),
            None,
        )
        shots = list((record or {}).get("brief", {}).get("shots") or [])
        if record is None or frame is None or not frame.get("image_path") or index >= len(shots):
            return
        image = await self.media(media_root).read(frame["image_path"])
        aligned = await self._shot_aligner.align(shots[index], image, note)
        if aligned is None:
            await self._log(
                product_id,
                "keyframe",
                "warning",
                "The scene text could not be matched to the new picture",
                index,
            )
            return
        shots[index] = {**shots[index], **aligned}
        await self._repository.save_brief(
            product_id, record["user_idea"], {**record["brief"], "shots": shots}, record["status"]
        )
        await self._log(
            product_id, "keyframe", "ok", "Rewrote the scene text to match the new picture", index
        )

    async def _shot_references(self, brief: dict[str, Any], wanted: list[int]) -> dict[int, bytes]:
        """The picture of the reference chosen for each wanted shot, when it has one."""
        chosen = brief.get("shot_references") or []
        ids = {index: chosen[index] for index in wanted if index < len(chosen) and chosen[index]}
        if not ids:
            return {}
        urls = {
            image["image_id"]: image["image_url"]
            for image in await self._repository.list_reference_images(None, None)
            if image["image_id"] in set(ids.values())
        }
        wanted_ids = [
            (index, urls[image_id]) for index, image_id in ids.items() if image_id in urls
        ]
        pictures = await asyncio.gather(*(fetch_images([url]) for _, url in wanted_ids))
        found = {index: got[0] for (index, _), got in zip(wanted_ids, pictures, strict=True) if got}
        return found

    async def _make_keyframe(
        self,
        product_id: str,
        index: int,
        shot: dict[str, Any],
        previous: dict[str, Any] | None,
        media_root: Path,
        photos: list[bytes],
        reference: bytes | None,
        master: bytes | None,
        persona: list[bytes] | None = None,
        note: str = "",
    ) -> None:
        assert self._keyframer is not None
        attempts = (previous or {}).get("attempts", 0) + 1
        record = {
            "product_id": product_id,
            "shot_index": index,
            "prompt": str(shot["keyframe_prompt"]),
            "image_path": (previous or {}).get("image_path"),
        }
        try:
            if index == 0:
                image = await self._keyframer.master(shot, photos, reference, note, persona)
            else:
                image = await self._keyframer.follow_up(
                    shot, master or b"", photos, note, persona, reference
                )
        except KeyframeGenerationError as error:
            await self._log(product_id, "keyframe", "error", str(error), index)
            await self._count_call(
                product_id, "keyframe", "image", self._keyframer, failure=str(error)
            )
            await self._repository.save_keyframe(
                {
                    **record,
                    "attempts": attempts,
                    "status": "failed",
                    "error": str(error),
                    "qa_problem": "",
                }
            )
            return
        await self._count_call(
            product_id, "keyframe", "image", self._keyframer, output_bytes=len(image)
        )
        relative = f"keyframes/{product_id}/shot_{index}.jpg"
        await self.media(media_root).write(relative, image)
        await self._repository.save_keyframe(
            {
                **record,
                "attempts": attempts,
                "status": "ready",
                "image_path": relative,
                "error": None,
                "qa_problem": "",
            }
        )
        await self._log(
            product_id,
            "keyframe",
            "ok",
            "Image ready"
            + (f". Rules used: {', '.join(shot['rule_ids'])}" if shot.get("rule_ids") else ""),
            index,
        )

    async def _keyframe_before(self, product_id: str, index: int, media_root: Path) -> bytes | None:
        """The image of the shot just before this one, so the cut between them can be checked."""
        if index < 2:
            return None  # shot 1 follows the master, which is already its reference
        for keyframe in await self._repository.list_keyframes(product_id):
            if keyframe["shot_index"] == index - 1 and keyframe.get("image_path"):
                found = await self.media(media_root).fetch(keyframe["image_path"])
                return found.read_bytes() if found else None
        return None

    async def _check_keyframe(
        self,
        shot: dict[str, Any],
        photos: list[bytes],
        image: bytes,
        master: bytes | None,
        persona: list[bytes] | None = None,
        before: bytes | None = None,
    ) -> str | None:
        if self._checker is None:
            return None
        description = str(shot.get("description") or shot["keyframe_prompt"])
        if shot.get("product_size"):
            description = f"{description} Real size of the product: {shot['product_size']}"
        if shot.get("product_variant"):
            description = (
                f"{description} The product must be this version: {shot['product_variant']}"
            )
        if shot.get("story"):
            description = f"{description}\n\nThe whole video, for context:\n{shot['story']}"
        if shot.get("qa_rules"):
            description = f"{description}\n\nApproved rules:\n{shot['qa_rules']}"
        if shot.get("retouch") is False:
            description = f"{description}\n\n{KEEP_SKIN_NOTE}"
        problem = await asyncio.wait_for(
            self._checker.check(description, photos, image, master, persona, before),
            CHECK_SECONDS,
        )
        return NOT_CHECKED if problem is None else problem

    async def recheck_keyframe(
        self, product_id: str, shot_index: int, media_root: Path
    ) -> dict[str, Any] | None:
        """Run the AI check again on an image that is made; no new image is paid for."""
        record = await self._repository.get_brief(product_id)
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        keyframe = keyframes.get(shot_index)
        if record is None or keyframe is None or not keyframe.get("image_path"):
            return None
        brief = record["brief"]
        store = self.media(media_root)
        persona = (
            (await self.persona_photos(media_root, brief.get("persona_id")))[
                :PERSONA_PHOTOS_PER_SHOT
            ]
            if brief.get("with_person")
            else []
        )
        master_path = keyframes.get(0, {}).get("image_path")
        sensitive = bool(brief.get("skin_sensitive"))
        qa_rules = await approved_rules(
            self._knowledge,
            KnowledgeStage.REVIEW,
            "keyframe",
            SKIN_RETOUCH_RULES if sensitive else frozenset(),
        )
        shot = {
            **brief["shots"][shot_index],
            "product_size": brief.get("product_size"),
            "product_variant": brief.get("product_variant"),
            "retouch": not sensitive,
            "qa_rules": qa_rules.text,
            "story": story_note(brief, shot_index),
        }
        photos = await fetch_images(
            _product_photo_urls(brief, await self._repository.get_detail(product_id) or {})[
                :KEYFRAME_CHECK_PHOTOS
            ]
        )
        problem = (
            await self._check_keyframe(
                shot,
                photos,
                await store.read(keyframe["image_path"]),
                await store.read(master_path) if shot_index and master_path else None,
                persona or None,
                await self._keyframe_before(product_id, shot_index, media_root),
            )
            or ""
        )
        checked = {**keyframe, "qa_problem": str(problem)}
        await self._repository.save_keyframe(checked)
        await self._log(
            product_id,
            "keyframe",
            "flagged" if problem else "ok",
            "Checked again" + (f", flagged: {problem}" if problem else ""),
            shot_index,
        )
        return checked

    async def recheck_clip(
        self, product_id: str, shot_index: int, media_root: Path
    ) -> dict[str, Any] | None:
        """Run the AI check again on a clip that is made; no new clip is paid for."""
        clip = next(
            (
                c
                for c in await self._repository.list_clips(product_id)
                if c["shot_index"] == shot_index and c["status"] == "ready"
            ),
            None,
        )
        if clip is None:
            return None
        problem = await self._check_clip(clip, clip["video_path"], media_root) or ""
        checked = {**clip, "qa_problem": str(problem)}
        await self._repository.save_clip(checked)
        await self._log(
            product_id,
            "clip",
            "flagged" if problem else "ok",
            "Checked again" + (f", flagged: {problem}" if problem else ""),
            shot_index,
        )
        return checked

    async def clips(self, product_id: str, media_root: Path) -> list[dict[str, Any]]:
        """List clips, first collecting the ones whose video job has finished."""
        clips = await self._repository.list_clips(product_id)
        if self._videographer is None:
            return clips
        for clip in clips:
            if clip["status"] == "processing":
                await self._collect_clip(clip, media_root)
        return await self._repository.list_clips(product_id)

    async def accept_clip(self, product_id: str, shot_index: int) -> bool:
        """Keep a flagged clip as it is: a person looked at it and accepts it."""
        clip = next(
            (
                c
                for c in await self._repository.list_clips(product_id)
                if c["shot_index"] == shot_index and c["status"] == "ready"
            ),
            None,
        )
        if clip is None:
            return False
        await self._repository.save_clip({**clip, "qa_problem": ""})
        await self._log(
            product_id,
            "clip",
            "accepted",
            f"Accepted as it is: {clip['qa_problem'] or 'no problem was flagged'}",
            shot_index,
        )
        return True

    async def _collect_clip(self, clip: dict[str, Any], media_root: Path) -> None:
        assert self._videographer is not None
        key = (clip["product_id"], clip["shot_index"])
        if key in self._collecting:
            return  # another poll is already downloading and checking this clip
        self._collecting.add(key)
        try:
            await self._collect_finished_clip(clip, media_root)
        finally:
            self._collecting.discard(key)

    async def _collect_finished_clip(self, clip: dict[str, Any], media_root: Path) -> None:
        assert self._videographer is not None
        try:
            state = await self._videographer.status(clip["job_id"], clip["job_model"])
            if state.status == "completed" and state.video_url:
                content = await self._videographer.download(state.video_url)
                relative = f"clips/{clip['product_id']}/shot_{clip['shot_index']}.mp4"
                await self.media(media_root).write(relative, content)
                try:
                    problem = await self._check_clip(clip, relative, media_root)
                except (BamlError, TimeoutError) as error:
                    await self._log(
                        clip["product_id"],
                        "clip",
                        "error",
                        f"The clip is saved but the check failed: {error}"[:400],
                        clip["shot_index"],
                    )
                    problem = NOT_CHECKED
                update = {
                    "status": "ready",
                    "video_path": relative,
                    "error": None,
                    "qa_problem": str(problem or ""),
                }
                real = await video_seconds(self.media(media_root).path(relative))
                if 0 < real < clip["seconds"] - 0.3:  # the model gave less than asked for
                    update["seconds"] = int(real)
                    await self._log(
                        clip["product_id"],
                        "clip",
                        "ok",
                        f"The clip is {real:.1f} s long, not the {clip['seconds']} s asked for",
                        clip["shot_index"],
                    )
                await self._log(
                    clip["product_id"],
                    "clip",
                    "flagged" if problem else "ok",
                    "Clip downloaded" + (f", flagged: {problem}" if problem else ""),
                    clip["shot_index"],
                )
                still = await still_tail_seconds(self.media(media_root).path(relative))
                if still >= STILL_TAIL_NOTE_SECONDS:
                    await self._log(
                        clip["product_id"],
                        "clip",
                        "ok",
                        f"The last {still:.1f} s of this clip hardly move; "
                        "the fixed trim only removes a fraction of a second",
                        clip["shot_index"],
                    )
            elif state.status == "failed":
                update = {"status": "failed", "error": state.error or "The video job failed"}
                await self._log(
                    clip["product_id"], "clip", "error", update["error"], clip["shot_index"]
                )
            else:
                return
        except ClipGenerationError as error:
            logger.warning(
                "Clip of shot {} could not be collected yet: {}", clip["shot_index"], error
            )
            return
        await self._repository.save_clip({**clip, **update})

    async def _check_clip(
        self, clip: dict[str, Any], relative: str, media_root: Path
    ) -> str | None:
        """Ask Gemini whether the clip still shows the real product; None when not checked."""
        if self._clip_checker is None:
            return None
        product_id = clip["product_id"]
        record = await self._repository.get_brief(product_id)
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        keyframe = keyframes.get(clip["shot_index"], {})
        if record is None or not keyframe.get("image_path"):
            return None
        store = self.media(media_root)
        try:
            frames = await clip_frames(store.path(relative), clip["seconds"])
        except StitchUnavailable as error:
            logger.warning("Clip frames could not be read: {}", error)
            return None
        if not frames:
            return None
        brief = record["brief"]
        shot = brief["shots"][clip["shot_index"]]
        detail = await self._repository.get_detail(product_id)
        photos = await fetch_images(_product_photo_urls(brief, detail or {})[:CLIP_CHECK_PHOTOS])
        persona_images = (
            await self.persona_photos(media_root, brief.get("persona_id"))
            if brief.get("with_person")
            else []
        )
        description = str(shot.get("description") or shot.get("motion_prompt") or "")
        if brief.get("skin_sensitive"):
            description = f"{description}\n\n{KEEP_SKIN_NOTE}"
        problem = await self._clip_checker.check(
            description,
            photos,
            await store.read(keyframe["image_path"]),
            frames,
            persona_images or None,
        )
        return NOT_CHECKED if problem is None else problem

    async def generate_clips(
        self, product_id: str, media_root: Path, shot_index: int | None = None
    ) -> list[dict[str, Any]] | None:
        """Start a video job for each approved keyframe that has no clip yet.

        An explicit shot_index starts that shot again, which costs one more clip.
        """
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        if self._videographer is None:
            raise KeyframeUnavailable("Video model is not configured (AIC_VIDEO_MODEL)")
        shots = record["brief"].get("shots") or []
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        clips = {c["shot_index"]: c for c in await self._repository.list_clips(product_id)}
        approved = [
            i for i in range(len(shots)) if keyframes.get(i, {}).get("status") == "approved"
        ]
        if shot_index is not None:
            if shot_index not in approved:
                raise KeyframeUnavailable("Approve this shot's keyframe first")
            wanted = [shot_index]
        else:
            wanted = [
                i for i in approved if clips.get(i, {}).get("status") not in ("processing", "ready")
            ]
        if not wanted:
            raise KeyframeUnavailable("No approved keyframe is waiting for a clip")
        for index in wanted:
            await self._start_clip(
                product_id,
                index,
                shots[index],
                keyframes[index],
                clips.get(index),
                media_root,
                bool(record["brief"].get("with_person")),
            )
        return await self._repository.list_clips(product_id)

    async def _start_clip(
        self,
        product_id: str,
        index: int,
        shot: dict[str, Any],
        keyframe: dict[str, Any],
        previous: dict[str, Any] | None,
        media_root: Path,
        with_person: bool,
    ) -> None:
        assert self._videographer is not None
        seconds = CLIP_SECONDS
        clip = {
            "product_id": product_id,
            "shot_index": index,
            "job_id": None,
            "job_model": None,
            "video_path": (previous or {}).get("video_path"),
            "seconds": seconds,
            "attempts": (previous or {}).get("attempts", 0) + 1,
            "qa_problem": "",
        }
        delivery = str(shot.get("delivery") or "narrated")
        frame = await self.media(media_root).read(keyframe["image_path"])
        last_problem = str((previous or {}).get("qa_problem") or "")
        found = last_problem not in (NOT_CHECKED, _STALE_CLIP)
        prompt = _clip_prompt(shot, with_person, last_problem if found else "")
        try:
            job_id, job_model = await self._videographer.submit(prompt, frame, seconds)
        except ClipGenerationError as error:
            await self._repository.save_clip({**clip, "status": "failed", "error": str(error)})
            await self._log(product_id, "clip", "error", str(error), index)
            await self._count_call(
                product_id, "clip", "video", self._videographer, failure=str(error)
            )
            return
        await self._count_call(product_id, "clip", "video", self._videographer)
        await self.media(media_root).write(
            f"clips/{product_id}/shot_{index}.prompt.txt", prompt.encode()
        )  # what the model was told, to see why a clip came out as it did
        await self._repository.save_clip(
            {
                **clip,
                "status": "processing",
                "job_id": job_id,
                "job_model": job_model,
                "error": None,
            }
        )
        await self._log(product_id, "clip", "started", f"Video job started ({delivery})", index)

    def _flagged_text(self, brief: dict[str, Any], package: dict[str, Any]) -> list[dict[str, Any]]:
        """Where the script or the post says a word TikTok does not allow, and which words."""
        found = []
        for index, shot in enumerate(brief.get("shots") or []):
            for field in ("voiceover", "on_screen_text"):
                words = flagged(str(shot.get(field) or ""), self._flagged_words)
                if words:
                    found.append({"where": f"shot {index + 1} {field}", "words": words})
        texts = [(f"caption {i + 1}", caption) for i, caption in enumerate(package["captions"])]
        texts += [
            ("cover text", package["cover_text"]),
            ("pinned comment", package["pinned_comment"]),
        ]
        for where, text in texts:
            words = flagged(text, self._flagged_words)
            if words:
                found.append({"where": where, "words": words})
        return found

    async def create_post_package(self, product_id: str) -> dict[str, Any] | None:
        """Write caption options and hashtags for the video and keep them on the brief."""
        record = await self._repository.get_brief(product_id)
        detail = await self._repository.get_detail(product_id)
        if record is None or detail is None:
            return None
        if self._poster is None:
            raise KeyframeUnavailable("LLM is not configured (AIC_SCREENING_API_KEY)")
        package = await self._poster.write(detail, record["brief"])
        package["ai_label_reminder"] = AI_LABEL_REMINDER
        package["hashtags"] = with_ad_hashtag(package["hashtags"])[:TIKTOK_HASHTAGS]
        package["flagged"] = self._flagged_text(record["brief"], package)
        package["checklist"] = posting_checklist(
            flagged=[word for item in package["flagged"] for word in item["words"]]
        )
        place = await self._series_place(product_id)
        if place:
            add_series(package, place[0], place[2])
        package["search_problems"] = search_problems(record["brief"], package)
        package.update(cross_posts(record["brief"], package))
        package["cross_post_checklist"] = list(CROSS_POST_CHECKLIST)
        words = flagged(package["share"], self._flagged_words)
        if words:
            package["flagged"].append({"where": "share message", "words": words})
        brief = {**record["brief"], "post_package": package}
        await self._repository.save_brief(product_id, record["user_idea"], brief, record["status"])
        await self._log(
            product_id, "post", "ok", f"Wrote {len(package.get('captions') or [])} caption(s)"
        )
        return package

    async def create_voiceover(
        self,
        product_id: str,
        media_root: Path,
        *,
        variant: str = "",
        hook: str = "",
        lines: dict[int, str] | None = None,
    ) -> dict[str, Any] | None:
        """Read each approved shot's voice-over so its words start with the shot.

        A hook variant reads `hook` in place of the opening line and keeps its files apart. A reply
        reads only the shots in `lines`, each saying its line there.
        """
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        if self._speaker is None:
            raise KeyframeUnavailable("Text-to-speech is not configured (AIC_TTS_MODEL)")
        voice = DEFAULT_VOICE
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        shots = record["brief"].get("shots") or []
        approved = [
            i for i in range(len(shots)) if keyframes.get(i, {}).get("status") == "approved"
        ]
        if lines is not None:
            approved = [i for i in approved if i in lines]
        if not approved:
            raise KeyframeUnavailable("Approve at least one keyframe first")
        talking = any(shots[i].get("delivery") == "talking" for i in approved)
        clips = (
            {c["shot_index"]: c for c in await self.clips(product_id, media_root)}
            if talking
            else {}
        )
        segments: list[Reading] = []
        for index in approved:
            shot = shots[index]
            guide = None
            if shot.get("delivery") == "talking":
                clip = clips.get(index)
                if clip is not None and clip["status"] == "ready":
                    guide = await self.media(media_root).fetch(clip["video_path"])
                if guide is None:
                    raise KeyframeUnavailable(
                        f"Make the clip for shot {index + 1} first: its voice follows the "
                        "speech Grok made with the clip"
                    )
            text = (lines or {}).get(index, str(shot.get("voiceover") or ""))
            segments.append(Reading(text, shot_seconds(CLIP_SECONDS), guide))
        if hook:
            if segments[0].guide is not None:
                raise KeyframeUnavailable(_TALKING_OPENING)
            segments[0] = replace(segments[0], text=hook)
        store = self.media(media_root)
        where = video_folder(product_id, variant)
        folder = store.path(where)
        folder.mkdir(parents=True, exist_ok=True)
        for extension in VOICEOVER_TYPES.values():
            await store.remove(f"{where}/voiceover.{extension}")
        planned = [reading.seconds for reading in segments]
        original = list(segments)

        async def read_all() -> list[float]:
            read = await make_voiceover(
                self._speaker,
                segments,
                folder / "voiceover.mp3",
                voice,
                partial(word_starts, model_dir=media_root.parent / "whisper"),
            )
            await self._count_call(
                product_id,
                "voiceover",
                "tts",
                self._speaker,
                count=sum(1 for reading in segments if reading.text.strip()),
            )
            return read

        try:
            lengths = await read_all()
            # a reply's answer passed its checks as written; a shorter one would not have
            shortened = {} if lines else await self._shorten_long_lines(segments, lengths, planned)
            if hook:  # the hook is the one thing a variant changes; it is already short
                shortened.pop(0, None)
            if shortened:
                segments[:] = [
                    replace(r, text=shortened.get(i, r.text)) for i, r in enumerate(original)
                ]
                if not variant:
                    await self._save_voiceover_lines(
                        product_id, record, {approved[i]: text for i, text in shortened.items()}
                    )
                lengths = await read_all()
            await store.push(f"{where}/voiceover.mp3")
            heard = {
                str(index): round(spoken_seconds(n, planned_seconds, reading.guide is not None), 2)
                for index, n, planned_seconds, reading in zip(
                    approved, lengths, planned, segments, strict=True
                )
                if reading.text.strip()
            }
            held = {
                str(index): round(reading.seconds, 2)
                for index, reading in zip(approved, segments, strict=True)
            }
            words = {
                str(index): [round(start, 2) for start in reading.starts]
                for index, reading in zip(approved, segments, strict=True)
                if reading.starts
            }
            shares = {
                str(index): round(reading.heard, 2)
                for index, reading in zip(approved, segments, strict=True)
                if reading.heard is not None
            }
            await self.note_voice(
                product_id,
                media_root,
                VOICES.get(voice, voice),
                heard,
                held,
                voice or "",
                words,
                shares,
                variant=variant,
            )
        except (SpeechError, StitchUnavailable) as error:
            raise KeyframeUnavailable(f"The voice-over could not be made: {error}") from error
        too_long = [
            i + 1
            for i, (n, planned_seconds) in enumerate(zip(lengths, planned, strict=True))
            if n > planned_seconds * MAX_SPEEDUP
        ]
        misread = [
            i + 1
            for i, reading in enumerate(segments)
            if reading.heard is not None and reading.heard < MISREAD_BELOW
        ]
        await self._log(
            product_id,
            "voiceover",
            "warning" if too_long or misread else "ok",
            f"Read in voice {voice}; shots {[round(n, 1) for n in lengths]} s"
            + (f"; shortened and read again: {[n + 1 for n in shortened]}" if shortened else "")
            + (f"; too long: {too_long}" if too_long else "")
            + (f"; the voice does not say the script in shots {misread}" if misread else ""),
        )
        return {
            "voiceover": "mp3",
            "voice": voice,
            "seconds": [round(n, 1) for n in lengths],
            "too_long_shots": too_long,
            "misread_shots": misread,
        }

    async def _shorten_long_lines(
        self,
        segments: list[Reading],
        lengths: list[float],
        planned: list[float],
    ) -> dict[int, str]:
        """New text for each shot whose reading cannot be sped up enough to end inside its shot.

        A talking shot that follows the speech of its clip keeps its text. Keyed by the position
        of the shot in `segments`.
        """
        if self._voice_shortener is None:
            return {}
        rules = await approved_rules(self._knowledge, KnowledgeStage.PREPARATION, "brief")
        found: dict[int, str] = {}
        for i, (reading, length, seconds) in enumerate(
            zip(segments, lengths, planned, strict=True)
        ):
            if (
                length <= seconds * MAX_SPEEDUP
                or reading.guide is not None
                or not reading.text.strip()
            ):
                continue
            shorter = await self._voice_shortener.shorten(
                reading.text, words_that_fit(reading.text, length, seconds), rules.text
            )
            if shorter is not None:
                found[i] = shorter
        return found

    async def _save_voiceover_lines(
        self, product_id: str, record: dict[str, Any], lines: dict[int, str]
    ) -> None:
        """Keep the shortened lines in the brief, so the captions and the checks use them too."""
        brief = record["brief"]
        for index, text in lines.items():
            brief["shots"][index]["voiceover"] = text
        await self._repository.save_brief(product_id, record["user_idea"], brief, record["status"])

    async def build_video(
        self,
        product_id: str,
        media_root: Path,
        captions: bool = False,
        stickers: bool = False,
        music: bool = True,
        *,
        variant: str = "",
        hook: str = "",
        lines: dict[int, str] | None = None,
        silent: bool = False,
    ) -> str | None:
        """Stitch the ready clips of approved shots, in story order, into one mp4.

        A hook variant says and shows `hook` in place of the opening line, in its own folder. A
        reply shows only the shots in `lines`, each saying and showing its line there. A silent
        version has no voice: each shot shows its text (see silent.scene_text) for as long as it
        lasts in the main video.

        Captions are only burned into the picture when asked for, since the text can cover the
        product. They show the voice-over words as they are spoken; a shot whose voice-over was
        not made shows its on-screen text instead. Stickers show the price, sales and rating from
        the product data in the shot that mentions them, only when asked for.
        """
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        shots = record["brief"].get("shots") or []
        clips = {c["shot_index"]: c for c in await self.clips(product_id, media_root)}
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        parts: list[StitchClip] = []
        used: dict[int, int] = {}
        spoken_texts: list[str] = []
        scripts: list[tuple[int, str]] = []  # per part: its shot number and what the voice says
        where = video_folder(product_id, variant)
        timing = video_folder(product_id) if silent else where
        made = (await self._read_json(media_root, f"{timing}/voiceover.json")) or {}
        heard = made.get("speech_seconds") or {}
        held = made.get("shot_seconds") or {}
        word_times = made.get("word_starts") or {}
        font = caption_font()
        caption_width = caption_measure(font)
        scene_texts: list[str] = []
        subtitle_cues: list[Cue] = []
        shot_start = 0.0  # where the shot begins in the stitched video
        for index, shot in enumerate(shots):
            if keyframes.get(index, {}).get("status") != "approved":
                continue
            if hook and not parts:  # a hook variant only changes the opening line
                shot = {**shot, "voiceover": hook, "on_screen_text": hook}
            if lines is not None:
                if index not in lines:
                    continue
                shot = {**shot, "voiceover": lines[index], "on_screen_text": lines[index]}
            clip = clips.get(index)
            if clip is None or clip["status"] != "ready":
                raise StitchUnavailable(f"The clip for shot {index + 1} is not ready yet")
            duration = float(clip["seconds"])
            if str(index) in held:  # the voice-over was cut to its words; cut the picture to match
                duration = min(duration, clip_seconds_for(float(held[str(index)])))
            caption = str(shot.get("on_screen_text") or "") if captions else ""
            local = await self.media(media_root).fetch(clip["video_path"])
            if local is None:
                raise StitchUnavailable(f"The clip file for shot {index + 1} is missing")
            if silent:
                headline, body = scene_text(shot, shot_seconds(duration))
                scene_texts.append(" ".join(filter(None, (headline, body))))
                cues = (
                    (scene_cue(headline, body, shot_seconds(duration), font),)
                    if headline and font is not None
                    else ()
                )
            else:
                cues = tuple(
                    spoken_cues(
                        str(shot.get("voiceover") or ""),
                        heard.get(str(index), 0),
                        word_times.get(str(index)) or (),
                        caption_width,
                    )
                )
                subtitle_cues += [
                    replace(line, start=line.start + shot_start, end=line.end + shot_start)
                    for line in line_cues(
                        str(shot.get("voiceover") or ""),
                        heard.get(str(index), 0),
                        word_times.get(str(index)) or (),
                        caption_width,
                    )
                ]
            shot_start += shot_seconds(duration)
            closer = (
                zoom_windows(
                    str(shot.get("voiceover") or "").split(),
                    word_times.get(str(index)) or (),
                    shot_seconds(duration),
                )
                if shot.get("delivery") == "talking"
                else ()
            )
            parts.append(
                StitchClip(
                    local, duration, caption, cues if captions or silent else (), zoom=closer
                )
            )
            spoken_texts.append(f"{shot.get('voiceover') or ''} {shot.get('on_screen_text') or ''}")
            scripts.append((index, str(shot.get("voiceover") or "")))
            used[index] = clip["attempts"]
        relative = f"{where}/video.mp4"
        store = self.media(media_root)
        await store.fetch_first([f"{where}/voiceover.{ext}" for ext in VOICEOVER_TYPES.values()])
        voice = find_voiceover(media_root, product_id, variant)
        shown: list[list[str]] = [[] for _ in parts]
        with tempfile.TemporaryDirectory() as scratch:
            detail = await self._repository.get_detail(product_id) if stickers else None
            if detail and font is not None:
                lines = sticker_lines(detail)
                shown = stickers_by_shot(lines, spoken_texts)
                for number, (part, kinds) in enumerate(zip(parts, shown, strict=True)):
                    images = []
                    if kinds:
                        image = Path(scratch) / f"stickers_{number}.png"
                        render_stickers([(kind, lines[kind]) for kind in kinds], font, image)
                        images.append(image)
                    shot_number, script = scripts[number]
                    at = sticker_start(kinds, lines, script, word_times.get(str(shot_number), ()))
                    parts[number] = replace(
                        part, stickers=tuple(images), sticker_at=0.5 if at is None else at
                    )
            track = find_bgm() if music else None
            licence = music_licence(track) if track is not None else None
            if track is not None and (licence is None or licence["licence"] == "unknown"):
                logger.warning(
                    "The music {} has no known licence; post the version without music", track.name
                )
            plain = Path(scratch) / "without_music.m4a"
            await stitch(parts, store.path(relative), voice, track, music, without_music=plain)
            ad_label = await disclose(store.path(relative))
            await store.push(relative)
            without = f"{where}/{NO_MUSIC_VIDEO}"
            if track is not None:  # the same picture with only the voice and the sound effects
                await swap_audio(
                    store.path(relative), plain if plain.is_file() else None, store.path(without)
                )
                await store.push(without)
            else:
                await store.remove(without)
        cover = f"{where}/cover.jpg"
        await cover_frame(store.path(relative), store.path(cover))
        await store.push(cover)
        await store.remove_tree(f"{where}/{COVERS_FOLDER}")  # its variants showed the old video
        subtitles = srt_document(subtitle_cues)  # empty without timed words, and for silent
        if subtitles:
            await store.write(f"{where}/{SUBTITLES_FILE}", subtitles.encode())
        else:
            await store.remove(f"{where}/{SUBTITLES_FILE}")
        await self._write_json(
            media_root,
            f"{where}/video.json",
            {
                "built_at": datetime.now(UTC).isoformat(),
                "captions": captions,
                "music": music,
                "music_track": None if track is None else licence or {"title": track.name},
                "stickers": [kind for kinds in shown for kind in kinds],
                "disclosure": {"ai_mark": True, "ad_label": ad_label},
                "hook": hook,
                **({"texts": scene_texts} if silent else {}),
                "seconds": round(sum(shot_seconds(p.duration) for p in parts), 1),
                "clip_attempts": used,
                "voice": await self._read_json(media_root, f"{where}/voiceover.json"),
            },
        )
        await self._log(
            product_id,
            "video",
            "ok",
            f"Stitched {len(parts)} clip(s), voice-over {'yes' if voice else 'no'}, "
            f"captions {'yes' if captions else 'no'}" + (f", {variant}" if variant else ""),
        )
        return relative

    async def video_file(
        self, product_id: str, media_root: Path, variant: str = "", *, music: bool = True
    ) -> Path | None:
        """The local path of a finished video, or None. Without music it is the version without
        the background music, or the video itself when it was made without music; None for a
        video made before the version without music was kept."""
        where = video_folder(product_id, variant)
        store = self.media(media_root)
        if music:
            return await store.fetch(f"{where}/video.mp4")
        built = await self._read_json(media_root, f"{where}/video.json") or {}
        if "music_track" not in built:
            return None
        name = NO_MUSIC_VIDEO if built["music_track"] else "video.mp4"
        return await store.fetch(f"{where}/{name}")

    async def music_track(self, product_id: str, media_root: Path) -> dict[str, str] | None:
        """The background track in the main video and its licence, or None without music."""
        built = await self._read_json(media_root, f"{video_folder(product_id)}/video.json")
        return (built or {}).get("music_track")

    async def mine_reviews(
        self, product_id: str, media_root: Path, text: str
    ) -> dict[str, Any] | None:
        """Find what shoppers repeat in pasted reviews or comments and keep the themes (not the
        text); None when the product was never captured."""
        detail = await self._repository.get_detail(product_id)
        if detail is None:
            return None
        if self._review_miner is None:
            raise KeyframeUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        reviews = split_reviews(text[:MAX_REVIEW_CHARS])
        if len(reviews) < 3:
            raise ValueError("Paste at least 3 reviews or comments, one per line")
        found = await self._review_miner.mine(detail, reviews)
        await self._count_call(product_id, "reviews", "llm", self._review_miner)
        if found is None:
            raise KeyframeUnavailable("The AI model did not answer; try again in a little while")
        themes = checked_themes(found, reviews, product_facts(detail), self._flagged_words)
        result = {
            "mined_at": datetime.now(UTC).isoformat(),
            "reviews": len(reviews),
            "themes": themes,
        }
        await self._write_json(media_root, _reviews_file(product_id), result)
        return result

    async def review_insights(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        """The themes found the last time reviews were pasted, or None."""
        return await self._read_json(media_root, _reviews_file(product_id))

    async def _opening(self, product_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """The brief and its first approved shot, which a hook replaces the line of."""
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        shots = record["brief"].get("shots") or []
        first = next(
            (s for i, s in enumerate(shots) if keyframes.get(i, {}).get("status") == "approved"),
            None,
        )
        if first is None:
            raise KeyframeUnavailable("Approve at least one keyframe first")
        if first.get("delivery") == "talking":
            raise KeyframeUnavailable(_TALKING_OPENING)
        return record, first

    async def write_hooks(self, product_id: str, media_root: Path) -> list[dict[str, Any]] | None:
        """Write other opening lines for the brief and keep them, replacing the earlier ones and
        their videos; None without a brief."""
        opening = await self._opening(product_id)
        detail = await self._repository.get_detail(product_id)
        if opening is None or detail is None:
            return None
        if self._hook_writer is None:
            raise KeyframeUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        record, first = opening
        line = str(first.get("voiceover") or "")
        rules = await approved_rules(self._knowledge, KnowledgeStage.PREPARATION, "brief")
        written = await self._hook_writer.write(detail, record["brief"], line, rules.text)
        await self._count_call(product_id, "hooks", "llm", self._hook_writer)
        if written is None:
            raise KeyframeUnavailable("The AI model did not answer; try again in a little while")
        hooks = usable_hooks(written, product_facts(detail), self._flagged_words, line)
        if not hooks:
            raise KeyframeUnavailable(
                "No hook passed the checks (10 words or fewer, no flagged words, no number the "
                "product data does not give); try again"
            )
        store = self.media(media_root)
        for old in await self.hooks(product_id, media_root):
            await store.remove_tree(video_folder(product_id, old["id"]))
        stored = [{"id": f"hook_{n}", **hook} for n, hook in enumerate(hooks, start=1)]
        await self._write_json(
            media_root, f"{video_folder(product_id)}/hooks.json", {"opening": line, "hooks": stored}
        )
        await self._log(product_id, "hooks", "ok", f"Wrote {len(stored)} hook(s)")
        return await self.hooks(product_id, media_root)

    async def hooks(self, product_id: str, media_root: Path) -> list[dict[str, Any]]:
        """The saved hooks, each with whether its video has been made."""
        saved = await self._read_json(media_root, f"{video_folder(product_id)}/hooks.json")
        store = self.media(media_root)
        return [
            {
                **hook,
                "built": await store.exists(f"{video_folder(product_id, hook['id'])}/video.mp4"),
            }
            for hook in (saved or {}).get("hooks") or []
        ]

    async def build_hook_video(
        self,
        product_id: str,
        media_root: Path,
        hook_id: str,
    ) -> str | None:
        """Make the video of one saved hook from the clips already made: the opening line is read
        again and nothing else changes (captions, stickers and music follow the main video), so
        no clip is filmed."""
        hook = next(
            (h for h in await self.hooks(product_id, media_root) if h["id"] == hook_id), None
        )
        if hook is None:
            return None
        main = await self._read_json(media_root, f"{video_folder(product_id)}/video.json")
        if main is None:
            raise KeyframeUnavailable("Make the main video first; a hook changes only its opening")
        await self._opening(product_id)  # the opening may have become a talking shot since
        await self.create_voiceover(product_id, media_root, variant=hook_id, hook=hook["text"])
        return await self.build_video(
            product_id,
            media_root,
            bool(main.get("captions")),
            bool(main.get("stickers")),
            bool(main.get("music", True)),
            variant=hook_id,
            hook=hook["text"],
        )

    async def build_silent_video(self, product_id: str, media_root: Path) -> str | None:
        """Make the silent version from the clips already made: no voice, each scene shows its
        on-screen text and a short form of its voice-over, over the licensed music (and kept
        without it, like the main video). No clip is filmed and nothing is read aloud. It has no
        price stickers, so the stickers never sit on its text."""
        if await self._repository.get_brief(product_id) is None:
            return None
        if await self._read_json(media_root, f"{video_folder(product_id)}/video.json") is None:
            raise KeyframeUnavailable(
                "Make the main video first; the silent version reuses its clips"
            )
        if caption_font() is None:
            raise KeyframeUnavailable("No font that draws Vietnamese was found (AIC_CAPTION_FONT)")
        return await self.build_video(product_id, media_root, variant=SILENT_VARIANT, silent=True)

    async def silent_version(self, product_id: str, media_root: Path) -> dict[str, Any]:
        """Whether the silent version is made, and the text of each of its scenes."""
        where = video_folder(product_id, SILENT_VARIANT)
        built = await self._read_json(media_root, f"{where}/video.json") or {}
        return {
            "built": await self.media(media_root).exists(f"{where}/video.mp4"),
            "built_at": built.get("built_at"),
            "texts": built.get("texts") or [],
            "music_track": built.get("music_track"),
        }

    async def _reply_shots(self, product_id: str, media_root: Path) -> list[int]:
        """The approved shots, in story order, whose clip is ready and shows no one speaking: a
        reply reads its answer over the first REPLY_SHOTS of them."""
        record = await self._repository.get_brief(product_id)
        if record is None:
            return []
        shots = record["brief"].get("shots") or []
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        clips = {c["shot_index"]: c for c in await self.clips(product_id, media_root)}
        return [
            i
            for i, shot in enumerate(shots)
            if keyframes.get(i, {}).get("status") == "approved"
            and clips.get(i, {}).get("status") == "ready"
            and shot.get("delivery") != "talking"
        ][:REPLY_SHOTS]

    async def _reply_grounds(self, product_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """The product facts and the approved script an answer may use; None when the product was
        never captured."""
        detail = await self._repository.get_detail(product_id)
        if detail is None:
            return None
        record = await self._repository.get_brief(product_id)
        return detail, (record or {}).get("brief") or {}

    async def write_reply(
        self, product_id: str, media_root: Path, comment: str
    ) -> dict[str, Any] | None:
        """Draft the answer to a viewer's comment from the product facts and the script, and keep
        it with the question (never the commenter's name); None when the product was never
        captured."""
        grounds = await self._reply_grounds(product_id)
        if grounds is None:
            return None
        if self._reply_writer is None:
            raise KeyframeUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        question = clean_question(comment)
        if not question:
            raise ValueError("Paste the question from the comment")
        detail, brief = grounds
        rules = await approved_rules(self._knowledge, KnowledgeStage.PREPARATION, "brief")
        written = await self._reply_writer.write(detail, brief, question, rules.text)
        await self._count_call(product_id, "replies", "llm", self._reply_writer)
        if written is None:
            raise KeyframeUnavailable("The AI model did not answer; try again in a little while")
        answerable = bool(written["answerable"] and written["answer"])
        saved = await self._read_json(media_root, _replies_file(product_id)) or {}
        stored = saved.get("replies") or []
        number = max((int(r["id"].removeprefix("reply_")) for r in stored), default=0) + 1
        reply = {
            "id": f"reply_{number}",
            "question": question,
            "answerable": answerable,
            "answer": written["answer"] if answerable else "",
            "missing": "" if answerable else written["missing"],
            "written_at": datetime.now(UTC).isoformat(),
        }
        await self._write_json(media_root, _replies_file(product_id), {"replies": [*stored, reply]})
        await self._log(
            product_id, "replies", "ok", f"Answered a comment ({'yes' if answerable else 'no'})"
        )
        return next(r for r in await self.replies(product_id, media_root) if r["id"] == reply["id"])

    async def replies(self, product_id: str, media_root: Path) -> list[dict[str, Any]]:
        """The saved comment replies, each with why its answer cannot be read yet (if so) and
        whether its video has been made."""
        saved = await self._read_json(media_root, _replies_file(product_id))
        grounds = await self._reply_grounds(product_id)
        if not saved or grounds is None:
            return []
        facts, script = product_facts(grounds[0]), script_of(grounds[1])
        store = self.media(media_root)
        return [
            {
                **reply,
                "problems": answer_problems(reply["answer"], facts, script, self._flagged_words),
                "built": await store.exists(f"{video_folder(product_id, reply['id'])}/video.mp4"),
            }
            for reply in saved.get("replies") or []
        ]

    async def build_reply_video(
        self, product_id: str, media_root: Path, reply_id: str, answer: str
    ) -> str | None:
        """Keep the (edited) answer of a saved reply and make its video: the answer is read over a
        few of the clips already made, so no clip is filmed. The video has captions at the bottom
        and no stickers, so the top stays free for TikTok's comment sticker."""
        saved = await self._read_json(media_root, _replies_file(product_id)) or {}
        stored = saved.get("replies") or []
        reply = next((r for r in stored if r["id"] == reply_id), None)
        grounds = await self._reply_grounds(product_id)
        if reply is None or grounds is None:
            return None
        answer = " ".join(answer.split())
        if not answer:
            raise KeyframeUnavailable(
                "Write the answer first, or answer this comment in your own video"
            )
        facts, script = product_facts(grounds[0]), script_of(grounds[1])
        if problems := answer_problems(answer, facts, script, self._flagged_words):
            raise KeyframeUnavailable(f"Change the answer first: {'; '.join(problems)}")
        shots = await self._reply_shots(product_id, media_root)
        if not shots:
            raise KeyframeUnavailable(
                "Make the clips first: a reply reads its answer over clips that are ready and "
                "show no one speaking"
            )
        reply["answer"] = answer
        await self._write_json(media_root, _replies_file(product_id), {"replies": stored})
        main = await self._read_json(media_root, f"{video_folder(product_id)}/video.json") or {}
        lines = dict(zip(shots, answer_lines(answer, len(shots)), strict=False))
        await self.create_voiceover(product_id, media_root, variant=reply_id, lines=lines)
        return await self.build_video(
            product_id,
            media_root,
            captions=True,
            stickers=False,
            music=bool(main.get("music", True)),
            variant=reply_id,
            lines=lines,
        )

    async def _write_json(self, media_root: Path, relative: str, data: dict[str, Any]) -> None:
        await self.media(media_root).write(relative, json.dumps(data, ensure_ascii=False).encode())

    async def _read_json(self, media_root: Path, relative: str) -> dict[str, Any] | None:
        try:
            return json.loads(await self.media(media_root).read(relative))
        except FileNotFoundError:
            return None

    async def note_voice(
        self,
        product_id: str,
        media_root: Path,
        voice: str,
        heard: dict[str, float] | None = None,
        held: dict[str, float] | None = None,
        voice_id: str = "",
        words: dict[str, list[float]] | None = None,
        heard_share: dict[str, float] | None = None,
        *,
        variant: str = "",
    ) -> None:
        """Remember which voice read the voice-over, how long each shot's words are heard and,
        when measured, when each word starts."""
        await self._write_json(
            media_root,
            f"{video_folder(product_id, variant)}/voiceover.json",
            {
                "voice": voice,
                "voice_id": voice_id,
                "made_at": datetime.now(UTC).isoformat(),
                "speech_seconds": heard or {},
                "shot_seconds": held or {},
                "word_starts": words or {},
                "heard_share": heard_share or {},
            },
        )

    async def last_voice(self, product_id: str, media_root: Path) -> str:
        """The id of the voice that read the current voice-over, or "" when there is none."""
        made = await self._read_json(media_root, f"{video_folder(product_id)}/voiceover.json")
        return str((made or {}).get("voice_id") or "")

    async def cost_ledgers(self, media_root: Path) -> list[dict[str, Any]]:
        """What every video made so far cost, by step, most expensive first."""
        records = await self._repository.list_briefs()
        rows = await self._repository.usage_by_run([r["product_id"] for r in records])
        store = self.media(media_root)
        ledgers = []
        for record in records:
            project = record["product_id"]
            ledger = cost_ledger(
                [row for row in rows if row["run_id"] == project],
                len(record["brief"].get("shots") or []),
                self._prices,
            )
            ledgers.append(
                {
                    "product_id": project,
                    "title": record["brief"].get("title"),
                    "finished": await store.exists(f"{video_folder(project)}/video.mp4"),
                    **ledger,
                }
            )
        return sorted(ledgers, key=lambda ledger: -ledger["vnd"])

    async def next_stage(self, product_id: str, media_root: Path) -> tuple[str | None, str]:
        """The run that takes this video one step further, or None with what to look at."""
        if await self._repository.get_detail(product_id) is None:
            return None, "Product not captured"
        record = await self._repository.get_brief(product_id)
        keyframes = await self._repository.list_keyframes(product_id) if record else []
        made = await self.media(media_root).exists(f"{video_folder(product_id)}/video.mp4")
        return next_stage(record, keyframes, made)

    async def list_outputs(self, media_root: Path) -> list[dict[str, Any]]:
        """The finished videos, newest first."""
        store = self.media(media_root)
        outputs = []
        for record in await self._repository.list_briefs():
            product_id = record["product_id"]
            if not await store.exists(f"videos/{product_id}/video.mp4"):
                continue
            detail = await self._repository.get_detail(product_id) or {}
            built = await self._read_json(media_root, f"videos/{product_id}/video.json") or {}
            outputs.append(
                {
                    "product_id": product_id,
                    "title": record["brief"].get("title"),
                    "product_title": detail.get("title"),
                    "image": next(iter(detail.get("images") or []), None),
                    "built_at": built.get("built_at"),
                    "seconds": built.get("seconds"),
                    "shots": len(built.get("clip_attempts") or record["brief"].get("shots") or []),
                    "voice": (built.get("voice") or {}).get("voice"),
                    "has_cover": await store.exists(f"videos/{product_id}/cover.jpg"),
                }
            )
        return sorted(outputs, key=lambda item: item["built_at"] or "", reverse=True)

    async def get_output(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        """What a finished video is made from: product, photos, references, person and shots."""
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        brief = record["brief"]
        detail = await self._repository.get_detail(product_id) or {}
        built = await self._read_json(media_root, f"videos/{product_id}/video.json") or {}
        voice = built.get("voice") or await self._read_json(
            media_root, f"videos/{product_id}/voiceover.json"
        )
        chosen = set(brief.get("selected_reference_ids") or [])
        references = [
            {key: image.get(key) for key in ("image_id", "image_url", "pin_url", "title")}
            for image in await self._repository.list_reference_images(None, None)
            if image["image_id"] in chosen
        ]
        keyframes = {k["shot_index"]: k for k in await self._repository.list_keyframes(product_id)}
        clips = {c["shot_index"]: c for c in await self._repository.list_clips(product_id)}
        in_video = {int(index) for index in built.get("clip_attempts") or {}}
        shots = [
            {
                "index": index,
                "role": shot.get("role"),
                "delivery": shot.get("delivery") or "narrated",
                "description": shot.get("description"),
                "voiceover": shot.get("voiceover"),
                "on_screen_text": shot.get("on_screen_text"),
                "has_keyframe": bool(keyframes.get(index, {}).get("image_path")),
                "keyframe_attempts": keyframes.get(index, {}).get("attempts"),
                "has_clip": clips.get(index, {}).get("status") == "ready",
                "clip_attempts": clips.get(index, {}).get("attempts"),
                "in_video": index in in_video,
            }
            for index, shot in enumerate(brief.get("shots") or [])
        ]
        persona = await self.get_persona(media_root, brief.get("persona_id"))
        return {
            "product": {
                "product_id": product_id,
                "title": detail.get("title"),
                "url": detail.get("url"),
                "image": next(iter(detail.get("images") or []), None),
            },
            "brief": {
                "title": brief.get("title"),
                "status": record["status"],
                "user_idea": record["user_idea"],
                "selling_angle": brief.get("selling_angle"),
                "target_audience": brief.get("target_audience"),
                "product_size": brief.get("product_size"),
            },
            "product_photos": brief.get("product_photo_urls") or [],
            "references": references,
            "persona": {"photos": len(persona["image_paths"]) if persona else 0}
            if brief.get("with_person")
            else None,
            "shots": shots,
            "video": {
                "built_at": built.get("built_at"),
                "seconds": built.get("seconds"),
                "captions": built.get("captions"),
                "voice": (voice or {}).get("voice"),
                "has_cover": await self.media(media_root).exists(f"videos/{product_id}/cover.jpg"),
                "exists": await self.media(media_root).exists(f"videos/{product_id}/video.mp4"),
            },
        }

    async def build_photo_post(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        """Slides for a TikTok photo post from the approved keyframes; it costs no video call.

        Each slide shows its shot's on-screen text, the last one the price; earlier slides are
        replaced.
        """
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        font = caption_font()
        if font is None:
            raise KeyframeUnavailable("No font that draws Vietnamese was found (AIC_CAPTION_FONT)")
        shots = record["brief"].get("shots") or []
        chosen = sorted(
            (
                keyframe
                for keyframe in await self._repository.list_keyframes(product_id)
                if keyframe.get("status") == "approved"
                and keyframe.get("image_path")
                and keyframe["shot_index"] < len(shots)
            ),
            key=lambda keyframe: keyframe["shot_index"],
        )[:MAX_SLIDES]
        if len(chosen) < MIN_SLIDES:
            raise KeyframeUnavailable(f"Approve at least {MIN_SLIDES} scene images first")
        detail = await self._repository.get_detail(product_id) or {}
        lines = sticker_lines(detail)
        price = [("price", lines["price"])] if "price" in lines else None
        store = self.media(media_root)
        await store.remove_tree(f"photos/{product_id}")
        texts = []
        for number, keyframe in enumerate(chosen, start=1):
            image = await store.fetch(keyframe["image_path"])
            if image is None:
                raise KeyframeUnavailable(
                    f"The image of scene {keyframe['shot_index'] + 1} is missing; make it again"
                )
            text = " ".join(str(shots[keyframe["shot_index"]].get("on_screen_text") or "").split())
            relative = _photo_file(product_id, f"slide_{number}.jpg")
            output = store.path(relative)
            output.parent.mkdir(parents=True, exist_ok=True)
            last = number == len(chosen)
            await asyncio.to_thread(
                render_slide, image, text, font, output, stickers=price if last else None
            )
            await store.push(relative)
            texts.append(text)
        post = {
            "made_at": datetime.now(UTC).isoformat(),
            "slides": len(chosen),
            "flagged": flagged(" ".join(texts), self._flagged_words),
            # which keyframe each slide shows, as the originality guard compares them
            "keyframes": {str(k["shot_index"]): k["attempts"] for k in chosen},
        }
        await store.write(
            _photo_file(product_id, "post.json"), json.dumps(post, ensure_ascii=False).encode()
        )
        await self._log(product_id, "photos", "ok", f"Made a photo post of {len(chosen)} slides")
        return post

    async def photo_post(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        store = self.media(media_root)
        relative = _photo_file(product_id, "post.json")
        if not await store.exists(relative):
            return None
        return json.loads(await store.read(relative))

    async def photo_zip(
        self, product_id: str, media_root: Path, notes: tuple[str, ...] = ()
    ) -> bytes | None:
        """The slides in order, the caption and the posting checklist in one zip; `notes` are
        added to the checklist."""
        post = await self.photo_post(product_id, media_root)
        if post is None:
            return None
        store = self.media(media_root)
        record = await self._repository.get_brief(product_id)
        package = ((record or {}).get("brief") or {}).get("post_package") or {}
        captions = package.get("captions") or []
        text = "\n\n---\n\n".join(captions) + "\n\n" if captions else ""
        text += " ".join(with_ad_hashtag(package.get("hashtags") or [])) + "\n"
        steps = [*posting_checklist(photo=True, flagged=post["flagged"]), *notes]
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for number in range(1, post["slides"] + 1):
                slide = await store.fetch(_photo_file(product_id, f"slide_{number}.jpg"))
                if slide is None:
                    return None
                archive.write(slide, f"{number:02d}.jpg")
            archive.writestr("caption.txt", text)
            archive.writestr("checklist.txt", "".join(f"[ ] {step}\n" for step in steps))
        return buffer.getvalue()

    async def make_covers(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        """Up to three cover variants from approved keyframes (the hook, the demo and the result),
        each with the cover text and the search phrase of the posting package. It makes no model
        call and picks none: see pick_cover. None without a brief."""
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        brief = record["brief"]
        package = brief.get("post_package") or {}
        if not package.get("cover_text"):
            raise KeyframeUnavailable(
                "Write the caption and hashtags first: they have the cover text"
            )
        font = caption_font()
        if font is None:
            raise StitchUnavailable("No font that draws Vietnamese was found for the cover text")
        shots = brief.get("shots") or []
        approved = {
            k["shot_index"]: k
            for k in await self._repository.list_keyframes(product_id)
            if k["status"] == "approved" and k.get("image_path") and k["shot_index"] < len(shots)
        }
        roles = [str(shot.get("role") or "") for shot in shots]
        store = self.media(media_root)
        folder = f"{video_folder(product_id)}/{COVERS_FOLDER}"
        await store.remove_tree(folder)
        variants = []
        for name, index in choose_shots(roles, sorted(approved)):
            image = await store.fetch(approved[index]["image_path"])
            if image is None:
                continue
            relative = f"{folder}/{name}.jpg"
            output = store.path(relative)
            output.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(
                render_cover,
                image,
                package["cover_text"],
                package.get("search_keyword") or "",
                font,
                output,
            )
            await store.push(relative)
            variants.append({"id": name, "shot_index": index})
        if not variants:
            raise KeyframeUnavailable("There are no approved scene images to make a cover from")
        info = {"made_at": datetime.now(UTC).isoformat(), "variants": variants, "picked": None}
        await self._write_json(media_root, f"{folder}/covers.json", info)
        return info

    async def covers(self, product_id: str, media_root: Path) -> dict[str, Any] | None:
        """The cover variants made and the one picked, or None before they are made."""
        return await self._read_json(
            media_root, f"{video_folder(product_id)}/{COVERS_FOLDER}/covers.json"
        )

    async def pick_cover(
        self, product_id: str, media_root: Path, variant: str
    ) -> dict[str, Any] | None:
        """Make a variant the video's cover.jpg and remember the choice beside the variants, so
        the results can later be compared by the cover used. ValueError for an unknown variant."""
        info = await self.covers(product_id, media_root)
        if info is None:
            return None
        if variant not in {item["id"] for item in info["variants"]}:
            raise ValueError(f"No cover variant named {variant}")
        store = self.media(media_root)
        folder = f"{video_folder(product_id)}/{COVERS_FOLDER}"
        chosen = await store.fetch(f"{folder}/{variant}.jpg")
        if chosen is None:
            raise ValueError(f"The picture of cover variant {variant} is missing; make them again")
        target = store.path(f"{video_folder(product_id)}/cover.jpg")
        await asyncio.to_thread(shutil.copyfile, chosen, target)
        await store.push(f"{video_folder(product_id)}/cover.jpg")
        info = {**info, "picked": variant, "picked_at": datetime.now(UTC).isoformat()}
        await self._write_json(media_root, f"{folder}/covers.json", info)
        return info

    async def post_zip(
        self, product_id: str, media_root: Path, notes: tuple[str, ...] = ()
    ) -> bytes | None:
        """The clean video with and without music, its cover and the text for TikTok, Facebook
        or Instagram and YouTube in one zip; `notes` are added to the end of the checklist.
        None before the video and its posting package."""
        record = await self._repository.get_brief(product_id)
        package = ((record or {}).get("brief") or {}).get("post_package")
        video = await self.video_file(product_id, media_root)
        if not package or video is None:
            return None
        plain = await self.video_file(product_id, media_root, music=False)
        store = self.media(media_root)
        cover = await store.fetch(f"{video_folder(product_id)}/cover.jpg")
        covers = await self.covers(product_id, media_root)
        subtitles = await store.fetch(f"{video_folder(product_id)}/{SUBTITLES_FILE}")
        silent = await self.video_file(product_id, media_root, SILENT_VARIANT)
        silent_plain = await self.video_file(product_id, media_root, SILENT_VARIANT, music=False)
        silent_cover = await self.media(media_root).fetch(
            f"{video_folder(product_id, SILENT_VARIANT)}/cover.jpg"
        )
        tiktok = "\n\n---\n\n".join(package["captions"]) + "\n\n" + " ".join(package["hashtags"])
        if package.get("search_keyword"):
            tiktok = (
                f"Từ khoá tìm kiếm: {package['search_keyword']}\n"
                f"Chữ bìa: {package['cover_text']}\n\n{tiktok}\n\n"
                f"Bình luận ghim:\n{package['pinned_comment']}"
            )
        if package.get("playlist"):
            tiktok = f"Danh sách phát: {package['playlist']}\n{tiktok}"
        steps = list(package.get("checklist") or posting_checklist())
        steps += package.get("cross_post_checklist") or []
        if silent is not None:
            steps.append(SILENT_STEP)
        steps += notes
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(video, "video.mp4")
            if plain is not None and plain != video:
                archive.write(plain, NO_MUSIC_VIDEO)
            if cover is not None:
                archive.write(cover, "cover.jpg")
            for item in (covers or {}).get("variants") or []:
                other = await store.fetch(
                    f"{video_folder(product_id)}/{COVERS_FOLDER}/{item['id']}.jpg"
                )
                if other is not None:
                    archive.write(other, f"{COVERS_FOLDER}/{item['id']}.jpg")
            if subtitles is not None:
                archive.write(subtitles, SUBTITLES_FILE)
            if silent is not None:
                archive.write(silent, SILENT_ZIP_NAME)
            if silent_plain is not None and silent_plain != silent:
                archive.write(silent_plain, SILENT_ZIP_NO_MUSIC)
            if silent is not None and silent_cover is not None:
                archive.write(silent_cover, "cover_silent.jpg")
            archive.writestr("tiktok.txt", tiktok + "\n")
            if "facebook" in package:
                archive.writestr("facebook.txt", package["facebook"]["caption"] + "\n")
                if "shopee" in package:
                    shopee = package["shopee"]["caption"]
                    archive.writestr(
                        "shopee.txt",
                        f"{shopee}\n\nLink sản phẩm: {package.get('product_url') or ''}\n"
                        "(gắn sản phẩm trong app Shopee, không dán link TikTok Shop)\n",
                    )
                    archive.writestr("share.txt", package["share"] + "\n")
                youtube = package["youtube"]
                archive.writestr(
                    "youtube.txt",
                    f"Tiêu đề:\n{youtube['title']}\n\nMô tả:\n{youtube['description']}\n",
                )
            archive.writestr("checklist.txt", "".join(f"[ ] {step}\n" for step in steps))
        return buffer.getvalue()

    async def preflight(
        self, product_id: str, media_root: Path, output: str, originality: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """The "Ready to post?" checks of one output (video, hook_N, reply_N, silent or photos),
        or None when it is not made. `originality` is its stored verdict, None when not compared."""
        record = await self._repository.get_brief(product_id)
        if record is None:
            return None
        brief = record["brief"]
        package = brief.get("post_package")
        shots = brief.get("shots") or [{}]
        first = shots[0]
        variant = "" if output in ("video", "photos") else output
        kind = output.split("_")[0] if "_" in output else output
        context = Context(
            kind=kind,
            package=package,
            first_line=str(first.get("voiceover") or ""),
            first_text=str(first.get("on_screen_text") or ""),
            originality=originality,
            series=await self.series(product_id),
            flagged_words=self._flagged_words,
        )
        if package:
            safe = {"captions": [], "cover_text": "", "pinned_comment": "", **package}
            context.flagged_found = self._flagged_text(brief, safe)
        store = self.media(media_root)
        if output == "photos":
            post = await self.photo_post(product_id, media_root)
            if post is None:
                return None
            context.flagged_found += [
                {"where": "photo post", "words": [word]} for word in post.get("flagged") or []
            ]
        else:
            folder = video_folder(product_id, variant)
            built = await self._read_json(media_root, f"{folder}/video.json")
            if built is None or not await store.exists(f"{folder}/video.mp4"):
                return None
            context.built = built
            context.has_cover = await store.exists(f"{folder}/cover.jpg")
            if output == "video":
                context.covers = await self.covers(product_id, media_root)
            if kind == "hook":
                context.first_line = str(built.get("hook") or context.first_line)
                context.flagged_found += [
                    {"where": "hook", "words": words}
                    for words in [flagged(context.first_line, self._flagged_words)]
                    if words
                ]
            if kind == "silent":
                texts = built.get("texts") or [""]
                context.first_line, context.first_text = "", str(texts[0])
            if kind == "reply":
                saved = await self._read_json(media_root, _replies_file(product_id)) or {}
                answer = next(
                    (r["answer"] for r in saved.get("replies") or [] if r["id"] == output), ""
                )
                words = flagged(str(answer), self._flagged_words)
                context.flagged_found = [{"where": "answer", "words": words}] if words else []
        return summarize(product_checks(context))

    async def originality_drafts(self, product_id: str, media_root: Path) -> list[OutputDraft]:
        """Every finished output of the product this project is for, in each of its projects:
        the main video, its hook variants, replies and silent version, and the photo post."""
        product = product_of(product_id)
        store = self.media(media_root)
        drafts = []
        for record in await self._repository.list_briefs():
            project = record["product_id"]
            if product_of(project) != product:
                continue
            shots = record["brief"].get("shots") or []
            title = str(record["brief"].get("title") or "")
            saved = await self._read_json(media_root, _replies_file(project)) or {}
            answers = {r["id"]: r["answer"] for r in saved.get("replies") or []}
            hooks = [h["id"] for h in await self.hooks(project, media_root)]
            for variant in ["", *hooks, *answers, SILENT_VARIANT]:
                where = video_folder(project, variant)
                built = await self._read_json(media_root, f"{where}/video.json")
                video = await store.fetch(f"{where}/video.mp4") if built else None
                if built is None or video is None:
                    continue
                attempts = built.get("clip_attempts") or {}
                used = sorted(int(index) for index in attempts if int(index) < len(shots))
                said = [str(shots[index].get("voiceover") or "") for index in used]
                opening = str(shots[used[0]].get("on_screen_text") or "") if used else ""
                kind = (
                    "reply"
                    if variant in answers
                    else "silent"
                    if variant == SILENT_VARIANT
                    else "hook"
                    if variant
                    else "video"
                )
                if kind == "hook" and said:
                    said[0] = opening = str(built.get("hook") or "")
                if kind == "silent":  # what it says is its text on screen
                    said = [str(text) for text in built.get("texts") or []]
                    opening = said[0] if said else ""
                if kind == "reply":
                    said, opening = [answers[variant]], ""
                drafts.append(
                    OutputDraft(
                        output_id=f"video:{project}" + (f"/{variant}" if variant else ""),
                        kind=kind,
                        group_id=project,
                        title=title,
                        files=(video,),
                        clips=tuple(
                            f"clips/{project}/shot_{i}.mp4#{attempts[str(i)]}" for i in used
                        ),
                        voiceover=" ".join(said),
                        hook=opening,
                    )
                )
            post = await self.photo_post(project, media_root)
            slides = [
                await store.fetch(_photo_file(project, f"slide_{number}.jpg"))
                for number in range(1, (post or {}).get("slides", 0) + 1)
            ]
            if post is None or None in slides:
                continue
            shown = {int(index): tries for index, tries in (post.get("keyframes") or {}).items()}
            texts = [
                str(shots[i].get("on_screen_text") or "") for i in sorted(shown) if i < len(shots)
            ]
            drafts.append(
                OutputDraft(
                    output_id=f"photos:{project}",
                    kind="photos",
                    group_id=project,
                    title=title,
                    files=tuple(slide for slide in slides if slide is not None),
                    clips=tuple(
                        f"keyframes/{project}/shot_{i}.jpg#{tries}"
                        for i, tries in sorted(shown.items())
                    ),
                    voiceover=" ".join(texts),
                    hook=texts[0] if texts else "",
                )
            )
        return drafts

    async def delete_product(self, product_id: str, media_root: Path) -> bool:
        """Delete a product with its brief, images, clips and video; it is not collected again."""
        projects = [product_id] + [
            record["product_id"]
            for record in await self._repository.list_briefs()
            if record["product_id"] != product_id and product_of(record["product_id"]) == product_id
        ]
        deleted = await self._repository.delete_product(product_id)
        if deleted:
            store = self.media(media_root)
            await store.remove(_reviews_file(product_id))
            for project in projects:
                for folder in _WORK_FOLDERS:
                    await store.remove_tree(f"{folder}/{project}")
        return deleted

    async def start_over(self, product_id: str, media_root: Path) -> bool:
        """Throw away the script, images, clips and video of a product; it and its person stay."""
        if await self._repository.get_brief(product_id) is None:
            return False
        await self._repository.clear_work(product_id)
        store = self.media(media_root)
        for folder in _WORK_FOLDERS:
            await store.remove_tree(f"{folder}/{product_id}")
        await self._log(
            product_id, "brief", "reset", "Started over: the script and all made files were removed"
        )
        return True

    async def set_image_status(self, image_id: str, status: str) -> bool:
        return await self._repository.set_image_status(image_id, status)

    async def queue(self, limit: int) -> list[str]:
        return await self._repository.queue(limit)

    async def details(self, include_junk: bool = False, lean: bool = False) -> list[dict[str, Any]]:
        products = [_with_category(p) for p in await self._repository.list_details(lean)]
        return products if include_junk else [p for p in products if junk_reason(p) is None]

    async def download_media(self, media_root: Path) -> MediaDownloadReport:
        return await download_product_media(await self.details(), media_root)

    async def listing(self) -> list[dict[str, Any]]:
        return await self._repository.list_listing()

    async def detail(self, product_id: str) -> dict[str, Any] | None:
        return await self._repository.get_detail(product_id)

    async def select(self, product_id: str) -> bool:
        """Mark a product for content. Every product draws on the one shared reference pool."""
        if await self._repository.get_detail(product_id) is None:
            return False
        await self._repository.select_product(product_id, GENERAL_TYPE)
        return True

    async def selections(self) -> dict[str, str | None]:
        return await self._repository.selections()

    async def profiles(self) -> list[ReferenceProfile]:
        return await self._repository.list_profiles()

    async def update_profile(self, profile: ReferenceProfile) -> bool:
        return await self._repository.update_profile(profile)

    async def export_workbook(self) -> bytes:
        return build_workbook(await self.details())


def _video(product: dict[str, Any]) -> dict[str, Any] | None:
    raw = product.get("raw_product_info") or {}
    return raw.get("header_video") or raw.get("desc_video")


def _sheet(book: Workbook, title: str, header: list[str], rows: list[list[Any]]) -> None:
    sheet = book.create_sheet(title)
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(
            [json.dumps(v, ensure_ascii=False) if isinstance(v, dict | list) else v for v in row]
        )
    sheet.freeze_panes = "A2"


def build_workbook(products: list[dict[str, Any]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    rows = []
    for product in products:
        stars = product.get("rating_distribution") or {}
        shop = product.get("shop") or {}
        ship = product.get("shipping") or {}
        seller = product.get("seller") or {}
        price = product.get("price") or {}
        video = _video(product)
        rows.append(
            [
                product["product_id"],
                product.get("title"),
                str(product.get("url", "")).split("?")[0],
                " > ".join(product.get("categories") or []),
                seller.get("name"),
                seller.get("id"),
                price.get("sale"),
                price.get("original"),
                price.get("discount"),
                price.get("currency"),
                product.get("sold_count"),
                product.get("rating"),
                product.get("review_count"),
                *(stars.get(str(star)) for star in (5, 4, 3, 2, 1)),
                ship.get("free_shipping"),
                ship.get("delivery_name"),
                seller.get("rating"),
                shop.get("followers_count"),
                shop.get("on_sell_product_count"),
                len(product.get("images") or []),
                len(product.get("variants") or []),
                bool(video),
                (video or {}).get("duration"),
                (product.get("images") or [None])[0],
                product.get("description"),
                product.get("specifications"),
            ]
        )
    _sheet(
        book,
        "products",
        [
            "product_id", "title", "url", "category_path", "shop_name", "seller_id",
            "price_sale", "price_original", "discount", "currency", "sold_count", "rating",
            "review_count", "star_5", "star_4", "star_3", "star_2", "star_1", "free_shipping",
            "delivery", "shop_rating", "shop_followers", "shop_products", "images_count",
            "variants_count", "has_video", "video_seconds", "main_image", "description",
            "specifications",
        ],
        rows,
    )  # fmt: skip
    _sheet(
        book,
        "variants",
        ["product_id", "sku_id", "variant", "price", "original_price", "stock", "status"],
        [
            [
                p["product_id"],
                v.get("sku_id"),
                v.get("variant"),
                v.get("price"),
                v.get("original_price"),
                v.get("stock"),
                v.get("status"),
            ]
            for p in products
            for v in p.get("variants") or []
        ],
    )
    _sheet(
        book,
        "images",
        ["product_id", "position", "url"],
        [
            [p["product_id"], i + 1, url]
            for p in products
            for i, url in enumerate(p.get("images") or [])
        ],
    )
    video_rows = []
    for product in products:
        video = _video(product)
        for info in (video or {}).get("video_infos") or []:
            video_rows.append(
                [
                    product["product_id"],
                    video.get("id"),
                    video.get("duration"),
                    info.get("width"),
                    info.get("height"),
                    info.get("size"),
                    info.get("format"),
                    info.get("main_url"),
                    info.get("url_expire"),
                    video.get("post_url"),
                ]
            )
    _sheet(
        book,
        "videos",
        [
            "product_id", "video_id", "duration_s", "width", "height", "size_bytes",
            "format", "url", "url_expires_unix", "cover_url",
        ],
        video_rows,
    )  # fmt: skip
    _sheet(
        book,
        "specifications",
        ["product_id", "name", "value"],
        [
            [p["product_id"], k, v]
            for p in products
            for k, v in (p.get("specifications") or {}).items()
        ],
    )
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
