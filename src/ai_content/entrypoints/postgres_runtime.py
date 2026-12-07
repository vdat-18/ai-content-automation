"""PostgreSQL-backed repositories shared by API request handlers."""

from __future__ import annotations

from ai_content.domains.marketing.creative_knowledge.repositories import (
    PostgresCreativeKnowledgeRepository,
)
from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService
from ai_content.domains.marketing.products.capture_repository import PostgresCaptureRepository
from ai_content.domains.marketing.products.dub_repository import PostgresDubRepository
from ai_content.domains.marketing.products.experiment_repository import (
    PostgresExperimentRepository,
)
from ai_content.domains.marketing.products.live_repository import PostgresLiveRepository
from ai_content.domains.marketing.products.originality_repository import (
    PostgresOriginalityRepository,
)
from ai_content.domains.marketing.products.repositories import PostgresProductRepository
from ai_content.domains.marketing.products.result_repository import PostgresResultRepository
from ai_content.domains.marketing.products.sample_repository import PostgresSampleRepository
from ai_content.domains.marketing.products.today_repository import PostgresTodayRepository
from ai_content.domains.marketing.products.trend_repository import PostgresTrendRepository
from ai_content.platform.ai_usage import PostgresAIUsageRepository
from ai_content.platform.database import Database
from ai_content.platform.notifications import PostgresNotificationRepository


class PostgresRuntimeContainer:
    """Own the repositories created from one PostgreSQL engine."""

    def __init__(self, database: Database) -> None:
        self.database = database
        engine = database.engine
        self.ai_usage_repository = PostgresAIUsageRepository(engine)
        self.notification_repository = PostgresNotificationRepository(engine)
        self.creative_knowledge_service = CreativeKnowledgeService(
            PostgresCreativeKnowledgeRepository(engine)
        )
        self.product_repository = PostgresProductRepository(engine)
        self.dub_repository = PostgresDubRepository(engine)
        self.live_repository = PostgresLiveRepository(engine)
        self.sample_repository = PostgresSampleRepository(engine)
        self.originality_repository = PostgresOriginalityRepository(engine)
        self.result_repository = PostgresResultRepository(engine)
        self.experiment_repository = PostgresExperimentRepository(engine)
        self.trend_repository = PostgresTrendRepository(engine)
        self.capture_repository = PostgresCaptureRepository(engine)
        self.today_repository = PostgresTodayRepository(engine)
