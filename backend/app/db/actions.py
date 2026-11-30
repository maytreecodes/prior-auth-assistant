"""Coordinator actions on a case (design §8, §12; PRD FR-4a, FR-8, FR-9, FR-10).

Every action runs in one transaction with the case row locked (`FOR UPDATE`), goes through the
state machine, and writes a `human_actions` row naming the acting user. Handoff builds the case
packet from verified facts only (FR-8) and is blocked until every FDA-label stand-in has its NCCN
box ticked and never allowed for a case that used unreviewed criteria (D14).
"""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, text

from app.db.case_store import _insert_transition
from app.domain.packet import build_packet, cited_conditions, handoff_problems
from app.domain.state_machine import (
    CaseStatus,
    HandoffGuard,
    InvalidTransition,
    transition,
)
from app.ports.chart import ChartRepository
from app.ports.submission import Notifier, PaSubmission
from app.workflow.chart_view import ICD10

DECISIONS = (CaseStatus.APPROVED, CaseStatus.DENIED, CaseStatus.PENDED)
RESOLVE_TARGETS = (CaseStatus.CHECKING, CaseStatus.READY_FOR_REVIEW, CaseStatus.NOT_MET)
# A drafted message is only sendable while its case is still in the state that produced it.
SENDABLE_IN = {"document_request": CaseStatus.NEEDS_DOCS, "care_team_note": CaseStatus.NOT_MET}


class ActionError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _lock_case(conn: Connection, case_id: str) -> dict[str, Any]:
    row = (
        conn.execute(text("SELECT * FROM cases WHERE id = :id FOR UPDATE"), {"id": case_id})
        .mappings()
        .first()
    )
    if row is None:
        raise ActionError(404, "case not found")
    return dict(row)


def _act(conn: Connection, case_id: str, actor: str, action: str, details: dict[str, Any]) -> None:
    conn.execute(
        text(
            "INSERT INTO human_actions (case_id, actor, action, details)"
            " VALUES (:c, :a, :act, CAST(:d AS jsonb))"
        ),
        {"c": case_id, "a": actor, "act": action, "d": json.dumps(details, default=str)},
    )


def _move(
    conn: Connection,
    case: dict[str, Any],
    target: CaseStatus,
    actor: str,
    reason: str,
    guard: HandoffGuard | None = None,
) -> None:
    try:
        t = transition(CaseStatus(case["status"]), target, actor=actor, reason=reason, guard=guard)
    except InvalidTransition as exc:
        raise ActionError(409, str(exc)) from None
    _insert_transition(conn, case["id"], t)


def _unconfirmed_stand_ins(conn: Connection, case_id: str) -> int:
    return int(
        conn.execute(
            text(
                "SELECT count(*) FROM criterion_results r"
                " JOIN case_drugs d ON d.id = r.case_drug_id"
                " WHERE d.case_id = :c AND r.status = 'met_fda_stand_in'"
                " AND r.nccn_confirmed_by IS NULL"
            ),
            {"c": case_id},
        ).scalar_one()
    )


def confirm_nccn(engine: Engine, case_id: str, result_id: int, actor: str) -> None:
    """Tick the NCCN box on one "Met (FDA-label stand-in)" result. Ticking twice is a no-op
    (the first confirmation stands) but both clicks are recorded."""
    with engine.begin() as conn:
        _lock_case(conn, case_id)
        row = conn.execute(
            text(
                "SELECT r.id, r.status, r.nccn_confirmed_by FROM criterion_results r"
                " JOIN case_drugs d ON d.id = r.case_drug_id WHERE r.id = :r AND d.case_id = :c"
            ),
            {"r": result_id, "c": case_id},
        ).first()
        if row is None:
            raise ActionError(404, "criterion result not found on this case")
        if row.status != "met_fda_stand_in":
            raise ActionError(409, "only FDA-label stand-in results need the NCCN confirmation")
        if row.nccn_confirmed_by is None:
            conn.execute(
                text(
                    "UPDATE criterion_results SET nccn_confirmed_by = :a, nccn_confirmed_at = :t"
                    " WHERE id = :r"
                ),
                {"a": actor, "t": datetime.now(UTC), "r": result_id},
            )
        conn.execute(
            text("UPDATE cases SET unconfirmed_stand_ins = :n WHERE id = :c"),
            {"n": _unconfirmed_stand_ins(conn, case_id), "c": case_id},
        )
        _act(conn, case_id, actor, "nccn_confirmed", {"result_id": result_id})


def _event(conn: Connection, case_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = conn.execute(
        text("SELECT payload FROM ehr_events WHERE case_id = :c"), {"c": case_id}
    ).scalar_one()
    return payload


def _drugs_with_results(conn: Connection, case_id: str) -> list[dict[str, Any]]:
    drugs = [
        dict(d)
        for d in conn.execute(
            text("SELECT * FROM case_drugs WHERE case_id = :c ORDER BY id"), {"c": case_id}
        ).mappings()
    ]
    for d in drugs:
        d["results"] = [
            dict(r)
            for r in conn.execute(
                text("SELECT * FROM criterion_results WHERE case_drug_id = :d ORDER BY id"),
                {"d": d["id"]},
            ).mappings()
        ]
    return drugs


def _diagnoses(chart: ChartRepository, patient_id: str, cited: set[str]) -> list[dict[str, str]]:
    """ICD-10 codes of the Condition resources the verified evidence cites (nothing else)."""
    out = []
    for entry in chart.get(patient_id)["entry"]:
        r = entry["resource"]
        if r["resourceType"] != "Condition" or f"Condition/{r['id']}" not in cited:
            continue
        for coding in r.get("code", {}).get("coding", []):
            if coding.get("system") == ICD10:
                out.append({"icd10": coding["code"], "display": coding.get("display", "")})
    return out


def approve_handoff(
    engine: Engine, case_id: str, actor: str, submitter: PaSubmission, chart: ChartRepository
) -> str:
    """Approve and hand off to CoverMyMeds (mock). Returns the submission reference.

    Production note: the submission happens inside the DB transaction; a real handoff needs an
    idempotency key and an outbox pattern so a failed commit can't leave a duplicate."""
    with engine.begin() as conn:
        case = _lock_case(conn, case_id)
        guard = HandoffGuard(
            unconfirmed_stand_ins=_unconfirmed_stand_ins(conn, case_id),
            used_unreviewed_criteria=bool(case["used_unreviewed_criteria"]),
        )
        _move(conn, case, CaseStatus.SUBMITTED, actor, "handoff approved by coordinator", guard)
        drugs = _drugs_with_results(conn, case_id)
        problems = handoff_problems(drugs)
        if problems:
            raise ActionError(409, "not every result is met and verified: " + "; ".join(problems))
        doses = {d["hcpcs"]: d.get("dose") for d in _event(conn, case_id)["drugs"]}
        diagnoses = _diagnoses(chart, case["patient_id"], cited_conditions(drugs))
        packet = build_packet(case, drugs, doses, diagnoses)
        reference = submitter.submit(packet)
        conn.execute(
            text(
                "INSERT INTO submissions (case_id, reference, packet, submitted_by)"
                " VALUES (:c, :ref, CAST(:p AS jsonb), :a)"
            ),
            {"c": case_id, "ref": reference, "p": json.dumps(packet, default=str), "a": actor},
        )
        _act(conn, case_id, actor, "approve_handoff", {"reference": reference})
    return reference


def simulate_decision(engine: Engine, case_id: str, decision: CaseStatus, actor: str) -> None:
    """The clearly labelled "Simulate insurer decision" control (FR-9)."""
    if decision not in DECISIONS:
        raise ActionError(422, "decision must be APPROVED, DENIED or PENDED")
    with engine.begin() as conn:
        case = _lock_case(conn, case_id)
        _move(conn, case, decision, actor, f"simulated insurer decision: {decision.value}")
        conn.execute(
            text(
                "UPDATE submissions SET decision = :d, decided_at = now()"
                " WHERE id = (SELECT max(id) FROM submissions WHERE case_id = :c)"
            ),
            {"d": decision.value, "c": case_id},
        )
        if decision == CaseStatus.APPROVED:
            drugs = conn.execute(
                text("SELECT hcpcs, product FROM case_drugs WHERE case_id = :c ORDER BY id"),
                {"c": case_id},
            ).all()
            conn.execute(
                text(
                    "INSERT INTO approvals (case_id, patient_id, plan_id, codes, products,"
                    " approved_on, source) VALUES (:c, :p, :plan, CAST(:codes AS jsonb),"
                    " CAST(:products AS jsonb), :on, 'simulated')"
                ),
                {
                    "c": case_id,
                    "p": case["patient_id"],
                    "plan": case["plan_id"],
                    "codes": json.dumps([d.hcpcs for d in drugs]),
                    "products": json.dumps([d.product for d in drugs]),
                    "on": datetime.now(UTC).date(),
                },
            )
        _act(
            conn,
            case_id,
            actor,
            "simulate_decision",
            {"decision": decision.value, "simulated": True},
        )


def send_draft(engine: Engine, outbox_id: int, actor: str, notifier: Notifier) -> None:
    """The coordinator sends a reviewed draft through the notification port (never real email)."""
    with engine.begin() as conn:
        row = (
            conn.execute(text("SELECT * FROM outbox WHERE id = :id FOR UPDATE"), {"id": outbox_id})
            .mappings()
            .first()
        )
        if row is None:
            raise ActionError(404, "message not found")
        if row["status"] != "draft":
            raise ActionError(409, "message already sent")
        case = _lock_case(conn, row["case_id"])
        needed = SENDABLE_IN[row["kind"]]
        if case["status"] != needed.value:
            raise ActionError(409, f"the case is {case['status']}; this draft is no longer current")
        reference = notifier.send(row["recipient"], row["subject"], row["body"])
        conn.execute(
            text("UPDATE outbox SET status = 'sent', sent_by = :a, sent_at = now() WHERE id = :id"),
            {"a": actor, "id": outbox_id},
        )
        _act(
            conn,
            row["case_id"],
            actor,
            "send_message",
            {"outbox_id": outbox_id, "reference": reference, "kind": row["kind"]},
        )


def docs_received(engine: Engine, case_id: str, actor: str) -> None:
    """Documents arrived: back to CHECKING and re-run the workflow (a new job)."""
    with engine.begin() as conn:
        case = _lock_case(conn, case_id)
        _move(conn, case, CaseStatus.CHECKING, actor, "documents received")
        conn.execute(
            text("INSERT INTO jobs (case_id, status) VALUES (:c, 'queued')"), {"c": case_id}
        )
        _act(conn, case_id, actor, "docs_received", {})


def resolve_review(
    engine: Engine, case_id: str, target: CaseStatus, reason: str, actor: str
) -> None:
    """A coordinator resolves NEEDS_HUMAN_REVIEW (design §8). → CHECKING also re-runs the case."""
    if target not in RESOLVE_TARGETS:
        raise ActionError(422, "resolve to CHECKING, READY_FOR_REVIEW or NOT_MET")
    with engine.begin() as conn:
        case = _lock_case(conn, case_id)
        if case["status"] != CaseStatus.NEEDS_HUMAN_REVIEW.value:
            raise ActionError(409, "only a case in NEEDS_HUMAN_REVIEW can be resolved")
        _move(conn, case, target, actor, reason)
        if target == CaseStatus.CHECKING:
            conn.execute(
                text("INSERT INTO jobs (case_id, status) VALUES (:c, 'queued')"), {"c": case_id}
            )
        _act(conn, case_id, actor, "resolve_review", {"to": target.value, "reason": reason})
