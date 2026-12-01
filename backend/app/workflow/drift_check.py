"""Run the drift check for a regimen-change event (design §7 "Drift", PRD FR-14).

Finds the patient's active approval (the case named by `replaces_case_id`, or the latest one),
and compares it with the new order:
- the patient's plan changed since the approval → drift (an approval belongs to a plan);
- otherwise `compare_regimens` decides (added code that needs PA → drift, cited).
On drift: the approved case → DRIFT_DETECTED with the reason, its approval is retired, and the
coordinator gets an internal alert; the new regimen is evaluated as its own case.
When the change is covered by the approval, or `replaces_case_id` doesn't match an active
approval for this patient, the new case is stopped with that reason (never a second hand-off-able
request for an approved regimen). Every check is an audited step on the new case.
"""

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine, text

from app.db.case_store import insert_transition
from app.domain.drift import DriftResult, compare_regimens, drift_reason_code
from app.domain.state_machine import CaseStatus, transition
from app.logging_setup import get_logger
from app.ports.chart import UnsupportedCoverage
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from app.workflow.recorder import StepRecord

log = get_logger()


@dataclass(frozen=True)
class DriftCheck:
    approved_case_id: str | None
    result: DriftResult | None
    stop_reason: str | None = None  # set → don't evaluate the new case; route it to review


def _approval(conn: Connection, event: EhrOrderEvent) -> Any:
    return conn.execute(
        text(
            "SELECT a.id, a.case_id, a.plan_id, a.codes FROM approvals a"
            " JOIN cases c ON c.id = a.case_id"
            " WHERE a.patient_id = :p AND a.active AND c.status = 'APPROVED'"
            " AND (CAST(:replaces AS text) IS NULL OR a.case_id = :replaces)"
            " ORDER BY a.approved_on DESC, a.id DESC LIMIT 1 FOR UPDATE OF a, c"
        ),
        {"p": event.patient_id, "replaces": event.replaces_case_id},
    ).first()


def _retired_by(conn: Connection, case_id: str) -> str | None:
    """The approved case whose approval this (new) case already retired, if any."""
    found: str | None = conn.execute(
        text("SELECT case_id FROM approvals WHERE drifted_by_case_id = :c LIMIT 1"),
        {"c": case_id},
    ).scalar()
    return found


def _current_plan(deps: WorkflowDeps, patient_id: str) -> str | None:
    try:
        return deps.eligibility.check(patient_id).plan_id
    except UnsupportedCoverage:
        return None


def _record_drift(
    conn: Connection, row: Any, result: DriftResult, event: EhrOrderEvent, new_case_id: str
) -> str:
    quote = f' — "{result.citation.quote}"' if result.citation else ""
    reason = f"drift: {result.reason}{quote}"
    insert_transition(
        conn,
        row.case_id,
        transition(CaseStatus.APPROVED, CaseStatus.DRIFT_DETECTED, actor="agent", reason=reason),
    )
    conn.execute(
        text("UPDATE cases SET reasons = reasons || CAST(:r AS jsonb) WHERE id = :c"),
        {"r": json.dumps([reason]), "c": row.case_id},
    )
    conn.execute(
        text("UPDATE approvals SET active = false, drifted_by_case_id = :n WHERE id = :id"),
        {"n": new_case_id, "id": row.id},
    )
    conn.execute(
        text(
            "INSERT INTO outbox (case_id, kind, recipient, drug_id, subject, body, status,"
            " generated_by) VALUES (:c, 'drift_alert', 'coordinator', :codes, :s, :b, 'draft',"
            " 'template')"
        ),
        {
            "c": row.case_id,
            "codes": ",".join(result.added) or "regimen",
            "s": "Regimen change not covered by the existing authorization",
            "b": f"{reason}. A new case was opened for the new regimen ({event.event_id}).",
        },
    )
    return reason


def check_drift(
    engine: Engine, deps: WorkflowDeps, case_id: str, event: EhrOrderEvent
) -> DriftCheck:
    new_codes = [d.hcpcs for d in event.drugs]
    with engine.begin() as conn:
        retired = _retired_by(conn, case_id)
        row = None if retired else _approval(conn, event)
        if retired:
            # A retry of this job: the drift was recorded on the first run. Don't drift again,
            # and evaluate the new regimen as normal.
            check = DriftCheck(
                retired,
                DriftResult(True, (), (), "drift already recorded for this case (retry)", None),
            )
        elif row is None:
            check = DriftCheck(
                None,
                None,
                f"replaces_case_id {event.replaces_case_id} is not an active approval"
                " for this patient"
                if event.replaces_case_id
                else None,
            )
        else:
            plan = _current_plan(deps, event.patient_id)
            if plan != row.plan_id:
                result = DriftResult(
                    True,
                    tuple(sorted(set(new_codes))),
                    (),
                    f"the patient's plan changed from {row.plan_id} to {plan} since the approval",
                    None,
                )
            else:
                result = compare_regimens(
                    row.codes,
                    new_codes,
                    deps.pa_lists.for_plan(row.plan_id),
                    event.ordered_on,
                    molecule_of=deps.catalog.molecule_by_code(),
                )
            log.info(
                "drift_checked",
                case_id=case_id,
                drift=result.drift,
                reason_code=drift_reason_code(result, plan != row.plan_id),
            )
            if result.drift:
                _record_drift(conn, row, result, event, case_id)
                check = DriftCheck(row.case_id, result)
            else:
                stop = f"covered by existing approval {row.case_id}: {result.reason}"
                check = DriftCheck(row.case_id, result, stop)
    deps.recorder.step(
        case_id,
        StepRecord(
            node="drift_check",
            inputs={"approved_case_id": check.approved_case_id, "new_codes": new_codes},
            output={
                "drift": bool(check.result and check.result.drift),
                "reason": check.stop_reason or (check.result.reason if check.result else None),
                "citation": check.result.citation.quote
                if check.result and check.result.citation
                else None,
            },
        ),
    )
    return check
