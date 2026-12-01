"""Shared API dependencies: settings, the engine, and the acting user (design D9)."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import Engine

from app.config import CriteriaLabels, DemoUser, Settings
from app.ports.chart import ChartRepository
from app.registry.catalog import Catalog


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def get_criteria_labels(request: Request) -> CriteriaLabels:
    labels: CriteriaLabels = request.app.state.criteria_labels
    return labels


def get_catalog(request: Request) -> Catalog:
    catalog: Catalog = request.app.state.catalog
    return catalog


def get_chart(request: Request) -> ChartRepository:
    chart: ChartRepository = request.app.state.chart
    return chart


def acting_user(
    settings: Annotated[Settings, Depends(get_settings)],
    x_acting_user: Annotated[str | None, Header()] = None,
) -> DemoUser:
    """Every write names who is acting ("Acting as" picker). Missing → 401, unknown → 403.
    Production replaces this with SSO and role-based access."""
    if not x_acting_user:
        raise HTTPException(status_code=401, detail="X-Acting-User header is required")
    user = next((u for u in settings.demo_users if u.id == x_acting_user), None)
    if user is None:
        raise HTTPException(status_code=403, detail="unknown user")
    return user


SettingsDep = Annotated[Settings, Depends(get_settings)]
EngineDep = Annotated[Engine, Depends(get_engine)]
UserDep = Annotated[DemoUser, Depends(acting_user)]
CriteriaLabelsDep = Annotated[CriteriaLabels, Depends(get_criteria_labels)]
ChartDep = Annotated[ChartRepository, Depends(get_chart)]
CatalogDep = Annotated[Catalog, Depends(get_catalog)]
