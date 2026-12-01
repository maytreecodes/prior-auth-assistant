from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.adapters.chart.mock import MockChart
from app.adapters.mocks import MockCoverMyMeds, MockNotifier
from app.api import actions, cases, events, registry, simulation, system
from app.config import Settings, load_criteria_labels, load_settings
from app.db.session import make_engine
from app.logging_setup import configure_logging, get_logger, log_recorded_llm_mode
from app.registry.catalog import load_catalog


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_file)
        get_logger().info(
            "api_started",
            demo_allow_unreviewed_criteria=settings.demo_allow_unreviewed_criteria,
            auto_submit=settings.auto_submit,
        )
        log_recorded_llm_mode(settings.llm.recorded_responses)
        yield
        app.state.engine.dispose()

    app = FastAPI(title="Prior-auth assistant (prototype)", lifespan=lifespan)
    app.state.settings = settings
    app.state.criteria_labels = load_criteria_labels(settings.criteria_labels_file)
    app.state.engine = make_engine(settings.database_url)
    app.state.catalog = load_catalog()  # a bad config/payers.yaml stops the API at startup
    # Ports for the coordinator actions: swap these for real adapters in production.
    app.state.submitter = MockCoverMyMeds()
    app.state.notifier = MockNotifier()
    app.state.chart = MockChart()
    for module in (system, events, cases, actions, simulation, registry):
        app.include_router(module.router)
    return app


def __getattr__(name: str) -> FastAPI:
    """`uvicorn app.main:app` builds the app on first access, so importing this module
    (as the tests do) never reads the developer's `.env` or settings file."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
