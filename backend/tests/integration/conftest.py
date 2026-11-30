"""Integration tests run against the Docker Postgres (locally) or the CI service container.

They use a separate `priorauth_test` database so the demo data is never touched.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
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
