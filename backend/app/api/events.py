"""`POST /events/ehr-order`: where an EHR integration delivers treatment-plan events (FR-1)."""

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.deps import EngineDep, UserDep
from app.db.case_store import accept_event
from app.logging_setup import get_logger
from app.workflow.events import EhrOrderEvent

router = APIRouter()
log = get_logger()


class EventAccepted(BaseModel):
    case_id: str
    duplicate: bool


@router.post("/events/ehr-order", status_code=202)
def ehr_order(
    event: EhrOrderEvent, engine: EngineDep, user: UserDep, response: Response
) -> EventAccepted:
    """202 with a new case; 200 with the existing case if this event id was already received."""
    accepted = accept_event(engine, event)
    if not accepted.created:
        response.status_code = 200
    log.info("ehr_event", case_id=accepted.case_id, duplicate=not accepted.created, actor=user.id)
    return EventAccepted(case_id=accepted.case_id, duplicate=not accepted.created)
