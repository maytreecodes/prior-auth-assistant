"""Task 34 AC3: `drug_id` means the catalog drug ID everywhere, or null where no single catalog
drug applies. A migration (the revision right after 0008) converts existing rows, and its
downgrade restores them:

- `outbox.drug_id` becomes nullable and `outbox.codes` (jsonb, NOT NULL, default `[]`) is added;
- drift alerts (kind `drift_alert`): `drug_id` → NULL, `codes` → the comma-split old value
  (the old placeholder `regimen` → `[]`); other outbox rows keep their drug ID, `codes` `[]`;
- seeded drugs (`case_drugs`, role `seeded`): `drug_id` → the catalog drug of their `hcpcs`
  (`drug_codes.drug_id`), NULL when the code isn't in `drug_codes`; other rows are untouched.

Downgrade: drift alerts get back the comma-joined codes (or `regimen` when there are none),
seeded rows get back `lower(product)`.

Each test gets its own throwaway `*_test` database at 0008 with synthetic rows."""

import json
import os
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.db.migrate import alembic_config
from tests.db_guard import assert_test_database
from tests.integration.conftest import DEFAULT_TEST_URL

pytestmark = pytest.mark.integration

BEFORE = "0008"


def _revision(db_url: str) -> str:
    """The revision whose parent is 0008: Task 34's migration (expected id 0009)."""
    script = ScriptDirectory.from_config(alembic_config(db_url))
    children = [r.revision for r in script.walk_revisions() if r.down_revision == BEFORE]
    assert len(children) == 1, f"expected one migration after {BEFORE}, found {children}"
    return children[0]


@pytest.fixture
def db_url() -> Iterator[str]:
    """A fresh database at revision 0008."""
    base = make_url(os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL))
    stem = (base.database or "priorauth_test").removesuffix("_test")
    url = base.set(database=f"{stem}_drug_id_meaning_test")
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


# Synthetic rows, as the code before Task 34 stored them.
SEEDED_CASE = "case-seed-demo-5"
DRIFT_CASE = "case-seed-g6"
CASE_DRUGS_BEFORE = [
    # (hcpcs, role, drug_id, product)
    ("J9263", "seeded", "oxaliplatin", "oxaliplatin"),
    ("Q5107", "seeded", "mvasi", "Mvasi"),  # product name lower-cased, not the catalog ID
    ("J9271", "seeded", "keytruda", "Keytruda"),
    ("J9998", "seeded", "synthetic mystery", "Synthetic Mystery"),  # code not in drug_codes
    ("J9035", "target", "bevacizumab", "Avastin"),  # a normal row: untouched
    ("J9045", "backbone", "carboplatin", "carboplatin"),  # a normal row: untouched
    ("J9299", "unsupported", None, "J9299"),  # Task 28: null, as today
]
OUTBOX_BEFORE = [
    # (kind, recipient, drug_id)
    ("drift_alert", "coordinator", "J9206"),
    ("drift_alert", "coordinator", "J0640,J9206,Q5107"),
    ("drift_alert", "coordinator", "regimen"),  # no codes were added (e.g. a plan change)
    ("care_team_note", "care_team", "bevacizumab"),
    ("document_request", "outside_lab", "pembrolizumab"),
]


def _seed(engine: Engine) -> None:
    with engine.begin() as conn:
        for drug_id, cls, role in (
            ("oxaliplatin", "platinum", "backbone"),
            ("bevacizumab", "VEGF", "target"),
            ("pembrolizumab", "PD-1", "target"),
            ("carboplatin", "platinum", "backbone"),
        ):
            conn.execute(
                text("INSERT INTO drugs (id, drug_class, role) VALUES (:id, :c, :r)"),
                {"id": drug_id, "c": cls, "r": role},
            )
        for hcpcs, drug_id, name in (
            ("J9263", "oxaliplatin", "oxaliplatin"),
            ("J9035", "bevacizumab", "Avastin"),
            ("Q5107", "bevacizumab", "Mvasi"),
            ("J9271", "pembrolizumab", "Keytruda"),
            ("J9045", "carboplatin", "carboplatin"),
        ):
            conn.execute(
                text("INSERT INTO drug_codes (hcpcs, drug_id, product_name) VALUES (:h, :d, :n)"),
                {"h": hcpcs, "d": drug_id, "n": name},
            )
        for case_id in (SEEDED_CASE, DRIFT_CASE):
            conn.execute(
                text(
                    "INSERT INTO cases (id, event_id, patient_id, status, ordered_on, reasons)"
                    " VALUES (:id, :e, 'synthetic-patient', 'APPROVED', '2026-08-05',"
                    " CAST('[]' AS jsonb))"
                ),
                {"id": case_id, "e": f"evt-{case_id}"},
            )
        for hcpcs, role, drug_id, product in CASE_DRUGS_BEFORE:
            conn.execute(
                text(
                    "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role, pa_required,"
                    " outcome) VALUES (:c, :d, :h, :p, :r, true, 'APPROVED')"
                ),
                {"c": SEEDED_CASE, "d": drug_id, "h": hcpcs, "p": product, "r": role},
            )
        for kind, recipient, drug_id in OUTBOX_BEFORE:
            conn.execute(
                text(
                    "INSERT INTO outbox (case_id, kind, recipient, drug_id, subject, body, status,"
                    " generated_by) VALUES (:c, :k, :r, :d, 'Synthetic subject',"
                    " 'Synthetic body', 'draft', 'template')"
                ),
                {"c": DRIFT_CASE, "k": kind, "r": recipient, "d": drug_id},
            )


def _case_drugs(engine: Engine) -> list[tuple[str, str, str | None, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT hcpcs, role, drug_id, product FROM case_drugs ORDER BY id")
        ).all()
    return [(r.hcpcs, r.role, r.drug_id, r.product) for r in rows]


def _outbox(engine: Engine, with_codes: bool) -> list[tuple[Any, ...]]:
    query = (
        "SELECT kind, recipient, drug_id, codes FROM outbox ORDER BY id"
        if with_codes
        else "SELECT kind, recipient, drug_id FROM outbox ORDER BY id"
    )
    with engine.connect() as conn:
        rows = conn.execute(text(query)).all()
    return [tuple(r) for r in rows]


def _column(engine: Engine, table: str, column: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = (
            conn.execute(
                text(
                    "SELECT is_nullable, data_type, column_default"
                    " FROM information_schema.columns"
                    " WHERE table_name = :t AND column_name = :c"
                ),
                {"t": table, "c": column},
            )
            .mappings()
            .first()
        )
    return dict(row) if row else None


# ---- schema ---------------------------------------------------------------------------------


def test_ac3_before_the_migration_outbox_drug_id_is_required_and_there_are_no_codes(
    engine: Engine,
) -> None:
    assert _column(engine, "outbox", "drug_id")["is_nullable"] == "NO"  # type: ignore[index]
    assert _column(engine, "outbox", "codes") is None


def test_ac3_upgrade_makes_outbox_drug_id_nullable_and_adds_a_required_codes_list(
    engine: Engine, db_url: str
) -> None:
    command.upgrade(alembic_config(db_url), _revision(db_url))
    assert _column(engine, "outbox", "drug_id")["is_nullable"] == "YES"  # type: ignore[index]
    codes = _column(engine, "outbox", "codes")
    assert codes is not None
    assert codes["is_nullable"] == "NO"
    assert codes["data_type"] == "jsonb"
    assert "[]" in (codes["column_default"] or "")


def test_ac3_the_migration_is_the_new_head(db_url: str) -> None:
    script = ScriptDirectory.from_config(alembic_config(db_url))
    assert script.get_current_head() == _revision(db_url)


# ---- upgrade converts existing rows ---------------------------------------------------------


def test_ac3_upgrade_converts_drift_alerts_to_no_drug_and_a_codes_list(
    engine: Engine, db_url: str
) -> None:
    _seed(engine)
    command.upgrade(alembic_config(db_url), _revision(db_url))
    assert _outbox(engine, with_codes=True) == [
        ("drift_alert", "coordinator", None, ["J9206"]),
        ("drift_alert", "coordinator", None, ["J0640", "J9206", "Q5107"]),
        ("drift_alert", "coordinator", None, []),  # the old "regimen" placeholder: no codes
        ("care_team_note", "care_team", "bevacizumab", []),  # other rows keep their drug ID
        ("document_request", "outside_lab", "pembrolizumab", []),
    ]


def test_ac3_upgrade_gives_seeded_rows_the_catalog_drug_of_their_code(
    engine: Engine, db_url: str
) -> None:
    _seed(engine)
    command.upgrade(alembic_config(db_url), _revision(db_url))
    assert _case_drugs(engine) == [
        ("J9263", "seeded", "oxaliplatin", "oxaliplatin"),
        ("Q5107", "seeded", "bevacizumab", "Mvasi"),
        ("J9271", "seeded", "pembrolizumab", "Keytruda"),
        ("J9998", "seeded", None, "Synthetic Mystery"),  # unknown code: null, never a name
        ("J9035", "target", "bevacizumab", "Avastin"),
        ("J9045", "backbone", "carboplatin", "carboplatin"),
        ("J9299", "unsupported", None, "J9299"),
    ]


def test_ac3_after_upgrade_a_new_outbox_row_without_codes_gets_an_empty_list(
    engine: Engine, db_url: str
) -> None:
    _seed(engine)
    command.upgrade(alembic_config(db_url), _revision(db_url))
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO outbox (case_id, kind, recipient, drug_id, subject, body, status,"
                " generated_by) VALUES (:c, 'care_team_note', 'care_team', 'pembrolizumab',"
                " 's', 'b', 'draft', 'llm')"
            ),
            {"c": DRIFT_CASE},
        )
    assert _outbox(engine, with_codes=True)[-1] == (
        "care_team_note",
        "care_team",
        "pembrolizumab",
        [],
    )


def test_edge_upgrade_on_an_empty_database_succeeds(engine: Engine, db_url: str) -> None:
    command.upgrade(alembic_config(db_url), _revision(db_url))
    assert _outbox(engine, with_codes=True) == []
    assert _case_drugs(engine) == []


# ---- downgrade restores them ----------------------------------------------------------------


def test_ac3_downgrade_restores_the_old_drift_alert_and_seeded_values(
    engine: Engine, db_url: str
) -> None:
    _seed(engine)
    cfg = alembic_config(db_url)
    command.upgrade(cfg, _revision(db_url))
    command.downgrade(cfg, BEFORE)
    assert _column(engine, "outbox", "codes") is None
    assert _column(engine, "outbox", "drug_id")["is_nullable"] == "NO"  # type: ignore[index]
    assert _outbox(engine, with_codes=False) == [tuple(r) for r in OUTBOX_BEFORE]
    assert _case_drugs(engine) == [
        ("J9263", "seeded", "oxaliplatin", "oxaliplatin"),
        ("Q5107", "seeded", "mvasi", "Mvasi"),
        ("J9271", "seeded", "keytruda", "Keytruda"),
        ("J9998", "seeded", "synthetic mystery", "Synthetic Mystery"),
        ("J9035", "target", "bevacizumab", "Avastin"),
        ("J9045", "backbone", "carboplatin", "carboplatin"),
        ("J9299", "unsupported", None, "J9299"),
    ]


def test_ac3_downgrade_converts_drift_alerts_written_after_the_upgrade(
    engine: Engine, db_url: str
) -> None:
    """Drift alerts stored the new way (no drug, a codes list) downgrade to the old encoding."""
    _seed(engine)
    cfg = alembic_config(db_url)
    command.upgrade(cfg, _revision(db_url))
    with engine.begin() as conn:
        for codes in (["J9277"], ["J0640", "J9206"], []):
            conn.execute(
                text(
                    "INSERT INTO outbox (case_id, kind, recipient, drug_id, codes, subject, body,"
                    " status, generated_by) VALUES (:c, 'drift_alert', 'coordinator', NULL,"
                    " CAST(:codes AS jsonb), 's', 'b', 'draft', 'template')"
                ),
                {"c": DRIFT_CASE, "codes": json.dumps(codes)},
            )
    command.downgrade(cfg, BEFORE)
    assert [r[2] for r in _outbox(engine, with_codes=False)][-3:] == [
        "J9277",
        "J0640,J9206",
        "regimen",
    ]


def test_edge_upgrade_downgrade_upgrade_round_trip(engine: Engine, db_url: str) -> None:
    _seed(engine)
    cfg = alembic_config(db_url)
    revision = _revision(db_url)
    command.upgrade(cfg, revision)
    first = (_outbox(engine, with_codes=True), _case_drugs(engine))
    command.downgrade(cfg, BEFORE)
    command.upgrade(cfg, revision)
    assert (_outbox(engine, with_codes=True), _case_drugs(engine)) == first
