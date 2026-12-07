"""Dub projects: keep a source video, translate what it says, voice it in Vietnamese, post text."""

from __future__ import annotations

import asyncio
import io
import shutil
import uuid
import zipfile
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from loguru import logger

from ai_content.platform.ai_usage import (
    AIUsageCompletion,
    AIUsageStart,
    AIUsageTracker,
)

from .clips import cover_frame, video_seconds
from .dub_repository import PostgresDubRepository
from .dubbing import (
    MAX_SECONDS,
    DubModel,
    DubUnavailable,
    Segment,
    caption_cues,
    clean_creator,
    credit_text,
    listen,
    make_voice_track,
    mix_video,
    slot_seconds,
    word_budget,
)
from .media_store import MediaStore, RemoteMedia
from .shortening import VoiceShortener
from .speech import DEFAULT_VOICE, SpeechClient
from .word_timing import word_starts

AI_LABEL_REMINDER = "Video này được lồng tiếng bằng AI. Hãy bật nhãn nội dung do AI tạo khi đăng."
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
    ) -> None:
        self._repository = repository
        self._model = model
        self._speaker = speaker
        self._shortener = shortener
        self._remote_media = remote_media
        self._usage = usage
        self._transcriber = transcriber

    def media(self, media_root: Path) -> MediaStore:
        return MediaStore(Path(media_root), self._remote_media)

    async def get(self, dub_id: str) -> dict[str, Any] | None:
        return await self._repository.get(dub_id)

    async def list(self) -> list[dict[str, Any]]:
        return await self._repository.list()

    async def create(
        self, media_root: Path, content: bytes, source_url: str, creator: str, title: str
    ) -> dict[str, Any]:
        """Keep an uploaded video with the source it came from; the source is required."""
        parsed = urlsplit(source_url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("The source must be the web address of the original video")
        if shutil.which("ffprobe") is None:
            raise DubUnavailable("ffmpeg is not installed on this machine")
        dub_id = uuid.uuid4().hex[:12]
        store = self.media(media_root)
        relative = f"{_folder(dub_id)}/source.mp4"
        path = await store.write(relative, content)
        seconds = await video_seconds(path)
        if not 1 <= seconds <= MAX_SECONDS:
            await store.remove_tree(_folder(dub_id))
            raise DubUnavailable(f"Use a video between 1 and {MAX_SECONDS} seconds long")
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

    async def mark(self, dub_id: str, status: str, message: str = "") -> None:
        await self._repository.update(dub_id, status=status, message=message)

    async def _count(self, dub_id: str, operation: str, backend: str, client: Any, count: int) -> None:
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
        lines = await self._fit(lines, slots)
        pieces = [
            {
                "start": round(s.start, 2),
                "end": round(s.end, 2),
                "slot": round(slot, 2),
                "text": s.text,
                "vi": line,
            }
            for s, slot, line in zip(segments, slots, lines, strict=True)
        ]
        await self._repository.update(
            dub_id, status="translated", message="", source_language=language, segments=pieces
        )
        return await self._record(dub_id)

    async def _fit(self, lines: list[str], slots: list[float]) -> list[str]:
        """Shorten a line with more words than its piece of the video can say."""
        if self._shortener is None:
            return lines
        fitted = []
        for line, slot in zip(lines, slots, strict=True):
            limit = word_budget(slot)
            if len(line.split()) > limit:
                line = await self._shortener.shorten(line, limit) or line
            fitted.append(line)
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
            pieces[index] = {**pieces[index], "vi": " ".join(text.split())}
        await self._repository.update(dub_id, segments=pieces)
        return await self._record(dub_id)

    async def dub(
        self, dub_id: str, media_root: Path, *, captions: bool = True, music: bool = True
    ) -> dict[str, Any]:
        """Read the lines aloud, mix them over the picture and write the post text."""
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
            cues=caption_cues(spoken, total, credit) if captions else None,
            music=music,
        )
        await cover_frame(output, folder / "cover.jpg")
        for name in ("dub.mp4", "cover.jpg"):
            await store.push(f"{_folder(dub_id)}/{name}")
        voice.unlink(missing_ok=True)
        await self.mark(dub_id, "running", "Writing the caption")
        post = await self._model.write_post(" ".join(texts), credit)
        link = f"{credit}\n{record['source_url']}"
        package = {
            "captions": [f"{caption}\n\n{link}" for caption in post["captions"]],
            "hashtags": post["hashtags"],
            "credit": credit,
            "ai_label_reminder": AI_LABEL_REMINDER,
            "too_fast_pieces": [i + 1 for i, item in enumerate(spoken) if item.overflow],
        }
        await self._repository.update(dub_id, status="ready", message="", package=package)
        return await self._record(dub_id)

    async def _record(self, dub_id: str) -> dict[str, Any]:
        record = await self._repository.get(dub_id)
        assert record is not None
        return record

    async def package_zip(self, dub_id: str, media_root: Path) -> bytes | None:
        """The finished video, its cover and the text to post with it, in one zip."""
        record = await self._repository.get(dub_id)
        package = (record or {}).get("package")
        if record is None or not package:
            return None
        store = self.media(media_root)
        video = await store.fetch(f"{_folder(dub_id)}/dub.mp4")
        if video is None:
            return None
        cover = await store.fetch(f"{_folder(dub_id)}/cover.jpg")
        text = "\n\n---\n\n".join(package["captions"]) + "\n\n" + " ".join(package["hashtags"])
        source = f"{package['credit']}\n{record['source_url']}\n{record['title']}\n"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(video, "video.mp4")
            if cover is not None:
                archive.write(cover, "cover.jpg")
            archive.writestr("caption.txt", text + "\n")
            archive.writestr("source.txt", source)
        return buffer.getvalue()

    async def remove(self, dub_id: str, media_root: Path) -> bool:
        if not await self._repository.delete(dub_id):
            return False
        await self.media(media_root).remove_tree(_folder(dub_id))
        return True
