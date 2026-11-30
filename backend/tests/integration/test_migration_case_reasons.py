"""Task 23 AC5: a data migration rewrites each stored case's `reasons` the way a new run builds
them. Drug notes are removed from the header; in place of the first removed entry go the
labelled notes ("<product>: <note>") of the case's NEEDS_HUMAN_REVIEW drugs, in drug order. Other
entries keep their order. Clean data is unchanged, downgrade is a no-op, the audit is untouched.

Each test gets its own throwaway `*_test` database, migrated to the revision before the data
migration, seeded with synthetic rows, then upgraded. Synthetic patients only.
"""

import json
import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.db.migrate import alembic_config
from tests.db_guard import assert_test_database
from tests.integration.conftest import DEFAULT_TEST_URL

pytestmark = pytest.mark.integration

# Revision 0005 was taken (0005_actions.py), so the data migration is 0006.
BEFORE = "0005"
CASE_REASONS = "0006"

REGIMEN_NOTE = "part of the regimen request; decided with the target drug"
NO_CRITERIA_NOTE = "PA is required but no reviewed criteria exist for this drug"
UNREVIEWED_NOTE = "criteria for aetna-cpb-0890 are not yet reviewed; demo switch is off"
CONFLICT_NOTE = "conflicting EGFR results: Observation/x-egfr-tissue, Observation/x-egfr-liquid"
POLICY_SILENT_NOTE = "line-of-therapy: not found in the policy"
HALT = "unsupported insurer/plan: cigna / cigna-commercial"
DRIFT = "regimen changed: approval for J9271 no longer covers the order"


@dataclass(frozen=True)
class Drug:
    drug_id: str
    product: str
    role: str
    outcome: str | None
    notes: Sequence[str] = ()


@dataclass(frozen=True)
class Case:
    id: str
    status: str
    reasons: Sequence[str]
    drugs: Sequence[Drug] = ()
    transitions: Sequence[str] = field(default_factory=tuple)


@pytest.fixture
def db_url() -> Iterator[str]:
    """A fresh database at the revision before the data migration."""
    base = make_url(os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL))
    stem = (base.database or "priorauth_test").removesuffix("_test")
    url = base.set(database=f"{stem}_case_reasons_test")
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


def _seed(engine: Engine, *cases: Case) -> None:
    at = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    with engine.begin() as conn:
        for case in cases:
            conn.execute(
                text(
                    "INSERT INTO cases (id, event_id, patient_id, status, ordered_on, reasons) "
                    "VALUES (:id, :event, :patient, :status, :ordered, CAST(:reasons AS jsonb))"
                ),
                {
                    "id": case.id,
                    "event": f"evt-{case.id}",
                    "patient": f"synthetic-{case.id}",
                    "status": case.status,
                    "ordered": "2026-11-20",
                    "reasons": json.dumps(list(case.reasons)),
                },
            )
            for drug in case.drugs:
                conn.execute(
                    text(
                        "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role, outcome, "
                        "notes) VALUES (:case, :drug, :hcpcs, :product, :role, :outcome, "
                        "CAST(:notes AS jsonb))"
                    ),
                    {
                        "case": case.id,
                        "drug": drug.drug_id,
                        "hcpcs": "J9999",
                        "product": drug.product,
                        "role": drug.role,
                        "outcome": drug.outcome,
                        "notes": json.dumps(list(drug.notes)),
                    },
                )
            for reason in case.transitions:
                conn.execute(
                    text(
                        "INSERT INTO case_transitions (case_id, from_status, to_status, actor, "
                        "reason, at) VALUES (:case, 'CHECKING', :status, 'agent', :reason, :at)"
                    ),
                    {"case": case.id, "status": case.status, "reason": reason, "at": at},
                )


def _reasons(engine: Engine) -> dict[str, list[str]]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, reasons FROM cases ORDER BY id")).all()
    return {r.id: list(r.reasons) for r in rows}


def _drug_notes(engine: Engine) -> list[tuple[str, str, list[str]]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT case_id, drug_id, notes FROM case_drugs ORDER BY id")
        ).all()
    return [(r.case_id, r.drug_id, list(r.notes)) for r in rows]


def _transitions(engine: Engine) -> list[tuple[str, str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT case_id, to_status, reason FROM case_transitions ORDER BY id")
        ).all()
    return [(r.case_id, r.to_status, r.reason) for r in rows]


def _upgrade(db_url: str) -> None:
    command.upgrade(alembic_config(db_url), CASE_REASONS)


# Synthetic stored cases, shaped like the old run_case wrote them --------------------------

REGIMEN_TARGET = Drug("bevacizumab", "Mvasi", "target", "READY_FOR_REVIEW")
BACKBONE = [
    Drug(d, d.capitalize(), "backbone", None, [REGIMEN_NOTE])
    for d in ("oxaliplatin", "leucovorin", "fluorouracil")
]
REGIMEN_CASE = Case(
    "case-regimen",
    "READY_FOR_REVIEW",
    [REGIMEN_NOTE] * 3,
    [REGIMEN_TARGET, *BACKBONE],
    ["; ".join([REGIMEN_NOTE] * 3)],
)
REVIEW_CASE = Case(
    "case-review",
    "NEEDS_HUMAN_REVIEW",
    [NO_CRITERIA_NOTE, UNREVIEWED_NOTE],
    [
        Drug("pemetrexed", "Pemfexy", "backbone", "NEEDS_HUMAN_REVIEW", [NO_CRITERIA_NOTE]),
        Drug("pembrolizumab", "Keytruda", "target", "NEEDS_HUMAN_REVIEW", [UNREVIEWED_NOTE]),
    ],
    [f"{NO_CRITERIA_NOTE}; {UNREVIEWED_NOTE}"],
)
HALTED_CASE = Case("case-halted", "NEEDS_HUMAN_REVIEW", [HALT], [], [HALT])


# AC5 -------------------------------------------------------------------------------------


def test_ac5_regimen_case_loses_the_three_repeated_lines(engine: Engine, db_url: str) -> None:
    _seed(engine, REGIMEN_CASE)
    _upgrade(db_url)
    assert _reasons(engine)["case-regimen"] == []


def test_ac5_human_review_case_gets_labelled_lines_in_drug_order(
    engine: Engine, db_url: str
) -> None:
    _seed(engine, REVIEW_CASE)
    _upgrade(db_url)
    assert _reasons(engine)["case-review"] == [
        f"Pemfexy: {NO_CRITERIA_NOTE}",
        f"Keytruda: {UNREVIEWED_NOTE}",
    ]


def test_ac5_every_note_of_a_blocked_drug_gets_its_own_labelled_line(
    engine: Engine, db_url: str
) -> None:
    case = Case(
        "case-conflict",
        "NEEDS_HUMAN_REVIEW",
        [UNREVIEWED_NOTE, CONFLICT_NOTE],
        [
            Drug(
                "pembrolizumab",
                "Keytruda",
                "target",
                "NEEDS_HUMAN_REVIEW",
                [UNREVIEWED_NOTE, CONFLICT_NOTE],
            )
        ],
    )
    _seed(engine, case)
    _upgrade(db_url)
    assert _reasons(engine)["case-conflict"] == [
        f"Keytruda: {UNREVIEWED_NOTE}",
        f"Keytruda: {CONFLICT_NOTE}",
    ]


def test_ac5_drift_reason_after_the_notes_stays_after_them(engine: Engine, db_url: str) -> None:
    case = Case(
        "case-drift",
        "NEEDS_HUMAN_REVIEW",
        [REGIMEN_NOTE, UNREVIEWED_NOTE, REGIMEN_NOTE, DRIFT],
        [
            Drug("pembrolizumab", "Keytruda", "target", "NEEDS_HUMAN_REVIEW", [UNREVIEWED_NOTE]),
            Drug("carboplatin", "Carboplatin", "backbone", None, [REGIMEN_NOTE]),
            Drug("pemetrexed", "Pemetrexed", "backbone", None, [REGIMEN_NOTE]),
        ],
    )
    _seed(engine, case)
    _upgrade(db_url)
    assert _reasons(engine)["case-drift"] == [f"Keytruda: {UNREVIEWED_NOTE}", DRIFT]


def test_ac5_labelled_notes_go_where_the_first_removed_entry_was(
    engine: Engine, db_url: str
) -> None:
    case = Case(
        "case-order",
        "NEEDS_HUMAN_REVIEW",
        ["a case-level reason", REGIMEN_NOTE, UNREVIEWED_NOTE, DRIFT],
        [
            Drug("oxaliplatin", "Oxaliplatin", "backbone", None, [REGIMEN_NOTE]),
            Drug("bevacizumab", "Avastin", "target", "NEEDS_HUMAN_REVIEW", [UNREVIEWED_NOTE]),
        ],
    )
    _seed(engine, case)
    _upgrade(db_url)
    assert _reasons(engine)["case-order"] == [
        "a case-level reason",
        f"Avastin: {UNREVIEWED_NOTE}",
        DRIFT,
    ]


def test_ac5_notes_of_ready_and_not_met_drugs_are_removed_without_a_label(
    engine: Engine, db_url: str
) -> None:
    ready = Case(
        "case-ready",
        "READY_FOR_REVIEW",
        [POLICY_SILENT_NOTE],
        [Drug("bevacizumab", "Mvasi", "target", "READY_FOR_REVIEW", [POLICY_SILENT_NOTE])],
    )
    not_met = Case(
        "case-not-met",
        "NOT_MET",
        [REGIMEN_NOTE, DRIFT],
        [
            Drug("bevacizumab", "Avastin", "target", "NOT_MET", []),
            Drug("oxaliplatin", "Oxaliplatin", "backbone", None, [REGIMEN_NOTE]),
        ],
    )
    _seed(engine, ready, not_met)
    _upgrade(db_url)
    reasons = _reasons(engine)
    assert reasons["case-ready"] == []
    assert reasons["case-not-met"] == [DRIFT]


def test_ac5_halted_case_without_drug_rows_is_unchanged(engine: Engine, db_url: str) -> None:
    _seed(engine, HALTED_CASE)
    _upgrade(db_url)
    assert _reasons(engine)["case-halted"] == [HALT]


def test_ac5_case_level_reasons_not_equal_to_a_drug_note_are_kept(
    engine: Engine, db_url: str
) -> None:
    # Only an exact match to one of the case's own drug notes is removed: a reason that merely
    # contains a note, or equals another case's note, stays.
    case = Case(
        "case-near-miss",
        "READY_FOR_REVIEW",
        [f"{REGIMEN_NOTE}.", UNREVIEWED_NOTE],
        [Drug("bevacizumab", "Mvasi", "target", "READY_FOR_REVIEW", [])],
    )
    _seed(engine, case, REVIEW_CASE)
    _upgrade(db_url)
    assert _reasons(engine)["case-near-miss"] == [f"{REGIMEN_NOTE}.", UNREVIEWED_NOTE]


def test_ac5_already_clean_cases_are_unchanged(engine: Engine, db_url: str) -> None:
    clean = [
        Case(
            "clean-review",
            "NEEDS_HUMAN_REVIEW",
            [f"Pemfexy: {NO_CRITERIA_NOTE}", f"Keytruda: {UNREVIEWED_NOTE}"],
            REVIEW_CASE.drugs,
        ),
        Case("clean-regimen", "READY_FOR_REVIEW", [], REGIMEN_CASE.drugs),
        Case(
            "clean-review-no-notes",
            "NEEDS_HUMAN_REVIEW",
            [],
            [Drug("pembrolizumab", "Keytruda", "target", "NEEDS_HUMAN_REVIEW", [])],
        ),
        Case(
            "clean-drift",
            "NEEDS_HUMAN_REVIEW",
            [f"Keytruda: {UNREVIEWED_NOTE}", DRIFT],
            [Drug("pembrolizumab", "Keytruda", "target", "NEEDS_HUMAN_REVIEW", [UNREVIEWED_NOTE])],
        ),
        Case(
            "clean-no-pa",
            "NO_PA_REQUIRED",
            [],
            [Drug("pembrolizumab", "Keytruda", "target", "NO_PA_REQUIRED", [])],
        ),
    ]
    _seed(engine, *clean)
    before = _reasons(engine)
    _upgrade(db_url)
    assert _reasons(engine) == before


def test_ac5_a_second_run_changes_nothing(engine: Engine, db_url: str) -> None:
    _seed(engine, REGIMEN_CASE, REVIEW_CASE, HALTED_CASE)
    _upgrade(db_url)
    first = _reasons(engine)
    command.downgrade(alembic_config(db_url), BEFORE)  # a no-op, so the upgrade runs again
    _upgrade(db_url)
    assert _reasons(engine) == first


def test_ac5_downgrade_is_a_no_op(engine: Engine, db_url: str) -> None:
    _seed(engine, REGIMEN_CASE, REVIEW_CASE)
    _upgrade(db_url)
    upgraded = _reasons(engine)
    command.downgrade(alembic_config(db_url), BEFORE)
    assert _reasons(engine) == upgraded
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version == BEFORE


def test_ac5_audit_transitions_and_drug_notes_are_untouched(engine: Engine, db_url: str) -> None:
    _seed(engine, REGIMEN_CASE, REVIEW_CASE, HALTED_CASE)
    transitions, notes = _transitions(engine), _drug_notes(engine)
    _upgrade(db_url)
    assert _transitions(engine) == transitions
    assert _drug_notes(engine) == notes
    assert ("case-regimen", "READY_FOR_REVIEW", "; ".join([REGIMEN_NOTE] * 3)) in transitions


def test_ac5_an_empty_database_migrates(engine: Engine, db_url: str) -> None:
    _upgrade(db_url)
    assert _reasons(engine) == {}
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version == CASE_REASONS
