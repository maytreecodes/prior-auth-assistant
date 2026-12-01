"""Coordinator actions (design §12): NCCN confirmation, handoff, resubmitting a pended request,
simulated decision, sending a draft, documents received, resolving a human-review case. Every
action needs an acting user."""

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import EngineDep, UserDep
from app.db import actions
from app.domain.state_machine import CaseStatus
from app.logging_setup import get_logger

router = APIRouter()
log = get_logger()

# Free text a person must actually fill in: surrounding spaces are dropped before the length check.
TEXT_CONFIG = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NccnConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: int


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["APPROVED", "DENIED", "PENDED"]


class Resolution(BaseModel):
    model_config = TEXT_CONFIG
    to: Literal["CHECKING", "READY_FOR_REVIEW", "NOT_MET"]
    reason: str = Field(min_length=1, max_length=1000)


class Resubmission(BaseModel):
    model_config = TEXT_CONFIG
    additional_information: str = Field(min_length=1, max_length=2000)


class ActionResult(BaseModel):
    status: str
    reference: str | None = None


def _run[**P, R](
    action: str, ids: dict[str, object], fn: Callable[P, R], *args: P.args, **kwargs: P.kwargs
) -> R:
    """Turn a domain ActionError into the HTTP status it names (404 / 409 / 422), after one
    `action_refused` log line (Task 33). `ids` is the case or message the request names and the
    actor; no patient data. `action` matches the name in `human_actions`."""
    try:
        return fn(*args, **kwargs)
    except actions.ActionError as exc:
        log.warning("action_refused", action=action, reason_code=exc.reason_code, **ids)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.post("/cases/{case_id}/nccn-confirmations")
def confirm_nccn(
    case_id: str, body: NccnConfirmation, engine: EngineDep, user: UserDep
) -> ActionResult:
    _run(
        "nccn_confirmed",
        {"case_id": case_id, "actor": user.id},
        actions.confirm_nccn,
        engine,
        case_id,
        body.result_id,
        user.id,
    )
    return ActionResult(status="confirmed")


@router.post("/cases/{case_id}/approve-handoff")
def approve_handoff(
    case_id: str, engine: EngineDep, user: UserDep, request: Request
) -> ActionResult:
    state = request.app.state
    reference = _run(
        "approve_handoff",
        {"case_id": case_id, "actor": user.id},
        actions.approve_handoff,
        engine,
        case_id,
        user.id,
        state.submitter,
        state.chart,
    )
    return ActionResult(status="SUBMITTED", reference=reference)


@router.post("/cases/{case_id}/resubmit")
def resubmit(
    case_id: str, body: Resubmission, engine: EngineDep, user: UserDep, request: Request
) -> ActionResult:
    state = request.app.state
    reference = _run(
        "resubmit",
        {"case_id": case_id, "actor": user.id},
        actions.resubmit_pended,
        engine,
        case_id,
        body.additional_information,
        user.id,
        state.submitter,
        state.chart,
    )
    return ActionResult(status="SUBMITTED", reference=reference)


@router.post("/cases/{case_id}/simulate-decision")
def simulate_decision(
    case_id: str, body: Decision, engine: EngineDep, user: UserDep
) -> ActionResult:
    _run(
        "simulate_decision",
        {"case_id": case_id, "actor": user.id},
        actions.simulate_decision,
        engine,
        case_id,
        CaseStatus(body.decision),
        user.id,
    )
    return ActionResult(status=body.decision)


@router.post("/outbox/{outbox_id}/send")
def send(outbox_id: int, engine: EngineDep, user: UserDep, request: Request) -> ActionResult:
    _run(
        "send_message",
        {"message_id": outbox_id, "actor": user.id},
        actions.send_draft,
        engine,
        outbox_id,
        user.id,
        request.app.state.notifier,
    )
    return ActionResult(status="sent")


@router.post("/cases/{case_id}/docs-received")
def docs_received(case_id: str, engine: EngineDep, user: UserDep) -> ActionResult:
    _run(
        "docs_received",
        {"case_id": case_id, "actor": user.id},
        actions.docs_received,
        engine,
        case_id,
        user.id,
    )
    return ActionResult(status="CHECKING")


@router.post("/cases/{case_id}/resolve")
def resolve(case_id: str, body: Resolution, engine: EngineDep, user: UserDep) -> ActionResult:
    _run(
        "resolve_review",
        {"case_id": case_id, "actor": user.id},
        actions.resolve_review,
        engine,
        case_id,
        CaseStatus(body.to),
        body.reason,
        user.id,
    )
    return ActionResult(status=body.to)
