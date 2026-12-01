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

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine

from app.db.approvals import active_approval, record_drift, retired_by
from app.domain.drift import DriftResult, compare_regimens, drift_reason_code, plan_drift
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


def _current_plan(deps: WorkflowDeps, patient_id: str) -> str | None:
    try:
        return deps.eligibility.check(patient_id).plan_id
    except UnsupportedCoverage:
        return None


def _record_drift(
    conn: Connection, row: Any, result: DriftResult, event: EhrOrderEvent, new_case_id: str
) -> None:
    quote = f' — "{result.citation.quote}"' if result.citation else ""
    reason = f"drift: {result.reason}{quote}"
    body = f"{reason}. A new case was opened for the new regimen ({event.event_id})."
    record_drift(conn, row, reason, list(result.added), new_case_id, body)


def check_drift(
    engine: Engine, deps: WorkflowDeps, case_id: str, event: EhrOrderEvent
) -> DriftCheck:
    new_codes = [d.hcpcs for d in event.drugs]
    with engine.begin() as conn:
        retired = retired_by(conn, case_id)
        row = None if retired else active_approval(conn, event.patient_id, event.replaces_case_id)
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
            result = plan_drift(row.plan_id, plan, new_codes) or compare_regimens(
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
