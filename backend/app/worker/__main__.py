"""Run the worker: `uv run python -m app.worker` (from backend/). Polls the jobs table."""

import time

from app.config import load_settings
from app.db.session import make_engine
from app.logging_setup import configure_logging, get_logger, log_recorded_llm_mode
from app.worker.loop import process_next_job
from app.workflow.factory import build_deps


def main() -> None:
    settings = load_settings()
    configure_logging(settings.log_file)
    engine = make_engine(settings.database_url)
    log = get_logger()
    log.info(
        "worker_started", demo_allow_unreviewed_criteria=settings.demo_allow_unreviewed_criteria
    )
    log_recorded_llm_mode(settings.llm.recorded_responses)
    while True:
        # Deps are rebuilt per job so a registry re-sync (new approvals) takes effect at once.
        if not process_next_job(engine, lambda: build_deps(settings, engine)):
            time.sleep(settings.worker.poll_seconds)


if __name__ == "__main__":
    main()
