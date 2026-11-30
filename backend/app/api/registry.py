"""Coverage registry and demo users (design §11, §12, D9)."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import EngineDep, SettingsDep
from app.config import DemoUser
from app.db.case_store import coverage_matrix

router = APIRouter()


@router.get("/registry/coverage")
def coverage(engine: EngineDep) -> list[dict[str, Any]]:
    """Payer × plan × drug → policy, version, retrieved date and the criteria review state."""
    return coverage_matrix(engine)


@router.get("/users")
def users(settings: SettingsDep) -> list[DemoUser]:
    return list(settings.demo_users)
