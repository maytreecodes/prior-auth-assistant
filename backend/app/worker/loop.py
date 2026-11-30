"""The worker: claim one queued job (Postgres `FOR UPDATE SKIP LOCKED`, design D8), run the case
workflow, save the result. A failing job is retried up to `worker.max_attempts`, then the case is
moved to NEEDS_HUMAN_REVIEW so it never stays stuck in CHECKING."""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine, text

from app.config import load_settings
from app.db.case_store import DbRecorder, close_case, load_event, save_run
from app.domain.state_machine import CaseStatus, transition
from app.logging_setup import get_logger
from app.workflow.deps import WorkflowDeps
from app.workflow.drift_check import check_drift
from app.workflow.graph import run_case

log = get_logger()

# A queued job, or a running one whose worker died (locked longer than `stale_after_seconds`).
_CLAIM = text(
    """
    UPDATE jobs SET status = 'running', locked_at = now(), attempts = attempts + 1
    WHERE id = (
        SELECT id FROM jobs
        WHERE status = 'queued'
           OR (status = 'running' AND locked_at < now() - make_interval(secs => :stale))
        ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1
    )
    RETURNING id, case_id, attempts
    """
)


@dataclass(frozen=True)
class Claimed:
    job_id: int
    case_id: str
    attempts: int


def claim_job(engine: Engine, stale_after_seconds: float) -> Claimed | None:
    with engine.begin() as conn:
        row = conn.execute(_CLAIM, {"stale": stale_after_seconds}).first()
    return Claimed(row.id, row.case_id, row.attempts) if row else None


def _status(engine: Engine, case_id: str) -> CaseStatus:
    with engine.connect() as conn:
        return CaseStatus(
            conn.execute(
                text("SELECT status FROM cases WHERE id = :id"), {"id": case_id}
            ).scalar_one()
        )


def _fail(engine: Engine, job: Claimed, error: str, max_attempts: int) -> None:
    final = job.attempts >= max_attempts
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET status = :s, last_error = :e, locked_at = NULL WHERE id = :id"),
            {"s": "failed" if final else "queued", "e": error[:2000], "id": job.job_id},
        )
    log.error("job_failed", case_id=job.case_id, attempts=job.attempts, final=final)
    if not final:
        return
    current = _status(engine, job.case_id)
    recorder = DbRecorder(engine)
    if current == CaseStatus.NEW:
        recorder.transition(
            job.case_id, transition(current, CaseStatus.CHECKING, actor="agent", reason="worker")
        )
        current = CaseStatus.CHECKING
    if current == CaseStatus.CHECKING:
        recorder.transition(
            job.case_id,
            transition(
                current,
                CaseStatus.NEEDS_HUMAN_REVIEW,
                actor="agent",
                reason=f"workflow failed {job.attempts} times: {error[:200]}",
            ),
        )


def process_next_job(engine: Engine, deps_factory: Callable[[], WorkflowDeps]) -> bool:
    """Process one job. Returns False when the queue is empty."""
    worker = load_settings().worker
    job = claim_job(engine, worker.stale_after_seconds)
    if job is None:
        return False
    max_attempts = worker.max_attempts
    try:
        deps = deps_factory()
        current = _status(engine, job.case_id)  # CHECKING if a previous attempt crashed mid-run
        event = load_event(engine, job.case_id)
        check = (
            check_drift(engine, deps, job.case_id, event)  # idempotent: drifts an approval once
            if event.kind == "regimen_change"
            else None
        )
        if check is not None and check.stop_reason:
            close_case(engine, job.case_id, current, check.stop_reason)
        else:
            save_run(engine, run_case(deps, job.case_id, event, current))
    except KeyboardInterrupt:  # stopping the worker mid-job: put the job back, then stop
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE jobs SET status = 'queued', locked_at = NULL WHERE id = :id"),
                {"id": job.job_id},
            )
        raise
    except Exception as exc:  # noqa: BLE001 — a job must never crash the worker
        # Only the exception type goes to the job table and logs: messages can quote chart text.
        _fail(engine, job, type(exc).__name__, max_attempts)
        return True
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET status = 'done', locked_at = NULL WHERE id = :id"),
            {"id": job.job_id},
        )
    log.info("job_done", case_id=job.case_id)
    return True
