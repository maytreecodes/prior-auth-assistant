"""SQL for approvals: the drift check (design §7 "Drift") and the simulated regimen change."""

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine, text

from app.db.case_store import insert_transition
from app.domain.state_machine import CaseStatus, transition


@dataclass(frozen=True)
class CaseRegimen:
    id: str
    patient_id: str
    status: str
    codes: list[str]  # the case's drug codes, in order


def case_regimen(engine: Engine, case_id: str) -> CaseRegimen | None:
    """A case (any status) and its drug codes, for a simulated regimen change. None when
    there's no case; the caller checks the status."""
    with engine.connect() as conn:
        case = conn.execute(
            text("SELECT id, patient_id, status FROM cases WHERE id = :id"), {"id": case_id}
        ).first()
        if case is None:
            return None
        codes = conn.execute(
            text("SELECT hcpcs FROM case_drugs WHERE case_id = :c ORDER BY id"), {"c": case.id}
        ).scalars()
        return CaseRegimen(case.id, case.patient_id, case.status, list(codes))


def active_approval(conn: Connection, patient_id: str, replaces_case_id: str | None) -> Any:
    """The patient's active approval (the one named, or the latest), locked for the check."""
    return conn.execute(
        text(
            "SELECT a.id, a.case_id, a.plan_id, a.codes FROM approvals a"
            " JOIN cases c ON c.id = a.case_id"
            " WHERE a.patient_id = :p AND a.active AND c.status = 'APPROVED'"
            " AND (CAST(:replaces AS text) IS NULL OR a.case_id = :replaces)"
            " ORDER BY a.approved_on DESC, a.id DESC LIMIT 1 FOR UPDATE OF a, c"
        ),
        {"p": patient_id, "replaces": replaces_case_id},
    ).first()


def retired_by(conn: Connection, case_id: str) -> str | None:
    """The approved case whose approval this (new) case already retired, if any."""
    found: str | None = conn.execute(
        text("SELECT case_id FROM approvals WHERE drifted_by_case_id = :c LIMIT 1"),
        {"c": case_id},
    ).scalar()
    return found


def record_drift(
    conn: Connection,
    approval: Any,
    reason: str,
    codes: list[str],
    new_case_id: str,
    body: str,
) -> None:
    """The approved case → DRIFT_DETECTED with the reason, its approval retired, and an unsent
    alert for the coordinator. The alert is about the regimen, not one drug: `drug_id` stays
    null and `codes` holds the codes it is about (Task 34)."""
    insert_transition(
        conn,
        approval.case_id,
        transition(CaseStatus.APPROVED, CaseStatus.DRIFT_DETECTED, actor="agent", reason=reason),
    )
    conn.execute(
        text("UPDATE cases SET reasons = reasons || CAST(:r AS jsonb) WHERE id = :c"),
        {"r": json.dumps([reason]), "c": approval.case_id},
    )
    conn.execute(
        text("UPDATE approvals SET active = false, drifted_by_case_id = :n WHERE id = :id"),
        {"n": new_case_id, "id": approval.id},
    )
    conn.execute(
        text(
            "INSERT INTO outbox (case_id, kind, recipient, drug_id, codes, subject, body, status,"
            " generated_by) VALUES (:c, 'drift_alert', 'coordinator', NULL,"
            " CAST(:codes AS jsonb), :s, :b, 'draft', 'template')"
        ),
        {
            "c": approval.case_id,
            "codes": json.dumps(codes),
            "s": "Regimen change not covered by the existing authorization",
            "b": body,
        },
    )
