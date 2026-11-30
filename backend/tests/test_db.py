import pytest

from app.config import ConfigError
from app.db.migrate import alembic_config
from app.db.session import make_engine
from tests.db_guard import assert_test_database


def test_malformed_database_url_error_hides_password() -> None:
    with pytest.raises(ConfigError) as exc:
        make_engine("not-a-url://user:hunter2@@@")
    assert "hunter2" not in str(exc.value)


@pytest.mark.parametrize("name", ["priorauth", "postgres", "priorauth_test_backup", ""])
def test_guard_refuses_non_test_databases(name: str) -> None:
    with pytest.raises(RuntimeError):
        assert_test_database(f"postgresql+psycopg://u:p@localhost:5432/{name}")


def test_guard_accepts_test_database() -> None:
    assert_test_database("postgresql+psycopg://u:p@localhost:5432/priorauth_test")


def test_offline_migration_renders_sql_without_a_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from alembic import command

    cfg = alembic_config("postgresql+psycopg://x:y@127.0.0.1:1/none")
    command.upgrade(cfg, "head", sql=True)
    assert "CREATE EXTENSION IF NOT EXISTS vector" in capsys.readouterr().out
