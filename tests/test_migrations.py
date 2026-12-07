"""The other tests build the tables from `schema.py` and never run Alembic, so these check that the
migrations themselves are sound: one head, and a chain that ends in the same tables as `schema.py`.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from ai_content.platform.database.schema import metadata

ROOT = Path(__file__).resolve().parents[1]


def _config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return config


def test_the_migrations_have_exactly_one_head() -> None:
    heads = ScriptDirectory.from_config(_config()).get_heads()
    assert len(heads) == 1, f"Two branches of migrations, merge them: {heads}"


def _scratch_url() -> tuple[URL, URL]:
    """The test database and a throwaway sibling of it."""
    base = make_url(os.environ["AIC_AI_DATABASE_URL"])
    return base, base.set(database=f"{base.database}_migration_check")


@pytest.fixture
def scratch_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[URL]:
    """An empty database next to the test one, removed afterwards; skips when it cannot be made."""
    base, scratch = _scratch_url()
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    name = f'"{scratch.database}"'
    try:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            connection.execute(text(f"CREATE DATABASE {name}"))
    except SQLAlchemyError as error:
        admin.dispose()
        pytest.skip(f"No PostgreSQL where a scratch database can be created: {error}")
    monkeypatch.setenv("AIC_AI_DATABASE_URL", scratch.render_as_string(hide_password=False))
    try:
        yield scratch
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def test_the_migrations_run_up_down_and_up_and_end_where_schema_py_says(
    scratch_database: URL,
) -> None:
    config = _config()
    command.upgrade(config, "head")
    command.downgrade(config, "-1")
    command.upgrade(config, "head")

    engine = create_engine(scratch_database)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection,
                opts={
                    "include_schemas": True,
                    "compare_type": True,
                    # the legacy DBOS schema is not ours, as in migrations/env.py
                    "include_name": lambda name, kind, _parent: (
                        not (kind == "schema" and name == "dbos")
                    ),
                },
            )
            differences = compare_metadata(context, metadata)
    finally:
        engine.dispose()
    assert differences == [], f"schema.py and the migrations disagree: {differences}"
