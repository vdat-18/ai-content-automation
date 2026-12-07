"""SQLAlchemy Core metadata for current persisted application state."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import JSONB

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamps() -> tuple[Column[DateTime], Column[DateTime]]:
    return (
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )


marketplace_products = Table(
    "marketplace_products",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("source", Text, nullable=False),
    Column("title", Text),
    Column("sold_count", BigInteger),
    Column("has_video", Boolean, nullable=False, server_default=sql_text("false")),
    Column("listing", JSONB),
    Column("detail", JSONB),
    Column("detail_captured_at", DateTime(timezone=True)),
    Column("deleted", Boolean, nullable=False, server_default=sql_text("false")),
    *_timestamps(),
    schema="marketing",
)

product_selections = Table(
    "product_selections",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("product_type", Text),
    *_timestamps(),
    schema="marketing",
)

reference_profiles = Table(
    "reference_profiles",
    metadata,
    Column("product_type", Text, primary_key=True),
    Column("keywords", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default=sql_text("'draft'")),
    *_timestamps(),
    schema="marketing",
)

product_briefs = Table(
    "product_briefs",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("user_idea", Text, nullable=False, server_default=sql_text("''")),
    Column("brief", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default=sql_text("'draft'")),
    *_timestamps(),
    schema="marketing",
)

# A product whose videos (projects) are numbered parts of one series: Phần 1, 2, 3...
product_series = Table(
    "product_series",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("playlist_name", Text, nullable=False),
    # Project ids in the order the user chose; projects not listed follow in creation order
    Column("project_order", JSONB, nullable=False, server_default=sql_text("'[]'::jsonb")),
    *_timestamps(),
    schema="marketing",
)

product_keyframes = Table(
    "product_keyframes",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("shot_index", Integer, primary_key=True),
    Column("status", Text, nullable=False),
    Column("prompt", Text, nullable=False, server_default=sql_text("''")),
    Column("image_path", Text),
    Column("attempts", Integer, nullable=False, server_default=sql_text("0")),
    Column("error", Text),
    Column("qa_problem", Text, nullable=False, server_default=sql_text("''")),
    *_timestamps(),
    schema="marketing",
)

product_clips = Table(
    "product_clips",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("shot_index", Integer, primary_key=True),
    Column("status", Text, nullable=False),
    Column("job_id", Text),
    Column("job_model", Text),
    Column("video_path", Text),
    Column("seconds", Integer, nullable=False, server_default=sql_text("0")),
    Column("attempts", Integer, nullable=False, server_default=sql_text("0")),
    Column("error", Text),
    Column("qa_problem", Text, nullable=False, server_default=sql_text("''")),
    *_timestamps(),
    schema="marketing",
)

product_pipeline_runs = Table(
    "product_pipeline_runs",
    metadata,
    Column("product_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("message", Text, nullable=False, server_default=sql_text("''")),
    *_timestamps(),
    schema="marketing",
)

product_events = Table(
    "product_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("product_id", Text, nullable=False),
    Column("step", Text, nullable=False),
    Column("shot_index", Integer),
    Column("status", Text, nullable=False),
    Column("message", Text, nullable=False, server_default=sql_text("''")),
    Column("at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    schema="marketing",
)
Index("ix_product_events_product", product_events.c.product_id, product_events.c.id)

dub_projects = Table(
    "dub_projects",
    metadata,
    Column("dub_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("message", Text, nullable=False, server_default=sql_text("''")),
    Column("source_url", Text, nullable=False),
    Column("creator", Text, nullable=False, server_default=sql_text("''")),
    Column("title", Text, nullable=False, server_default=sql_text("''")),
    Column("source_language", Text),
    Column("seconds", Integer),
    Column("segments", JSONB),
    Column("package", JSONB),
    Column("own_seconds", Integer),
    *_timestamps(),
    schema="marketing",
)

# A LIVE recording of the user's own, its transcript, the stretches that talk about a product and
# the clips cut from it
live_projects = Table(
    "live_projects",
    metadata,
    Column("live_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("message", Text, nullable=False, server_default=sql_text("''")),
    Column("title", Text, nullable=False, server_default=sql_text("''")),
    Column("seconds", Integer),
    Column("language", Text),
    Column("transcript", JSONB),
    Column("candidates", JSONB),
    Column("clips", JSONB),
    *_timestamps(),
    schema="marketing",
)

product_samples = Table(
    "product_samples",
    metadata,
    Column("sample_id", Text, primary_key=True),
    # A captured product, checked when a sample is added; products are hidden, never deleted
    Column("product_id", Text, nullable=False),
    Column("requested_on", Date, nullable=False),
    Column("received_on", Date),
    Column("post_by", Date),
    Column("collaboration", Text, nullable=False, server_default=sql_text("'open'")),
    Column("commission_rate", Numeric(5, 2)),
    Column("status", Text, nullable=False, server_default=sql_text("'requested'")),
    Column("posted_on", Date),
    Column("note", Text, nullable=False, server_default=sql_text("''")),
    *_timestamps(),
    CheckConstraint("collaboration IN ('open', 'target')", name="valid_collaboration"),
    CheckConstraint(
        "status IN ('requested', 'received', 'posted', 'cancelled')", name="valid_status"
    ),
    schema="marketing",
)
Index("ix_product_samples_product", product_samples.c.product_id)

# What a finished video or photo post is made of, kept to tell a new one that repeats an earlier one
output_fingerprints = Table(
    "output_fingerprints",
    metadata,
    Column("output_id", Text, primary_key=True),  # e.g. "video:<project>/hook_1", "dub:<id>"
    Column("kind", Text, nullable=False),
    Column("group_id", Text, nullable=False),  # the project or dub the output belongs to
    Column("title", Text, nullable=False, server_default=sql_text("''")),
    Column("stamp", Text, nullable=False),  # sha256 of the output file(s) it was taken from
    Column("clips", JSONB, nullable=False),  # ids of the clips, keyframes or sources it uses
    Column("voiceover", Text, nullable=False, server_default=sql_text("''")),  # normalized
    Column("hook", Text, nullable=False, server_default=sql_text("''")),  # normalized
    Column("frames", JSONB, nullable=False),  # 64-bit difference hashes, one per second, hex
    *_timestamps(),
    CheckConstraint(
        "kind IN ('video', 'hook', 'reply', 'silent', 'photos', 'dub', 'live')", name="valid_kind"
    ),
    schema="marketing",
)

# A social account the user posts from; posts and plans without one are "unassigned" and are
# grouped by platform. Removing an account unassigns its posts.
accounts = Table(
    "accounts",
    metadata,
    Column("account_id", Text, primary_key=True),
    Column("label", Text, nullable=False),
    Column("platform", Text, nullable=False),
    Column("niche", Text, nullable=False, server_default=sql_text("''")),
    *_timestamps(),
    UniqueConstraint("platform", "label"),
    CheckConstraint(
        "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')", name="valid_platform"
    ),
    schema="marketing",
)

published_posts = Table(
    "published_posts",
    metadata,
    Column("post_id", Text, primary_key=True),
    # What was posted: a studio project (its video, a hook variant, its photo post, a reply video
    # or its silent version), a dub or a clip of a LIVE; checked when the post is added
    Column("source_kind", Text, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("variant_id", Text),
    Column("platform", Text, nullable=False),
    Column("post_url", Text, nullable=False),
    # The platform's id of the post when its address gives one (TikTok video id)
    Column("platform_post_id", Text),
    Column("posted_at", DateTime(timezone=True), nullable=False),
    Column("hook_text", Text, nullable=False, server_default=sql_text("''")),
    Column("selling_angle", Text, nullable=False, server_default=sql_text("''")),
    Column("music", Boolean),
    Column("search_keyword", Text, nullable=False, server_default=sql_text("''")),
    Column("duration_seconds", Integer),
    # The brief's video format (review, hands_on...) and hook type; empty when unknown
    Column("video_format", Text, nullable=False, server_default=sql_text("''")),
    Column("hook_type", Text, nullable=False, server_default=sql_text("''")),
    Column("account_id", Text, ForeignKey("marketing.accounts.account_id", ondelete="SET NULL")),
    *_timestamps(),
    UniqueConstraint("post_url"),
    CheckConstraint(
        "source_kind IN ('video', 'hook', 'carousel', 'reply', 'silent', 'dub', 'live')",
        name="valid_source_kind",
    ),
    CheckConstraint(
        "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')", name="valid_platform"
    ),
    schema="marketing",
)
Index("ix_published_posts_platform_post_id", published_posts.c.platform_post_id)

post_metrics = Table(
    "post_metrics",
    metadata,
    Column("snapshot_id", Text, primary_key=True),
    Column(
        "post_id",
        Text,
        ForeignKey("marketing.published_posts.post_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    # form, csv or extension
    Column("source", Text, nullable=False),
    Column("views", BigInteger),
    Column("likes", BigInteger),
    Column("comments", BigInteger),
    Column("shares", BigInteger),
    Column("saves", BigInteger),
    Column("avg_watch_seconds", Numeric(8, 2)),
    # percentages 0-100
    Column("completion_rate", Numeric(5, 2)),
    Column("search_share", Numeric(5, 2)),
    Column("for_you_share", Numeric(5, 2)),
    Column("new_followers", BigInteger),
    Column("orders", BigInteger),
    Column("gmv", Numeric(16, 2)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("source IN ('form', 'csv', 'extension')", name="valid_source"),
    schema="marketing",
)
Index("ix_post_metrics_post", post_metrics.c.post_id, post_metrics.c.captured_at)

# A post the user means to make: the calendar only reminds, nothing is posted automatically.
# Marking it done records the real post in published_posts (post_id).
planned_posts = Table(
    "planned_posts",
    metadata,
    Column("plan_id", Text, primary_key=True),
    Column("source_kind", Text, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("variant_id", Text),
    Column("platform", Text, nullable=False),
    Column("planned_at", DateTime(timezone=True), nullable=False),
    Column("status", Text, nullable=False, server_default=sql_text("'planned'")),
    Column("post_id", Text),
    Column("account_id", Text, ForeignKey("marketing.accounts.account_id", ondelete="SET NULL")),
    *_timestamps(),
    CheckConstraint(
        "source_kind IN ('video', 'hook', 'carousel', 'reply', 'silent', 'dub', 'live')",
        name="valid_source_kind",
    ),
    CheckConstraint(
        "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')", name="valid_platform"
    ),
    CheckConstraint("status IN ('planned', 'done', 'skipped')", name="valid_status"),
    schema="marketing",
)
Index("ix_planned_posts_planned_at", planned_posts.c.planned_at)

# A test of one attribute of a product's videos: 2-4 variants, each judged by the posts linked to it
experiments = Table(
    "experiments",
    metadata,
    Column("experiment_id", Text, primary_key=True),
    Column("product_id", Text, nullable=False),
    # hook_type, video_format, cover, music or search_keyword
    Column("attribute", Text, nullable=False),
    Column("hypothesis", Text, nullable=False),
    Column("platform", Text, nullable=False),
    Column("starts_on", Date),
    *_timestamps(),
    CheckConstraint(
        "attribute IN ('hook_type', 'video_format', 'cover', 'music', 'search_keyword')",
        name="valid_attribute",
    ),
    CheckConstraint(
        "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')", name="valid_platform"
    ),
    schema="marketing",
)

experiment_variants = Table(
    "experiment_variants",
    metadata,
    Column("variant_id", Text, primary_key=True),
    Column(
        "experiment_id",
        Text,
        ForeignKey("marketing.experiments.experiment_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),
    # The value of the attribute this variant tests (a hook type, "music", a keyword...)
    Column("label", Text, nullable=False),
    # The planned output: hook_2, silent, a cover name... or empty while it is still to make
    Column("output", Text, nullable=False, server_default=sql_text("''")),
    UniqueConstraint("experiment_id", "label"),
    schema="marketing",
)

# A post belongs to at most one variant
experiment_posts = Table(
    "experiment_posts",
    metadata,
    Column(
        "post_id",
        Text,
        ForeignKey("marketing.published_posts.post_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "variant_id",
        Text,
        ForeignKey("marketing.experiment_variants.variant_id", ondelete="CASCADE"),
        nullable=False,
    ),
    schema="marketing",
)
Index("ix_experiment_posts_variant", experiment_posts.c.variant_id)

# Rows the extension read from a product research tool or a TikTok trend page, as the page showed
# them (raw) and as numbers; the tools' numbers are estimates
trend_signals = Table(
    "trend_signals",
    metadata,
    Column("signal_id", Text, primary_key=True),
    Column("kind", Text, nullable=False),  # product or keyword
    Column("source", Text, nullable=False),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    Column("page_url", Text, nullable=False),
    Column("name", Text, nullable=False, server_default=sql_text("''")),
    Column("url", Text),
    # The TikTok Shop product id from the row's links, matched to collected products when read
    Column("product_ref", Text),
    Column("price", Numeric(16, 2)),
    Column("commission_rate", Numeric(6, 2)),
    Column("sales_7d", BigInteger),
    Column("sales_30d", BigInteger),
    Column("growth_rate", Numeric(12, 2)),
    Column("videos", BigInteger),
    Column("creators", BigInteger),
    Column("livestreams", BigInteger),
    Column("free_sample", Boolean),
    # hashtag, keyword or topic
    Column("keyword_kind", Text),
    Column("popularity", Text),
    Column("popularity_change", Numeric(12, 2)),
    Column("posts", BigInteger),
    Column("content_gap", Boolean),
    Column("raw", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("kind IN ('product', 'keyword')", name="valid_kind"),
    CheckConstraint(
        "source IN ('fastmoss', 'kalodata', 'creative_center', 'search_insights')",
        name="valid_source",
    ),
    schema="marketing",
)
Index("ix_trend_signals_kind", trend_signals.c.kind, trend_signals.c.captured_at)
Index("ix_trend_signals_product_ref", trend_signals.c.product_ref)

# What TikTok's search box and related searches showed for a query the user typed, one row per
# capture: suggestions is a list of {term, kind} with kind suggestion, related or others_searched
keyword_suggestions = Table(
    "keyword_suggestions",
    metadata,
    Column("capture_id", Text, primary_key=True),
    Column("seed", Text, nullable=False),
    # The seed lowercased with its spaces collapsed, to group captures of the same query
    Column("seed_key", Text, nullable=False),
    Column("suggestions", JSONB, nullable=False),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    Column("page_url", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="marketing",
)
Index(
    "ix_keyword_suggestions_seed", keyword_suggestions.c.seed_key, keyword_suggestions.c.captured_at
)

# Comments the extension read under the user's own video; a comment is kept once per video and
# updated when read again. No commenter name is kept.
post_comments = Table(
    "post_comments",
    metadata,
    Column("comment_id", Text, primary_key=True),
    # The ledger post when one has this video's address or id; kept when the post is removed
    Column(
        "post_id",
        Text,
        ForeignKey("marketing.published_posts.post_id", ondelete="SET NULL"),
    ),
    Column("video_url", Text, nullable=False),
    # The TikTok video id of the address, else the address without its query
    Column("video_key", Text, nullable=False),
    # The comment's text lowercased with its spaces collapsed
    Column("comment_key", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("likes", BigInteger),
    Column("author_replied", Boolean, nullable=False, server_default=sql_text("false")),
    Column("time_text", Text),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("video_key", "comment_key"),
    schema="marketing",
)
Index("ix_post_comments_post", post_comments.c.post_id)

# The user's weights of the opportunity score: one row
trend_settings = Table(
    "trend_settings",
    metadata,
    Column("settings_id", Text, primary_key=True),
    Column("settings", JSONB, nullable=False),
    *_timestamps(),
    schema="marketing",
)

reference_images = Table(
    "reference_images",
    metadata,
    Column("image_id", Text, primary_key=True),
    Column("product_type", Text, nullable=False),
    Column("query", Text, nullable=False),
    Column("image_url", Text, nullable=False),
    Column("pin_url", Text),
    Column("title", Text),
    Column("status", Text, nullable=False, server_default=sql_text("'pending'")),
    Column("screening", JSONB),
    Column("phash", Text),
    Column("embedding", JSONB),
    Column("text_embedding", JSONB),
    Column("duplicate_of", Text),
    *_timestamps(),
    schema="marketing",
)

reference_searches = Table(
    "reference_searches",
    metadata,
    Column("product_type", Text, primary_key=True),
    Column("query", Text, primary_key=True),
    *_timestamps(),
    schema="marketing",
)

creative_knowledge = Table(
    "creative_knowledge",
    metadata,
    Column("knowledge_id", Text, primary_key=True),
    Column("knowledge_type", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("authority", Text, nullable=False),
    Column("brand_id", Text),
    Column("niche_id", Text),
    Column("product_archetype", Text),
    Column("product_family_id", Text),
    Column("variant_id", Text),
    Column("platform", Text),
    Column("market", Text),
    Column("asset_type", Text),
    Column("task_type", Text),
    Column("effective_from", DateTime(timezone=True)),
    Column("valid_until", DateTime(timezone=True)),
    Column("payload", JSONB, nullable=False),
    *_timestamps(),
    CheckConstraint(
        "status IN ('draft', 'proposed', 'approved', 'rejected', 'expired', 'conflict')",
        name="valid_creative_knowledge_status",
    ),
    schema="marketing",
)

creative_knowledge_bootstraps = Table(
    "creative_knowledge_bootstraps",
    metadata,
    Column("bootstrap_id", Text, primary_key=True),
    Column("schema_version", Text, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("item_count", Integer, nullable=False),
    Column("applied_by", Text, nullable=False),
    Column("applied_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("item_count > 0", name="positive_creative_knowledge_bootstrap_items"),
    schema="marketing",
)
Index(
    "ix_creative_knowledge_scope",
    creative_knowledge.c.brand_id,
    creative_knowledge.c.niche_id,
    creative_knowledge.c.product_archetype,
    creative_knowledge.c.product_family_id,
    creative_knowledge.c.variant_id,
)
Index(
    "ix_creative_knowledge_status_type",
    creative_knowledge.c.status,
    creative_knowledge.c.knowledge_type,
)

notifications = Table(
    "notifications",
    metadata,
    Column("notification_id", Text, primary_key=True),
    Column("scope_type", Text, nullable=False),
    Column("scope_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("detail", Text, nullable=False),
    Column("action_path", Text),
    Column("read_at", DateTime(timezone=True)),
    Column("payload", JSONB, nullable=False),
    *_timestamps(),
    schema="platform",
)
Index("ix_notifications_scope", notifications.c.scope_type, notifications.c.scope_id)
Index("ix_notifications_unread", notifications.c.read_at, notifications.c.created_at)
artifacts = Table(
    "artifacts",
    metadata,
    Column("artifact_id", Text, primary_key=True),
    Column("bucket", Text, nullable=False),
    Column("object_key", Text, nullable=False, unique=True),
    Column("source_path", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("sha256", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("retention_class", Text, nullable=False),
    Column("owner_type", Text, nullable=False),
    Column("owner_id", Text, nullable=False),
    Column("brand_scope", Text),
    *_timestamps(),
    CheckConstraint("size_bytes >= 0", name="nonnegative_size_bytes"),
    CheckConstraint(
        "kind IN ('source', 'generated', 'evaluation', 'projection', 'temporary')",
        name="valid_kind",
    ),
    CheckConstraint(
        "status IN ('pending', 'available', 'failed')",
        name="valid_status",
    ),
    CheckConstraint(
        "retention_class IN ('standard', 'temporary')",
        name="valid_retention_class",
    ),
    schema="platform",
)
Index("ix_artifacts_source_path", artifacts.c.source_path, artifacts.c.updated_at)
Index("ix_artifacts_status", artifacts.c.status)
ai_usage_events = Table(
    "ai_usage_events",
    metadata,
    Column("event_id", Text, primary_key=True),
    Column("workstream", Text, nullable=False),
    Column("operation", Text, nullable=False),
    Column("backend", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("model_revision", Text),
    Column("status", Text, nullable=False),
    Column("request_count", Integer, nullable=False, server_default="0"),
    Column("input_tokens", BigInteger),
    Column("output_tokens", BigInteger),
    Column("output_count", Integer),
    Column("output_bytes", BigInteger),
    Column("cost_amount", Numeric(20, 8)),
    Column("cost_currency", Text),
    Column("error_code", Text),
    Column("source_run_id", Text),
    Column("workflow_run_id", Text),
    Column("job_id", Text),
    Column("version_id", Text),
    Column("brand_id", Text),
    Column("batch_id", Text),
    Column("run_id", Text),
    Column("parent_event_id", Text),
    Column("attempt_number", Integer),
    Column("provider_request_id", Text),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    Column("duration_ms", BigInteger),
    CheckConstraint(
        "status IN ('started', 'succeeded', 'failed')",
        name="valid_ai_usage_status",
    ),
    CheckConstraint("request_count >= 0", name="nonnegative_ai_request_count"),
    CheckConstraint("attempt_number IS NULL OR attempt_number > 0", name="positive_attempt_number"),
    CheckConstraint(
        "input_tokens IS NULL OR input_tokens >= 0", name="nonnegative_ai_input_tokens"
    ),
    CheckConstraint(
        "output_tokens IS NULL OR output_tokens >= 0", name="nonnegative_ai_output_tokens"
    ),
    CheckConstraint(
        "output_count IS NULL OR output_count >= 0", name="nonnegative_ai_output_count"
    ),
    CheckConstraint(
        "output_bytes IS NULL OR output_bytes >= 0", name="nonnegative_ai_output_bytes"
    ),
    CheckConstraint("cost_amount IS NULL OR cost_amount >= 0", name="nonnegative_ai_cost"),
    CheckConstraint(
        "(cost_amount IS NULL) = (cost_currency IS NULL)",
        name="complete_ai_cost",
    ),
    schema="platform",
)
Index("ix_ai_usage_events_started_at", ai_usage_events.c.started_at)
Index(
    "ix_ai_usage_events_workstream_time", ai_usage_events.c.workstream, ai_usage_events.c.started_at
)
Index("ix_ai_usage_events_model_time", ai_usage_events.c.model, ai_usage_events.c.started_at)
Index("ix_ai_usage_events_workflow", ai_usage_events.c.workflow_run_id)
Index("ix_ai_usage_events_job", ai_usage_events.c.job_id)
Index("ix_ai_usage_events_batch", ai_usage_events.c.batch_id)
Index("ix_ai_usage_events_run", ai_usage_events.c.run_id, ai_usage_events.c.started_at)
Index("ix_ai_usage_events_status", ai_usage_events.c.status)

__all__ = [
    "marketplace_products",
    "product_selections",
    "product_briefs",
    "product_clips",
    "product_events",
    "product_keyframes",
    "product_pipeline_runs",
    "dub_projects",
    "live_projects",
    "product_samples",
    "accounts",
    "published_posts",
    "post_metrics",
    "planned_posts",
    "experiments",
    "experiment_variants",
    "experiment_posts",
    "trend_signals",
    "trend_settings",
    "keyword_suggestions",
    "post_comments",
    "reference_images",
    "reference_profiles",
    "reference_searches",
    "ai_usage_events",
    "artifacts",
    "metadata",
    "notifications",
]
