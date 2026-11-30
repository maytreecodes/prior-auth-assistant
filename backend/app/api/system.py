"""System endpoints: health and the dev/demo logs viewer (design §12, §14)."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.config import Settings
from app.db.session import check_db
from app.logs_reader import LogLevel, read_logs

router = APIRouter()


class Health(BaseModel):
    status: str
    db: str
    demo_allow_unreviewed_criteria: bool


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.get("/health")
def health(request: Request) -> Health:
    up = check_db(request.app.state.engine)
    return Health(
        status="ok",
        db="up" if up else "down",
        demo_allow_unreviewed_criteria=_settings(request).demo_allow_unreviewed_criteria,
    )


@router.get("/logs")
def logs(
    request: Request,
    case_id: str | None = None,
    level: LogLevel | None = None,
    since: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[dict[str, Any]]:
    settings = _settings(request)
    if not settings.expose_logs_api:
        raise HTTPException(status_code=404)
    return read_logs(settings.log_file, case_id=case_id, level=level, since=since, limit=limit)
