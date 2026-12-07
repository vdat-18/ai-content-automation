"""Dependency helpers for API request handlers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from loguru import logger

from ai_content.domains.marketing.creative_knowledge.bootstrap import (
    import_knowledge_proposals,
    load_knowledge_bootstrap,
)
from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService
from ai_content.domains.marketing.products.briefing import ContentBriefWriter
from ai_content.domains.marketing.products.clip_check import ClipChecker
from ai_content.domains.marketing.products.clips import VideoClient
from ai_content.domains.marketing.products.comments import CommentService
from ai_content.domains.marketing.products.cost_return_service import CostReturnService
from ai_content.domains.marketing.products.costs import load_prices
from ai_content.domains.marketing.products.disclosure import load_flagged_words
from ai_content.domains.marketing.products.dubbing import DubModel
from ai_content.domains.marketing.products.dubs import DubService
from ai_content.domains.marketing.products.embedding import ImageEmbedder
from ai_content.domains.marketing.products.experiments import ExperimentService
from ai_content.domains.marketing.products.hooks import HookWriter
from ai_content.domains.marketing.products.image_review import ReferenceImageReviewer
from ai_content.domains.marketing.products.keyframe_check import KeyframeChecker
from ai_content.domains.marketing.products.keyframes import (
    KeyframeGenerator,
    KeyframeImageClient,
)
from ai_content.domains.marketing.products.keywords import KeywordService
from ai_content.domains.marketing.products.knowledge import BamlKnowledgeCurator
from ai_content.domains.marketing.products.lives import LiveService, remove_stale_uploads
from ai_content.domains.marketing.products.media_store import MediaStore, S3RemoteMedia
from ai_content.domains.marketing.products.originality import OriginalityGuard
from ai_content.domains.marketing.products.posting import PostingPackageWriter
from ai_content.domains.marketing.products.reference_ad import AdAnalyzer
from ai_content.domains.marketing.products.reference_picker import ShotReferencePicker
from ai_content.domains.marketing.products.replies import ReplyWriter
from ai_content.domains.marketing.products.results import ResultService
from ai_content.domains.marketing.products.reviews import ReviewMiner
from ai_content.domains.marketing.products.samples import SampleService
from ai_content.domains.marketing.products.service import ProductCatalogService
from ai_content.domains.marketing.products.shortening import VoiceShortener
from ai_content.domains.marketing.products.shot_alignment import ShotAligner
from ai_content.domains.marketing.products.speech import SpeechClient
from ai_content.domains.marketing.products.text_embedding import TextEmbedder
from ai_content.domains.marketing.products.today_service import TodayService
from ai_content.domains.marketing.products.trends import TrendService
from ai_content.domains.marketing.products.winning_hooks import hook_hint
from ai_content.entrypoints.postgres_runtime import PostgresRuntimeContainer
from ai_content.platform.ai_usage import (
    AIUsageRepository,
    AIUsageTracker,
)
from ai_content.platform.database import Database
from ai_content.platform.notifications import (
    NotificationRepository,
)
from ai_content.platform.observability import ObservabilitySettings, instrument_sqlalchemy
from ai_content.settings import ApplicationSettings


@dataclass(frozen=True)
class ApiRuntimeSettings:
    """Runtime settings used by the dashboard API."""

    data_root: Path
    database_url: str
    config_dir: Path
    screening_base_url: str = "http://127.0.0.1:1234/v1"
    screening_api_key: str | None = None
    writer_model: str = ""
    review_model: str = ""
    embedding_model: str = ""
    text_embedding_base_url: str = ""
    text_embedding_api_key: str | None = None
    text_embedding_model: str = ""
    image_base_url: str = ""
    image_api_key: str | None = None
    image_model: str = ""
    image_api: str = "chat"
    video_base_url: str = ""
    video_api_key: str | None = None
    video_model: str = ""
    video_frame_fields: str = "image"
    tts_base_url: str = ""
    tts_api_key: str | None = None
    tts_model: str = ""
    tts_voice: str = ""
    media_s3_endpoint_url: str | None = None
    media_s3_bucket: str = ""
    media_s3_access_key: str | None = None
    media_s3_secret_key: str | None = None
    media_s3_region: str = "us-east-1"


@dataclass(frozen=True)
class RuntimeReadiness:
    """Dependency status exposed by the lightweight readiness endpoint."""

    ready: bool
    checks: dict[str, str]


def _media_s3_settings(application: ApplicationSettings) -> dict[str, Any]:
    """Generated images and videos go to object storage when it is the configured backend."""
    if application.object_storage_backend != "s3":
        return {}
    return {
        "media_s3_endpoint_url": application.s3_endpoint_url,
        "media_s3_bucket": application.s3_bucket,
        "media_s3_access_key": application.s3_access_key.get_secret_value()
        if application.s3_access_key
        else None,
        "media_s3_secret_key": application.s3_secret_key.get_secret_value()
        if application.s3_secret_key
        else None,
        "media_s3_region": application.s3_region,
    }


def get_runtime_settings() -> ApiRuntimeSettings:
    """Build default runtime settings for the dashboard API."""
    application = ApplicationSettings()
    return ApiRuntimeSettings(
        data_root=application.data_root,
        database_url=application.database_url.get_secret_value(),
        config_dir=application.config_dir,
        screening_base_url=application.screening_base_url,
        screening_api_key=application.screening_api_key_value,
        writer_model=application.writer_model,
        review_model=application.review_model,
        embedding_model=application.embedding_model,
        text_embedding_base_url=application.text_embedding_base_url
        or application.image_base_url
        or application.screening_base_url,
        text_embedding_api_key=application.text_embedding_api_key_value,
        text_embedding_model=application.text_embedding_model,
        image_base_url=application.image_base_url or application.screening_base_url,
        image_api_key=application.image_api_key_value,
        image_model=application.image_model,
        image_api=application.image_api,
        video_base_url=application.video_base_url
        or application.image_base_url
        or application.screening_base_url,
        video_api_key=application.video_api_key_value,
        video_model=application.video_model,
        video_frame_fields=application.video_frame_fields,
        tts_base_url=application.tts_base_url
        or application.video_base_url
        or application.image_base_url
        or application.screening_base_url,
        tts_api_key=application.tts_api_key_value,
        tts_model=application.tts_model,
        tts_voice=application.tts_voice,
        **_media_s3_settings(application),
    )


async def _interrupt_unfinished_runs(container: PostgresRuntimeContainer) -> None:
    """A run cut off by a restart is no longer running: say so instead of showing nothing."""
    try:
        await container.product_repository.interrupt_runs()
        await container.dub_repository.interrupt_runs()
        await container.live_repository.interrupt_runs()
    except Exception as error:  # noqa: BLE001
        logger.warning("Could not mark the unfinished runs as interrupted: {}", error)


async def _load_product_ad_rules(container: PostgresRuntimeContainer) -> None:
    """Make sure the standard rules for product ads exist, so a new install does not run without."""
    settings = get_runtime_settings()
    try:
        manifest = load_knowledge_bootstrap(
            settings.config_dir / "creative_knowledge" / "product_ad.json"
        )
        await import_knowledge_proposals(
            container.creative_knowledge_service, manifest, contributor="system"
        )
    except Exception as error:  # noqa: BLE001
        logger.warning("The standard rules for product ads could not be loaded: {}", error)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Own PostgreSQL resources for the lifetime of the API process."""
    settings = get_runtime_settings()
    observability = getattr(
        application.state,
        "observability_settings",
        ObservabilitySettings(service_name="aicontent-api"),
    )
    database = Database(settings.database_url)
    container = PostgresRuntimeContainer(database)
    application.state.postgres_runtime = container
    instrument_sqlalchemy(database.engine, observability)
    await _interrupt_unfinished_runs(container)
    await asyncio.to_thread(remove_stale_uploads, settings.data_root / "media")
    await _load_product_ad_rules(container)
    try:
        yield
    finally:
        await container.database.close()
        observability_runtime = getattr(application.state, "observability_runtime", None)
        if observability_runtime is not None:
            observability_runtime.shutdown()


def _postgres_runtime(request: Request) -> PostgresRuntimeContainer:
    container = getattr(request.app.state, "postgres_runtime", None)
    if container is None:
        raise RuntimeError("PostgreSQL runtime was not initialized")
    return container


async def check_runtime_readiness(
    settings: ApiRuntimeSettings, database: Database | None
) -> RuntimeReadiness:
    """Check the data directory and the database."""
    checks: dict[str, str] = {}
    try:
        settings.data_root.mkdir(parents=True, exist_ok=True)
        checks["storage"] = "ok"
    except OSError:
        checks["storage"] = "unavailable"
    try:
        if database is None:
            raise RuntimeError("PostgreSQL runtime is unavailable")
        await database.check()
        checks["database"] = "ok"
    except (OSError, RuntimeError):
        checks["database"] = "unavailable"
    return RuntimeReadiness(
        ready=all(value == "ok" for value in checks.values()),
        checks=checks,
    )


@asynccontextmanager
async def notification_scope(postgres: Any) -> AsyncIterator[NotificationRepository]:
    """Open the notifications, in a request or in a background task."""
    yield postgres.notification_repository


def notification_scope_for(request: Request):
    """A scope that stays usable after the request that asked for it has ended."""
    postgres = _postgres_runtime(request)
    return lambda: notification_scope(postgres)


async def get_notification_repository(
    request: Request,
) -> AsyncIterator[NotificationRepository]:
    async with notification_scope(_postgres_runtime(request)) as repository:
        yield repository


async def get_ai_usage_repository(request: Request) -> AsyncIterator[AIUsageRepository]:
    """Yield the durable usage ledger."""
    yield _postgres_runtime(request).ai_usage_repository


async def get_creative_knowledge_service(
    request: Request,
) -> AsyncIterator[CreativeKnowledgeService]:
    """Yield the scoped knowledge registry."""
    yield _postgres_runtime(request).creative_knowledge_service


def _image_reviewer(settings: ApiRuntimeSettings) -> ReferenceImageReviewer | None:
    if not settings.screening_api_key:
        return None
    return ReferenceImageReviewer.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.review_model,
    )


@cache
def _embedder_for(model: str, models_dir: Path) -> ImageEmbedder:
    return ImageEmbedder(model, models_dir)


def _image_embedder(settings: ApiRuntimeSettings) -> ImageEmbedder | None:
    if not settings.embedding_model:
        return None
    return _embedder_for(settings.embedding_model, settings.data_root / "models")


def _keyframer(settings: ApiRuntimeSettings) -> KeyframeGenerator | None:
    if not (settings.image_api_key and settings.image_model):
        return None
    return KeyframeGenerator(
        KeyframeImageClient(
            base_url=settings.image_base_url,
            api_key=settings.image_api_key,
            model=settings.image_model,
            api=settings.image_api,
        )
    )


def _video_client(settings: ApiRuntimeSettings) -> VideoClient | None:
    if not (settings.video_api_key and settings.video_model):
        return None
    return VideoClient(
        base_url=settings.video_base_url,
        api_key=settings.video_api_key,
        model=settings.video_model,
        frame_fields=tuple(f.strip() for f in settings.video_frame_fields.split(",") if f.strip()),
    )


def _speech_client(settings: ApiRuntimeSettings) -> SpeechClient | None:
    if not (settings.tts_api_key and settings.tts_model):
        return None
    return SpeechClient(
        base_url=settings.tts_base_url,
        api_key=settings.tts_api_key,
        model=settings.tts_model,
        voice=settings.tts_voice,
    )


def _remote_media(settings: ApiRuntimeSettings) -> S3RemoteMedia | None:
    if not (
        settings.media_s3_endpoint_url
        and settings.media_s3_bucket
        and settings.media_s3_access_key
        and settings.media_s3_secret_key
    ):
        return None
    return S3RemoteMedia(
        endpoint_url=settings.media_s3_endpoint_url,
        bucket=settings.media_s3_bucket,
        access_key=settings.media_s3_access_key,
        secret_key=settings.media_s3_secret_key,
        region=settings.media_s3_region,
    )


def _hook_writer(settings: ApiRuntimeSettings) -> HookWriter | None:
    if not settings.screening_api_key:
        return None
    return HookWriter.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _reply_writer(settings: ApiRuntimeSettings) -> ReplyWriter | None:
    if not settings.screening_api_key:
        return None
    return ReplyWriter.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _review_miner(settings: ApiRuntimeSettings) -> ReviewMiner | None:
    if not settings.screening_api_key:
        return None
    return ReviewMiner.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _posting_writer(settings: ApiRuntimeSettings) -> PostingPackageWriter | None:
    if not settings.screening_api_key:
        return None
    return PostingPackageWriter.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def knowledge_curator(settings: ApiRuntimeSettings) -> BamlKnowledgeCurator | None:
    if not settings.screening_api_key:
        return None
    return BamlKnowledgeCurator.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _clip_checker(settings: ApiRuntimeSettings) -> ClipChecker | None:
    if not settings.screening_api_key:
        return None
    return ClipChecker.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.review_model,
    )


def _keyframe_checker(settings: ApiRuntimeSettings) -> KeyframeChecker | None:
    if not settings.screening_api_key:
        return None
    return KeyframeChecker.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.review_model,
    )


def _brief_writer(settings: ApiRuntimeSettings) -> ContentBriefWriter | None:
    if not settings.screening_api_key:
        return None
    return ContentBriefWriter.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _text_embedder(settings: ApiRuntimeSettings) -> TextEmbedder | None:
    if not (settings.text_embedding_model and settings.text_embedding_api_key):
        return None
    return TextEmbedder(
        settings.text_embedding_base_url,
        settings.text_embedding_api_key,
        settings.text_embedding_model,
    )


def _reference_picker(settings: ApiRuntimeSettings) -> ShotReferencePicker | None:
    if not settings.screening_api_key:
        return None
    return ShotReferencePicker.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.review_model,
    )


def _shot_aligner(settings: ApiRuntimeSettings) -> ShotAligner | None:
    if not settings.screening_api_key:
        return None
    return ShotAligner.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _voice_shortener(settings: ApiRuntimeSettings) -> VoiceShortener | None:
    if not settings.screening_api_key:
        return None
    return VoiceShortener.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


def _ad_analyzer(settings: ApiRuntimeSettings) -> AdAnalyzer | None:
    if not settings.screening_api_key:
        return None
    return AdAnalyzer.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.review_model,
        model_dir=settings.data_root / "whisper",
    )


def _dub_model(settings: ApiRuntimeSettings) -> DubModel | None:
    if not settings.screening_api_key:
        return None
    return DubModel.from_settings(
        base_url=settings.screening_base_url,
        api_key=settings.screening_api_key,
        model=settings.writer_model,
    )


@asynccontextmanager
async def dub_scope(postgres: Any) -> AsyncIterator[DubService]:
    """Open the dub service, in a request or in a background task."""
    settings = get_runtime_settings()
    yield DubService(
        postgres.dub_repository,
        _dub_model(settings),
        _speech_client(settings),
        _voice_shortener(settings),
        _remote_media(settings),
        AIUsageTracker(postgres.ai_usage_repository),
        ledger=postgres.ai_usage_repository,
        flagged_words=load_flagged_words(settings.config_dir / "flagged_words.json"),
    )


def dub_scope_for(request: Request):
    """A scope that stays usable after the request that asked for it has ended."""
    postgres = _postgres_runtime(request)
    return lambda: dub_scope(postgres)


async def get_dub_service(request: Request) -> AsyncIterator[DubService]:
    async with dub_scope(_postgres_runtime(request)) as service:
        yield service


@asynccontextmanager
async def live_scope(postgres: Any) -> AsyncIterator[LiveService]:
    """Open the LIVE clips service, in a request or in a background task."""
    settings = get_runtime_settings()
    yield LiveService(
        postgres.live_repository,
        postgres.product_repository,
        _remote_media(settings),
        flagged_words=load_flagged_words(settings.config_dir / "flagged_words.json"),
    )


def live_scope_for(request: Request):
    """A scope that stays usable after the request that asked for it has ended."""
    postgres = _postgres_runtime(request)
    return lambda: live_scope(postgres)


async def get_live_service(request: Request) -> AsyncIterator[LiveService]:
    async with live_scope(_postgres_runtime(request)) as service:
        yield service


@asynccontextmanager
async def product_catalog_scope(postgres: Any) -> AsyncIterator[ProductCatalogService]:
    """Open the product catalog service, in a request or in a background task."""
    settings = get_runtime_settings()
    results = ResultService(
        postgres.result_repository,
        MediaStore(settings.data_root / "media", _remote_media(settings)),
    )

    async def winning_hint() -> str:
        return hook_hint((await results.ledger())["posts"])

    yield ProductCatalogService(
        postgres.product_repository,
        _image_reviewer(settings),
        _brief_writer(settings),
        _image_embedder(settings),
        _keyframer(settings),
        _keyframe_checker(settings),
        _video_client(settings),
        _posting_writer(settings),
        _speech_client(settings),
        _remote_media(settings),
        _text_embedder(settings),
        _reference_picker(settings),
        clip_checker=_clip_checker(settings),
        knowledge=postgres.creative_knowledge_service,
        ad_analyzer=_ad_analyzer(settings),
        voice_shortener=_voice_shortener(settings),
        shot_aligner=_shot_aligner(settings),
        usage=AIUsageTracker(postgres.ai_usage_repository),
        flagged_words=load_flagged_words(settings.config_dir / "flagged_words.json"),
        hook_writer=_hook_writer(settings),
        review_miner=_review_miner(settings),
        prices=load_prices(settings.config_dir / "model_prices.json"),
        reply_writer=_reply_writer(settings),
        winning_hint=winning_hint,
    )


def product_catalog_scope_for(request: Request):
    """A scope that stays usable after the request that asked for it has ended."""
    postgres = _postgres_runtime(request)
    return lambda: product_catalog_scope(postgres)


async def get_product_catalog_service(request: Request) -> AsyncIterator[ProductCatalogService]:
    """Yield the collected marketplace product catalog."""
    async with product_catalog_scope(_postgres_runtime(request)) as service:
        yield service


async def get_originality_guard(request: Request) -> OriginalityGuard:
    """Yield the guard that compares a finished output with the user's other outputs."""
    return OriginalityGuard(_postgres_runtime(request).originality_repository)


async def get_sample_service(request: Request) -> AsyncIterator[SampleService]:
    """Yield the sample ledger, which looks up finished videos in the media store."""
    postgres = _postgres_runtime(request)
    settings = get_runtime_settings()
    yield SampleService(
        postgres.sample_repository,
        postgres.notification_repository,
        MediaStore(settings.data_root / "media", _remote_media(settings)),
    )


async def get_result_service(request: Request) -> AsyncIterator[ResultService]:
    """Yield the results ledger, which reads the saved hooks of a project from the media store."""
    settings = get_runtime_settings()
    yield ResultService(
        _postgres_runtime(request).result_repository,
        MediaStore(settings.data_root / "media", _remote_media(settings)),
        prices=load_prices(settings.config_dir / "model_prices.json"),
    )


async def get_cost_return_service(request: Request) -> AsyncIterator[CostReturnService]:
    """Yield the "Cost and return" card: the results ledger priced, and the finished outputs."""
    postgres = _postgres_runtime(request)
    settings = get_runtime_settings()
    media = MediaStore(settings.data_root / "media", _remote_media(settings))
    prices = load_prices(settings.config_dir / "model_prices.json")
    results = ResultService(postgres.result_repository, media, prices=prices)
    today = TodayService(
        postgres.today_repository,
        results,
        postgres.result_repository,
        postgres.sample_repository,
        TrendService(postgres.trend_repository),
        postgres.originality_repository,
        media,
    )
    yield CostReturnService(results, today)


async def get_experiment_service(request: Request) -> AsyncIterator[ExperimentService]:
    postgres = _postgres_runtime(request)
    yield ExperimentService(postgres.experiment_repository, postgres.result_repository)


async def get_trend_service(request: Request) -> AsyncIterator[TrendService]:
    yield TrendService(_postgres_runtime(request).trend_repository)


async def get_keyword_service(request: Request) -> AsyncIterator[KeywordService]:
    yield KeywordService(_postgres_runtime(request).capture_repository)


async def get_comment_service(request: Request) -> AsyncIterator[CommentService]:
    yield CommentService(_postgres_runtime(request).capture_repository)


async def get_today_service(request: Request) -> AsyncIterator[TodayService]:
    """Yield the Today board, which reads the other ledgers and the media store."""
    postgres = _postgres_runtime(request)
    settings = get_runtime_settings()
    media = MediaStore(settings.data_root / "media", _remote_media(settings))
    async with product_catalog_scope(postgres) as catalog:

        async def preflight(
            project_id: str, output: str, originality: dict[str, Any] | None
        ) -> dict[str, Any] | None:
            return await catalog.preflight(
                project_id, settings.data_root / "media", output, originality
            )

        yield TodayService(
            postgres.today_repository,
            ResultService(postgres.result_repository, media),
            postgres.result_repository,
            postgres.sample_repository,
            TrendService(postgres.trend_repository),
            postgres.originality_repository,
            media,
            captures=postgres.capture_repository,
            notifications=postgres.notification_repository,
            preflight=preflight,
        )
