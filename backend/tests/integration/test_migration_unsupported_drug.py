"""Task 28 AC2: a migration makes `case_drugs.drug_id` nullable, so an unsupported code's row can
store no catalog drug. It upgrades and downgrades on a database with existing case rows.

The migration is the revision right after 0006 (the current head before Task 28). Each test gets
its own throwaway `*_test` database, migrated to 0006 and seeded with synthetic rows. Synthetic
patients only."""

import json
import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.db.migrate import alembic_config
from tests.db_guard import assert_test_database
from tests.integration.conftest import DEFAULT_TEST_URL

pytestmark = pytest.mark.integration

BEFORE = "0006"


def _nullable_revision(db_url: str) -> str:
    """The revision whose parent is 0006: Task 28's migration."""
    script = ScriptDirectory.from_config(alembic_config(db_url))
    children = [r.revision for r in script.walk_revisions() if r.down_revision == BEFORE]
    assert len(children) == 1, f"expected one migration after {BEFORE}, found {children}"
    return children[0]


@pytest.fixture
def db_url() -> Iterator[str]:
    """A fresh database at revision 0006."""
    base = make_url(os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL))
    stem = (base.database or "priorauth_test").removesuffix("_test")
    url = base.set(database=f"{stem}_unsupported_drug_test")
    rendered = url.render_as_string(hide_password=False)
    assert_test_database(rendered)
    admin = create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    command.upgrade(alembic_config(rendered), BEFORE)
    yield rendered
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def engine(db_url: str) -> Iterator[Engine]:
    eng = create_engine(db_url)
    yield eng
    eng.dispose()


def _seed_supported_case(engine: Engine) -> None:
    """A stored case from before Task 28: carboplatin (no PA) and Keytruda (PA needed)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO cases (id, event_id, patient_id, status, ordered_on, reasons)"
                " VALUES ('case-old', 'evt-case-old', 'synthetic-case-old', 'READY_FOR_REVIEW',"
                " '2026-11-20', CAST(:reasons AS jsonb))"
            ),
            {"reasons": json.dumps([])},
        )
        for drug_id, hcpcs, product, role, pa, outcome in (
            ("carboplatin", "J9045", "carboplatin", "backbone", False, "NO_PA_REQUIRED"),
            ("pembrolizumab", "J9271", "Keytruda", "target", True, "READY_FOR_REVIEW"),
        ):
            conn.execute(
                text(
                    "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role, pa_required,"
                    " outcome) VALUES ('case-old', :drug, :hcpcs, :product, :role, :pa, :outcome)"
                ),
                {
                    "drug": drug_id,
                    "hcpcs": hcpcs,
                    "product": product,
                    "role": role,
                    "pa": pa,
                    "outcome": outcome,
                },
            )


def _insert_unsupported_row(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role, pa_required,"
                " outcome, notes) VALUES ('case-old', NULL, 'J9299', 'J9299', 'unsupported', NULL,"
                " 'NEEDS_HUMAN_REVIEW', CAST(:notes AS jsonb))"
            ),
            {
                "notes": json.dumps(
                    ["this drug isn't supported yet, so no PA answer or rules check"]
                )
            },
        )


def _drug_id_nullable(engine: Engine) -> bool:
    with engine.connect() as conn:
        value = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns"
                " WHERE table_name = 'case_drugs' AND column_name = 'drug_id'"
            )
        ).scalar_one()
    return value == "YES"


def _supported_rows(engine: Engine) -> list[tuple[str, str, str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT drug_id, hcpcs, product, outcome FROM case_drugs"
                " WHERE drug_id IS NOT NULL ORDER BY id"
            )
        ).all()
    return [(r.drug_id, r.hcpcs, r.product, r.outcome) for r in rows]


OLD_ROWS = [
    ("carboplatin", "J9045", "carboplatin", "NO_PA_REQUIRED"),
    ("pembrolizumab", "J9271", "Keytruda", "READY_FOR_REVIEW"),
]


def test_ac2_drug_id_is_not_nullable_before_the_migration(engine: Engine) -> None:
    assert _drug_id_nullable(engine) is False


def test_ac2_upgrade_makes_drug_id_nullable_and_keeps_existing_case_rows(
    engine: Engine, db_url: str
) -> None:
    _seed_supported_case(engine)
    command.upgrade(alembic_config(db_url), _nullable_revision(db_url))
    assert _drug_id_nullable(engine) is True
    assert _supported_rows(engine) == OLD_ROWS


def test_ac2_after_upgrade_an_unsupported_row_with_no_drug_id_can_be_stored(
    engine: Engine, db_url: str
) -> None:
    _seed_supported_case(engine)
    command.upgrade(alembic_config(db_url), _nullable_revision(db_url))
    _insert_unsupported_row(engine)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT drug_id, role, product FROM case_drugs WHERE hcpcs = 'J9299'")
        ).one()
    assert (row.drug_id, row.role, row.product) == (None, "unsupported", "J9299")


def test_edge_upgrade_to_head_reaches_the_nullable_column(engine: Engine, db_url: str) -> None:
    _seed_supported_case(engine)
    command.upgrade(alembic_config(db_url), "head")
    assert _drug_id_nullable(engine) is True
    assert _supported_rows(engine) == OLD_ROWS


def test_ac2_downgrade_restores_not_null_and_keeps_existing_case_rows(
    engine: Engine, db_url: str
) -> None:
    _seed_supported_case(engine)
    cfg = alembic_config(db_url)
    command.upgrade(cfg, _nullable_revision(db_url))
    command.downgrade(cfg, BEFORE)
    assert _drug_id_nullable(engine) is False
    assert _supported_rows(engine) == OLD_ROWS


def test_ac2_downgrade_succeeds_with_an_unsupported_row_stored(engine: Engine, db_url: str) -> None:
    """A database that already holds an unsupported row (drug_id null) still downgrades; the
    supported rows are unchanged and the column is NOT NULL again."""
    _seed_supported_case(engine)
    cfg = alembic_config(db_url)
    command.upgrade(cfg, _nullable_revision(db_url))
    _insert_unsupported_row(engine)
    command.downgrade(cfg, BEFORE)
    assert _drug_id_nullable(engine) is False
    assert _supported_rows(engine) == OLD_ROWS


def test_edge_upgrade_downgrade_upgrade_round_trip(engine: Engine, db_url: str) -> None:
    _seed_supported_case(engine)
    cfg = alembic_config(db_url)
    revision = _nullable_revision(db_url)
    command.upgrade(cfg, revision)
    command.downgrade(cfg, BEFORE)
    command.upgrade(cfg, revision)
    assert _drug_id_nullable(engine) is True
    assert _supported_rows(engine) == OLD_ROWS
