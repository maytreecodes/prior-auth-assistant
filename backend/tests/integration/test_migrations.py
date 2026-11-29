import pytest
from sqlalchemy import create_engine, text

from app.db.session import check_db

pytestmark = pytest.mark.integration


def test_upgrade_head_creates_vector_extension(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    with engine.connect() as conn:
        ext = conn.execute(
            text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
    assert ext == "vector"


def test_check_db_is_true_for_a_live_database(migrated_db_url: str) -> None:
    assert check_db(create_engine(migrated_db_url)) is True


def test_health_endpoint_reports_db_up(migrated_db_url: str, make_settings) -> None:  # type: ignore[no-untyped-def]
    from fastapi.testclient import TestClient

    from app.main import create_app

    resp = TestClient(create_app(make_settings(database_url=migrated_db_url))).get("/health")
    assert resp.json()["db"] == "up"
