"""Integration tests run against the Docker Postgres (locally) or the CI service container.

They use a separate `priorauth_test` database so the demo data is never touched.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.db.migrate import upgrade_head
from tests.db_guard import assert_test_database

DEFAULT_TEST_URL = "postgresql+psycopg://priorauth:priorauth@127.0.0.1:5432/priorauth_test"


@pytest.fixture(scope="session")
def migrated_db_url() -> Iterator[str]:
    raw_url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL)
    assert_test_database(raw_url)  # never drop a database that isn't a throwaway *_test one
    url = make_url(raw_url)
    admin = create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    rendered = url.render_as_string(hide_password=False)
    upgrade_head(rendered)
    yield rendered


REGISTRY_TABLES = (
    "approvals",
    "submissions",
    "human_actions",
    "outbox",
    "agent_steps",
    "criterion_results",
    "case_drugs",
    "case_transitions",
    "jobs",
    "ehr_events",
    "cases",
    "policy_chunks",
    "pa_requirement_rules",
    "pa_requirement_sets",
    "policy_coverage",
    "criteria_sets",
    "policy_documents",
    "drug_codes",
    "drugs",
    "plans",
    "payers",
)


@pytest.fixture
def clean_engine(migrated_db_url: str) -> Iterator[Engine]:
    """An engine on the test DB with the registry and chunk tables emptied first."""
    engine = create_engine(migrated_db_url)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(REGISTRY_TABLES)} CASCADE"))
    yield engine
    engine.dispose()


@pytest.fixture
def engine(clean_engine: Engine) -> Engine:
    """The test DB with every case and registry table emptied (see REGISTRY_TABLES)."""
    return clean_engine


@pytest.fixture
def client(engine: Engine, migrated_db_url: str, tmp_path: Path) -> TestClient:
    from app.config import Settings, load_settings
    from app.main import create_app

    settings = load_settings(env={"DATABASE_URL": migrated_db_url})
    return TestClient(
        create_app(Settings(**{**settings.__dict__, "log_file": tmp_path / "app.jsonl"}))
    )
