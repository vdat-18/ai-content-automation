"""LIVE clips: keep the user's own LIVE recording, find where each product is talked about and cut
vertical clips from the stretches they pick."""

from __future__ import annotations

import asyncio
import io
import shutil
import time
import uuid
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from loguru import logger

from .clips import _run, cover_frame, video_seconds
from .disclosure import flagged
from .dubbing import Segment, has_audio
from .dubs import Transcriber, transcribe
from .live_clips import Product, find_candidates, window_text
from .live_cut import (
    caption_cues,
    clip_caption,
    clip_checklist,
    cut_clip,
    price_sticker,
)
from .live_repository import PostgresLiveRepository
from .media_store import MediaStore, RemoteMedia
from .originality import OutputDraft
from .repositories import ProductRepository

MIN_SECONDS = 30  # shortest recording
MAX_SECONDS = 3 * 3600 + 600  # longest recording: about three hours
MAX_BYTES = 4 * 1024**3  # largest file; the local disk keeps it as a working copy
MANUAL_SECONDS = (5, 90)  # the shortest and longest clip a person may ask for by hand
STALE_UPLOAD_SECONDS = 24 * 3600  # an upload that crashed leaves its partial file behind


class LiveUnavailable(RuntimeError):
    """The recording cannot be processed (or a step failed); the message says why."""


def remove_stale_uploads(media_root: Path, max_age: float = STALE_UPLOAD_SECONDS) -> int:
    """Delete the partial files of uploads that crashed (`lives/incoming-*` older than `max_age`)."""
    removed = 0
    for path in (Path(media_root) / "lives").glob("incoming-*"):
        if path.is_file() and time.time() - path.stat().st_mtime > max_age:
            path.unlink(missing_ok=True)
            removed += 1
    if removed:
        logger.info("Removed {} stale LIVE upload file(s)", removed)
    return removed


def _folder(live_id: str) -> str:
    return f"lives/{live_id}"


def _clip_folder(live_id: str, number: int) -> str:
    return f"{_folder(live_id)}/clip_{number}"


async def extract_audio(video: Path, output: Path) -> None:
    """The sound of the recording as 16 kHz mono wav, the form the speech model reads."""
    await _run(
        "ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le", str(output),
    )  # fmt: skip


class LiveService:
    def __init__(
        self,
        repository: PostgresLiveRepository,
        products: ProductRepository,
        remote_media: RemoteMedia | None = None,
        transcriber: Transcriber = transcribe,
        flagged_words: tuple[str, ...] = (),
    ) -> None:
        self._repository = repository
        self._products = products
        self._remote_media = remote_media
        self._transcriber = transcriber
        self._flagged_words = flagged_words

    def media(self, media_root: Path) -> MediaStore:
        return MediaStore(Path(media_root), self._remote_media)

    async def get(self, live_id: str) -> dict[str, Any] | None:
        return await self._repository.get(live_id)

    async def list(self) -> list[dict[str, Any]]:
        return await self._repository.list()

    async def mark(self, live_id: str, status: str, message: str = "") -> None:
        await self._repository.update(live_id, status=status, message=message)

    async def claim(self, live_id: str, message: str) -> bool:
        return await self._repository.claim(live_id, message)

    async def create(self, media_root: Path, upload: Path, title: str) -> dict[str, Any]:
        """Keep an uploaded recording (the file at `upload` is moved into the media folder)."""
        try:
            if shutil.which("ffprobe") is None:
                raise LiveUnavailable("ffmpeg is not installed on this machine")
            seconds = await video_seconds(upload)
            if not MIN_SECONDS <= seconds <= MAX_SECONDS:
                raise ValueError(
                    f"Use a recording between {MIN_SECONDS} seconds and "
                    f"{MAX_SECONDS // 3600} hours 10 minutes long"
                )
            if not await has_audio(upload):
                raise ValueError("The recording has no sound, so there is nothing to find in it")
        except (ValueError, LiveUnavailable):
            upload.unlink(missing_ok=True)
            raise
        live_id = uuid.uuid4().hex[:12]
        target = self.media(media_root).path(f"{_folder(live_id)}/source.mp4")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(upload, target)
        await self._repository.create(live_id, " ".join(title.split())[:200], round(seconds))
        record = await self._repository.get(live_id)
        assert record is not None
        return record

    async def _source(self, live_id: str, media_root: Path) -> Path:
        source = await self.media(media_root).fetch(f"{_folder(live_id)}/source.mp4")
        if source is None:
            raise LiveUnavailable("The recording file is missing; upload it again")
        return source

    async def _record(self, live_id: str) -> dict[str, Any]:
        record = await self._repository.get(live_id)
        if record is None:
            raise LiveUnavailable("No such LIVE recording")
        return record

    async def analyze(self, live_id: str, media_root: Path) -> dict[str, Any]:
        """Transcribe the recording (once) and find the stretches that talk about a product.
        Clips added by hand are kept; the found ones are replaced."""
        record = await self._record(live_id)
        if record["transcribed"]:
            segments = await self._segments(live_id)
        else:
            source = await self._source(live_id, media_root)
            await self.mark(live_id, "running", "Listening to the recording (this takes a while)")
            audio = self.media(media_root).path(f"{_folder(live_id)}/audio.wav")
            try:
                await extract_audio(source, audio)
                language, segments = await self._transcriber(
                    audio, media_root.parent / "whisper", float(record["seconds"] or 0)
                )
            finally:
                audio.unlink(missing_ok=True)
            if not segments:
                raise LiveUnavailable("No speech was found in the recording")
            await self._repository.update(
                live_id,
                language=language,
                transcript=[
                    {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text}
                    for s in segments
                ],
            )
        await self.mark(live_id, "running", "Looking for the products you talk about")
        products = [
            Product(str(detail["product_id"]), str(detail["title"]))
            for detail in await self._products.list_details(lean=True)
            if detail.get("title") and detail.get("product_id")
        ]
        found = [
            {
                **asdict(c),
                "id": f"{c.product_id}@{round(c.start)}",
                "seconds": round(c.end - c.start),
                "source": "auto",
            }
            for c in await asyncio.to_thread(find_candidates, segments, products)
        ]
        manual = [c for c in record["candidates"] if c["source"] == "manual"]
        await self._repository.update(
            live_id, status="ready", message="", candidates=[*found, *manual]
        )
        return await self._record(live_id)

    async def _segments(self, live_id: str) -> list[Segment]:
        return [
            Segment(s["start"], s["end"], s["text"])
            for s in await self._repository.transcript(live_id)
        ]

    async def add_manual(
        self, live_id: str, start: float, end: float, product_id: str | None
    ) -> dict[str, Any]:
        """Add a clip window chosen by hand (not snapped to sentences)."""
        record = await self._record(live_id)
        if not record["transcribed"]:
            raise LiveUnavailable("Listen to the recording first")
        low, high = MANUAL_SECONDS
        if not low <= end - start <= high:
            raise ValueError(f"A clip must be between {low} and {high} seconds long")
        if start < 0 or end > float(record["seconds"] or 0) + 0.5:
            raise ValueError("The clip must lie inside the recording")
        title = ""
        if product_id:
            detail = await self._products.get_detail(product_id)
            if detail is None:
                raise ValueError("No such product")
            title = str(detail.get("title") or "")
        number = 1 + max(
            (int(c["id"][1:]) for c in record["candidates"] if c["source"] == "manual"), default=0
        )
        window = window_text(await self._segments(live_id), start, end)
        candidate = {
            "id": f"m{number}",
            "source": "manual",
            "product_id": product_id,
            "title": title,
            "start": round(start, 2),
            "end": round(end, 2),
            "seconds": round(end - start),
            "mentions": 0,
            "density": 0.0,
            "share": 0.0,
            "text": window,
        }
        await self._repository.update(live_id, candidates=[*record["candidates"], candidate])
        return await self._record(live_id)

    async def cut(
        self,
        live_id: str,
        media_root: Path,
        candidate_ids: list[str],
        *,
        captions: bool = True,
        music: bool = False,
        price: bool = False,
        ad_label: bool = True,
    ) -> dict[str, Any]:
        """Cut a 9:16 clip for each picked window. Cutting a window again replaces its clip."""
        record = await self._record(live_id)
        if not record["transcribed"]:
            raise LiveUnavailable("Listen to the recording first")
        by_id = {c["id"]: c for c in record["candidates"]}
        chosen = [by_id[i] for i in dict.fromkeys(candidate_ids) if i in by_id]
        if not chosen:
            raise LiveUnavailable("Pick at least one stretch to cut")
        source = await self._source(live_id, media_root)
        segments = await self._segments(live_id)
        clips = list(record["clips"])
        for position, candidate in enumerate(chosen, 1):
            await self.mark(live_id, "running", f"Cutting clip {position} of {len(chosen)}")
            known = next((c for c in clips if c["candidate_id"] == candidate["id"]), None)
            number = known["n"] if known else 1 + max((c["n"] for c in clips), default=0)
            made = await self._cut_one(
                live_id, media_root, source, segments, candidate, number,
                captions=captions, music=music, price=price, ad_label=ad_label,
            )  # fmt: skip
            clips = sorted([c for c in clips if c["n"] != number] + [made], key=lambda c: c["n"])
            await self._repository.update(live_id, clips=clips)
        await self.mark(live_id, "ready")
        return await self._record(live_id)

    async def _cut_one(
        self,
        live_id: str,
        media_root: Path,
        source: Path,
        segments: list[Segment],
        candidate: dict[str, Any],
        number: int,
        *,
        captions: bool,
        music: bool,
        price: bool,
        ad_label: bool,
    ) -> dict[str, Any]:
        store = self.media(media_root)
        relative = _clip_folder(live_id, number)
        folder = store.path(relative)
        folder.mkdir(parents=True, exist_ok=True)
        start, end = float(candidate["start"]), float(candidate["end"])
        product_id = candidate["product_id"]
        detail = await self._products.get_detail(product_id) if product_id else None
        brief = (await self._products.get_brief(product_id) if product_id else None) or {}
        sticker = price_sticker(detail, folder) if price else None
        try:
            await cut_clip(
                source, folder / "clip.mp4",
                start=start, end=end,
                cues=caption_cues(segments, start, end) if captions else [],
                ad_label=ad_label, price=sticker, music=music,
            )  # fmt: skip
        finally:
            if sticker is not None:
                sticker.unlink(missing_ok=True)
        await cover_frame(folder / "clip.mp4", folder / "cover.jpg")
        for name in ("clip.mp4", "cover.jpg"):
            await store.push(f"{relative}/{name}")
        said = window_text(segments, start, end)
        words = flagged(said, self._flagged_words)
        caption, hashtags, keyword = clip_caption(
            detail, str((brief.get("brief") or {}).get("search_keyword") or ""), ad_label
        )
        return {
            "n": number,
            "candidate_id": candidate["id"],
            "product_id": product_id,
            "title": candidate["title"],
            "start": start,
            "end": end,
            "seconds": round(end - start),
            "caption": caption,
            "hashtags": hashtags,
            "search_keyword": keyword,
            "flagged": words,
            "options": {
                "captions": captions,
                "music": music,
                "price": sticker is not None,
                "ad_label": ad_label,
            },
            "checklist": clip_checklist(
                ad_label=ad_label, flagged_words=words, price_shown=sticker is not None
            ),
        }

    def _clip(self, record: dict[str, Any], number: int) -> dict[str, Any]:
        clip = next((c for c in record["clips"] if c["n"] == number), None)
        if clip is None:
            raise LiveUnavailable("That clip is not made yet")
        return clip

    async def clip_file(self, live_id: str, number: int, media_root: Path, name: str) -> Path:
        self._clip(await self._record(live_id), number)
        path = await self.media(media_root).fetch(f"{_clip_folder(live_id, number)}/{name}")
        if path is None:
            raise LiveUnavailable("That file is not made yet")
        return path

    async def package_zip(
        self, live_id: str, number: int, media_root: Path, notes: tuple[str, ...] = ()
    ) -> bytes:
        """The clip, its cover, the text to post with it and the checklist, in one zip; `notes`
        are added to the checklist."""
        clip = self._clip(await self._record(live_id), number)
        video = await self.clip_file(live_id, number, media_root, "clip.mp4")
        cover = await self.media(media_root).fetch(f"{_clip_folder(live_id, number)}/cover.jpg")
        text = "\n\n".join(part for part in (clip["caption"], " ".join(clip["hashtags"])) if part)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(video, "video.mp4")
            if cover is not None:
                archive.write(cover, "cover.jpg")
            archive.writestr("caption.txt", text + "\n")
            steps = [*clip["checklist"], *notes]
            archive.writestr("checklist.txt", "".join(f"[ ] {step}\n" for step in steps))
        return buffer.getvalue()

    async def originality_draft(
        self, live_id: str, number: int, media_root: Path
    ) -> OutputDraft | None:
        """The clip as the originality guard compares it; None before it is made. Its source is
        the stretch of the recording it was cut from."""
        record = await self._record(live_id)
        clip = next((c for c in record["clips"] if c["n"] == number), None)
        video = await self.media(media_root).fetch(f"{_clip_folder(live_id, number)}/clip.mp4")
        if clip is None or video is None:
            return None
        said = window_text(await self._segments(live_id), clip["start"], clip["end"])
        return OutputDraft(
            output_id=f"live:{live_id}/clip_{number}",
            kind="live",
            group_id=live_id,
            title=clip["title"] or record["title"],
            files=(video,),
            clips=(f"live:{live_id}@{clip['start']:.0f}-{clip['end']:.0f}",),
            voiceover=said,
            hook=said.split(".")[0][:200],
        )

    async def remove(self, live_id: str, media_root: Path) -> bool:
        if not await self._repository.delete(live_id):
            return False
        await self.media(media_root).remove_tree(_folder(live_id))
        return True
