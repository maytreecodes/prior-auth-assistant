"""Work queue, case detail, audit trail and outbox (design §12, PRD §8)."""

from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import EngineDep
from app.db.case_store import case_exists, list_cases, load_audit, load_case, load_outbox
from app.domain.state_machine import CaseStatus

router = APIRouter()

# PRD FR-12: insurers apply their rules "in applicable plan designs"; the benefit document wins.
PLAN_NOTE = "Based on standard plan rules; confirm against the member's benefit document."


def _require(engine: EngineDep, case_id: str) -> None:
    if not case_exists(engine, case_id):
        raise HTTPException(status_code=404, detail="case not found")


@router.get("/cases")
def queue(engine: EngineDep, status: CaseStatus | None = None) -> list[dict[str, Any]]:
    return list_cases(engine, status.value if status else None)


@router.get("/cases/{case_id}")
def case_detail(case_id: str, engine: EngineDep) -> dict[str, Any]:
    _require(engine, case_id)
    return {**load_case(engine, case_id), "plan_note": PLAN_NOTE}


@router.get("/cases/{case_id}/audit")
def audit(case_id: str, engine: EngineDep) -> dict[str, list[dict[str, Any]]]:
    _require(engine, case_id)
    return load_audit(engine, case_id)


@router.get("/cases/{case_id}/outbox")
def outbox(case_id: str, engine: EngineDep) -> list[dict[str, Any]]:
    _require(engine, case_id)
    return load_outbox(engine, case_id)
