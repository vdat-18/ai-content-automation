"""Dub projects: keep a source video, translate what it says, voice it in Vietnamese, post text."""

from __future__ import annotations

import asyncio
import io
import shutil
import uuid
import zipfile
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from loguru import logger

from ai_content.platform.ai_usage import (
    AIUsageCompletion,
    AIUsageFilters,
    AIUsageRepository,
    AIUsageStart,
    AIUsageTracker,
)

from .clips import cover_frame, video_seconds
from .disclosure import disclose, flagged, posting_checklist, with_ad_hashtag
from .dub_repository import PostgresDubRepository
from .dubbing import (
    MAX_SECONDS,
    OWN_SECONDS,
    DubModel,
    DubUnavailable,
    Segment,
    caption_cues,
    clean_creator,
    credit_text,
    cut_video,
    has_audio,
    join_videos,
    listen,
    make_voice_track,
    mix_video,
    slot_seconds,
    word_budget,
)
from .media_store import MediaStore, RemoteMedia
from .originality import OutputDraft, stamp_of
from .preflight import dub_checks, summarize
from .shortening import VoiceShortener
from .speech import DEFAULT_VOICE, SpeechClient
from .subtitles import dub_srt, dub_transcript
from .word_timing import word_starts

AI_LABEL_REMINDER = "Video này được lồng tiếng bằng AI. Hãy bật nhãn nội dung do AI tạo khi đăng."
OWN_PART_MISSING = (
    "Add your own part first: a few seconds of your face, your voice or the real product. "
    "A video that only changes the voice counts as unoriginal on TikTok Shop."
)
Transcriber = Callable[[Path, Path, float], Awaitable[tuple[str, list[Segment]]]]


async def transcribe(video: Path, model_dir: Path, total: float) -> tuple[str, list[Segment]]:
    return await asyncio.to_thread(listen, video, model_dir, total)


def _folder(dub_id: str) -> str:
    return f"dubs/{dub_id}"


class DubService:
    def __init__(
        self,
        repository: PostgresDubRepository,
        model: DubModel | None = None,
        speaker: SpeechClient | None = None,
        shortener: VoiceShortener | None = None,
        remote_media: RemoteMedia | None = None,
        usage: AIUsageTracker | None = None,
        transcriber: Transcriber = transcribe,
        ledger: AIUsageRepository | None = None,
        flagged_words: tuple[str, ...] = (),
    ) -> None:
        self._repository = repository
        self._model = model
        self._speaker = speaker
        self._shortener = shortener
        self._remote_media = remote_media
        self._usage = usage
        self._transcriber = transcriber
        self._ledger = ledger
        self._flagged_words = flagged_words

    def media(self, media_root: Path) -> MediaStore:
        return MediaStore(Path(media_root), self._remote_media)

    async def get(self, dub_id: str) -> dict[str, Any] | None:
        return await self._repository.get(dub_id)

    async def list(self) -> list[dict[str, Any]]:
        return await self._repository.list()

    async def create(
        self,
        media_root: Path,
        content: bytes,
        source_url: str,
        creator: str,
        title: str,
        start: float = 0.0,
        end: float | None = None,
    ) -> dict[str, Any]:
        """Keep an uploaded video with the source it came from; the source is required.

        With `start` or `end`, only that part of the video is kept, so a part of a long video can
        be dubbed.
        """
        parsed = urlsplit(source_url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("The source must be the web address of the original video")
        if shutil.which("ffprobe") is None:
            raise DubUnavailable("ffmpeg is not installed on this machine")
        dub_id = uuid.uuid4().hex[:12]
        store = self.media(media_root)
        relative = f"{_folder(dub_id)}/source.mp4"
        try:
            path = await self._keep_part(store, dub_id, content, start, end)
            seconds = await video_seconds(path)
            if not 1 <= seconds <= MAX_SECONDS:
                raise DubUnavailable(
                    f"Use a video (or a part) between 1 and {MAX_SECONDS} seconds long"
                )
        except (ValueError, DubUnavailable):
            await store.remove_tree(_folder(dub_id))
            raise
        await store.push(relative)
        await self._repository.create(
            dub_id,
            source_url.strip(),
            clean_creator(creator),
            " ".join(title.split())[:200],
        )
        await self._repository.update(dub_id, seconds=round(seconds))
        record = await self._repository.get(dub_id)
        assert record is not None
        return record

    async def _keep_part(
        self, store: MediaStore, dub_id: str, content: bytes, start: float, end: float | None
    ) -> Path:
        """Write the upload as source.mp4, cut to the asked part when there is one."""
        source = store.path(f"{_folder(dub_id)}/source.mp4")
        source.parent.mkdir(parents=True, exist_ok=True)
        if not start and end is None:
            source.write_bytes(content)
            return source
        upload = source.with_name("upload")
        upload.write_bytes(content)
        try:
            length = await video_seconds(upload)
            stop = length if end is None else end
            if not 0 <= start < stop <= length + 0.05:
                raise ValueError(
                    f"The part must start before it ends and lie inside the {length:.0f} s video"
                )
            await cut_video(upload, source, start, min(stop, length))
        finally:
            upload.unlink(missing_ok=True)
        return source

    async def mark(self, dub_id: str, status: str, message: str = "") -> None:
        await self._repository.update(dub_id, status=status, message=message)

    async def _count(
        self, dub_id: str, operation: str, backend: str, client: Any, count: int
    ) -> None:
        """Write paid calls to the usage ledger; it must never break the step it counts."""
        if self._usage is None:
            return
        try:
            event = await self._usage.start(
                AIUsageStart(
                    workstream="video_dub",
                    operation=operation,
                    backend=backend,
                    model=str(getattr(client, "model", "unknown")),
                    run_id=dub_id,
                )
            )
            await self._usage.succeed(
                event, AIUsageCompletion(request_count=count, output_count=count)
            )
        except Exception as error:  # noqa: BLE001
            logger.warning("Could not write the usage of {}: {}", operation, error)

    async def translate(self, dub_id: str, media_root: Path) -> dict[str, Any]:
        """Listen to the video and write the Vietnamese line of every spoken piece."""
        record = await self._repository.get(dub_id)
        if record is None:
            raise DubUnavailable("No such dub")
        if self._model is None:
            raise DubUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        total = float(record["seconds"] or 0)
        source = await self.media(media_root).fetch(f"{_folder(dub_id)}/source.mp4")
        if source is None:
            raise DubUnavailable("The source video file is missing")
        await self.mark(dub_id, "running", "Listening to the video")
        language, segments = await self._transcriber(source, media_root.parent / "whisper", total)
        if not segments:
            raise DubUnavailable("No speech was found in the video, so there is nothing to dub")
        slots = slot_seconds(segments, total)
        await self.mark(dub_id, "running", "Translating into Vietnamese")
        lines = await self._model.translate(segments, slots, language)
        await self._count(dub_id, "translate", "llm", self._model, 1)
        lines = await self._fit(dub_id, lines, slots)
        pieces = [
            {
                "start": round(s.start, 2),
                "end": round(s.end, 2),
                "slot": round(slot, 2),
                "text": s.text,
                "vi": line,
                "flags": flagged(line, self._flagged_words),
            }
            for s, slot, line in zip(segments, slots, lines, strict=True)
        ]
        await self._repository.update(
            dub_id, status="translated", message="", source_language=language, segments=pieces
        )
        return await self._record(dub_id)

    async def _fit(self, dub_id: str, lines: list[str], slots: list[float]) -> list[str]:
        """Shorten a line with more words than its piece of the video can say."""
        if self._shortener is None:
            return lines
        fitted, calls = [], 0
        for line, slot in zip(lines, slots, strict=True):
            limit = word_budget(slot)
            if len(line.split()) > limit:
                line = await self._shortener.shorten(line, limit) or line
                calls += 1
            fitted.append(line)
        if calls:
            await self._count(dub_id, "shorten", "llm", self._shortener, calls)
        return fitted

    async def edit_lines(self, dub_id: str, lines: dict[int, str]) -> dict[str, Any] | None:
        """Replace the Vietnamese lines a person changed; the pieces and their times stay."""
        record = await self._repository.get(dub_id)
        if record is None:
            return None
        pieces = list(record["segments"] or [])
        if not pieces:
            raise DubUnavailable("Translate the video first")
        for index, text in lines.items():
            if not 0 <= index < len(pieces):
                raise ValueError(f"Piece {index} does not exist")
            line = " ".join(text.split())
            pieces[index] = {
                **pieces[index],
                "vi": line,
                "flags": flagged(line, self._flagged_words),
            }
        await self._repository.update(dub_id, segments=pieces)
        return await self._record(dub_id)

    async def dub(
        self,
        dub_id: str,
        media_root: Path,
        *,
        captions: bool = True,
        music: bool = True,
        original: bool = False,
        ad_label: bool = True,
    ) -> dict[str, Any]:
        """Read the lines aloud, mix them over the picture and write the post text.

        With `original`, the sound of the source stays quietly under the new voice. With
        `ad_label` (a video that sells something), "Quảng cáo" stays on the picture and #quangcao
        leads the hashtags. The source line is on the picture either way, and the file carries
        the AI mark.
        """
        record = await self._repository.get(dub_id)
        if record is None:
            raise DubUnavailable("No such dub")
        pieces = record["segments"] or []
        if not pieces:
            raise DubUnavailable("Translate the video first")
        if self._speaker is None:
            raise DubUnavailable("Text-to-speech is not configured (AIC_TTS_MODEL)")
        if self._model is None:
            raise DubUnavailable("The AI model is not configured (AIC_SCREENING_API_KEY)")
        total = float(record["seconds"] or 0)
        store = self.media(media_root)
        source = await store.fetch(f"{_folder(dub_id)}/source.mp4")
        if source is None:
            raise DubUnavailable("The source video file is missing")
        segments = [Segment(p["start"], p["end"], p["text"]) for p in pieces]
        texts = [str(p["vi"]) for p in pieces]
        slots = [float(p["slot"]) for p in pieces]
        credit = credit_text(record["creator"], record["source_url"])
        folder = store.path(_folder(dub_id))
        await self.mark(dub_id, "running", "Reading the lines aloud")
        voice = folder / "voice.wav"
        spoken = await make_voice_track(
            self._speaker,
            texts,
            segments,
            slots,
            total,
            voice,
            DEFAULT_VOICE,
            partial(word_starts, model_dir=media_root.parent / "whisper"),
        )
        await self._count(dub_id, "voice", "tts", self._speaker, len(spoken))
        await self.mark(dub_id, "running", "Mixing the video")
        output = folder / "dub.mp4"
        await mix_video(
            source,
            voice,
            output,
            total=total,
            cues=caption_cues(spoken, total, credit, words=captions, ad_label=ad_label),
            music=music,
            original=original,
        )
        await disclose(output, dubbed=True, ad_label=False)  # the label is already drawn
        await cover_frame(output, folder / "cover.jpg")
        for name in ("dub.mp4", "cover.jpg"):
            await store.push(f"{_folder(dub_id)}/{name}")
        voice.unlink(missing_ok=True)
        await self.mark(dub_id, "running", "Writing the caption")
        post = await self._model.write_post(" ".join(texts), credit)
        await self._count(dub_id, "post", "llm", self._model, 1)
        link = f"{credit}\n{record['source_url']}"
        captions_out = [f"{caption}\n\n{link}" for caption in post["captions"]]
        said = [flagged(text, self._flagged_words) for text in texts + post["captions"]]
        package = {
            "captions": captions_out,
            "hashtags": with_ad_hashtag(post["hashtags"]) if ad_label else post["hashtags"],
            "credit": credit,
            "ai_label_reminder": AI_LABEL_REMINDER,
            "too_fast_pieces": [i + 1 for i, item in enumerate(spoken) if item.overflow],
            "flagged_pieces": [i + 1 for i, words in enumerate(said[: len(texts)]) if words],
            "checklist": posting_checklist(
                dubbed=True, ad=ad_label, flagged=[word for words in said for word in words]
            ),
            "disclosure": {"ai_mark": True, "ad_label": ad_label},
        }
        await self._repository.update(dub_id, status="ready", message="", package=package)
        if record["own_seconds"]:
            await self.mark(dub_id, "running", "Putting your part first")
            await self._join(dub_id, store, ad_label=ad_label)
            await self.mark(dub_id, "ready")
        return await self._record(dub_id)

    async def add_own_part(
        self, dub_id: str, media_root: Path, content: bytes
    ) -> dict[str, Any] | None:
        """Keep the person's own part (their face, voice or the real product), which opens the
        dubbed video; a dub cannot be downloaded without it."""
        record = await self._repository.get(dub_id)
        if record is None:
            return None
        store = self.media(media_root)
        relative = f"{_folder(dub_id)}/own.mp4"
        own = store.path(relative)
        upload = own.with_name("own_upload")
        upload.parent.mkdir(parents=True, exist_ok=True)
        upload.write_bytes(content)
        try:
            seconds = await video_seconds(upload)
            low, high = OWN_SECONDS
            if not low <= seconds <= high:
                raise ValueError(f"Your part must be between {low} and {high} seconds long")
            if not await has_audio(upload):
                raise ValueError("Your part needs sound: say something of your own in it")
            upload.replace(own)
        finally:
            upload.unlink(missing_ok=True)
        await store.push(relative)
        await self._repository.update(dub_id, own_seconds=round(seconds))
        package = record["package"] or {}
        if record["status"] == "ready" and package:
            ad_label = package.get("disclosure", {}).get("ad_label", False)
            await self._join(dub_id, store, ad_label=ad_label)
        return await self._record(dub_id)

    async def _join(self, dub_id: str, store: MediaStore, *, ad_label: bool) -> None:
        """Make final.mp4: the person's own part, then the dubbed video, with the AI mark."""
        own = await store.fetch(f"{_folder(dub_id)}/own.mp4")
        dubbed = await store.fetch(f"{_folder(dub_id)}/dub.mp4")
        if own is None or dubbed is None:
            raise DubUnavailable("The video files are missing; make the dubbed video again")
        final = dubbed.with_name("final.mp4")
        await join_videos([own, dubbed], final, label_first=ad_label)
        await disclose(final, dubbed=True, ad_label=False)
        await store.push(f"{_folder(dub_id)}/final.mp4")

    async def final_video(self, dub_id: str, media_root: Path) -> Path:
        """The video to post: the own part, then the dub. Raises when the own part is missing."""
        record = await self._repository.get(dub_id)
        if record is None or not record["package"]:
            raise DubUnavailable("The video is not made yet")
        if not record["own_seconds"]:
            raise DubUnavailable(OWN_PART_MISSING)
        final = await self.media(media_root).fetch(f"{_folder(dub_id)}/final.mp4")
        if final is None:
            raise DubUnavailable("The video is not made yet")
        return final

    async def usage(self, dub_id: str) -> dict[str, Any] | None:
        """The paid calls made for this video, by kind, and their price when the ledger has it."""
        record = await self._repository.get(dub_id)
        if record is None:
            return None
        if self._ledger is None:
            return {"calls": {}, "costs": []}
        started = datetime.fromisoformat(record["created_at"])
        summary = await self._ledger.summary(
            AIUsageFilters(
                from_time=started - timedelta(minutes=1),
                to_time=datetime.now(UTC) + timedelta(minutes=1),
                workstream="video_dub",
                correlation_id=dub_id,
            )
        )
        return {
            "calls": {item.key: item.request_count for item in summary.by_operation},
            "costs": [{"currency": c.currency, "amount": str(c.amount)} for c in summary.costs],
        }

    async def _record(self, dub_id: str) -> dict[str, Any]:
        record = await self._repository.get(dub_id)
        assert record is not None
        return record

    async def preflight(
        self, dub_id: str, media_root: Path, originality: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """The "Ready to post?" checks of a dubbed video, or None before it is dubbed.
        `originality` is its stored verdict, None when not compared yet."""
        record = await self._repository.get(dub_id)
        if record is None or not record["package"]:
            return None
        texts = [
            (f"line {i + 1}", str(p.get("vi") or ""))
            for i, p in enumerate(record["segments"] or [])
        ]
        texts += [(f"caption {i + 1}", c) for i, c in enumerate(record["package"]["captions"])]
        found = [
            {"where": where, "words": words}
            for where, text in texts
            if (words := flagged(text, self._flagged_words))
        ]
        has_cover = await self.media(media_root).exists(f"{_folder(dub_id)}/cover.jpg")
        return summarize(dub_checks(record, found, originality, has_cover))

    async def originality_draft(self, dub_id: str, media_root: Path) -> OutputDraft | None:
        """The video to post as the originality guard compares it, or None before it is made.
        Its sources are the uploaded video and the person's own part, by content, so the same
        video uploaded twice is known."""
        record = await self._repository.get(dub_id)
        if record is None or not record["package"] or not record["own_seconds"]:
            return None
        store = self.media(media_root)
        final = await store.fetch(f"{_folder(dub_id)}/final.mp4")
        sources = [await store.fetch(f"{_folder(dub_id)}/{name}.mp4") for name in ("source", "own")]
        if final is None or None in sources:
            return None
        clips = [
            f"{name}:{await asyncio.to_thread(stamp_of, (path,))}"
            for name, path in zip(("source", "own"), sources, strict=True)
            if path is not None
        ]
        lines = [str(piece.get("vi") or "") for piece in record["segments"] or []]
        return OutputDraft(
            output_id=f"dub:{dub_id}",
            kind="dub",
            group_id=dub_id,
            title=record["title"] or record["creator"],
            files=(final,),
            clips=tuple(clips),
            voiceover=" ".join(lines),
            hook=lines[0] if lines else "",
        )

    async def package_zip(
        self, dub_id: str, media_root: Path, notes: tuple[str, ...] = ()
    ) -> bytes:
        """The video to post, its cover and the text to post with it, in one zip; `notes` are
        added to the checklist."""
        video = await self.final_video(dub_id, media_root)
        record = await self._record(dub_id)
        package = record["package"]
        store = self.media(media_root)
        cover = await store.fetch(f"{_folder(dub_id)}/cover.jpg")
        text = "\n\n---\n\n".join(package["captions"]) + "\n\n" + " ".join(package["hashtags"])
        source = f"{package['credit']}\n{record['source_url']}\n{record['title']}\n"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(video, "video.mp4")
            if cover is not None:
                archive.write(cover, "cover.jpg")
            archive.writestr("caption.txt", text + "\n")
            archive.writestr("subtitles.srt", self.subtitles(record))
            archive.writestr("transcript.txt", self.transcript(record))
            archive.writestr("source.txt", source)
            steps = [*(package.get("checklist") or posting_checklist(dubbed=True)), *notes]
            archive.writestr("checklist.txt", "".join(f"[ ] {step}\n" for step in steps))
        return buffer.getvalue()

    @staticmethod
    def subtitles(record: dict[str, Any]) -> str:
        """The Vietnamese lines as an SRT file, timed for the video to post (after your own part)."""
        return dub_srt(record["segments"] or [], float(record["own_seconds"] or 0))

    @staticmethod
    def transcript(record: dict[str, Any]) -> str:
        """The source and Vietnamese lines with their times and flagged words, for reading."""
        return dub_transcript(record["segments"] or [], float(record["own_seconds"] or 0))

    async def remove(self, dub_id: str, media_root: Path) -> bool:
        if not await self._repository.delete(dub_id):
            return False
        await self.media(media_root).remove_tree(_folder(dub_id))
        return True
