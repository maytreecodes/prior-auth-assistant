"""Wire the real workflow dependencies (design §5). Runtime trusts only what the registry sync
approved: criteria files whose hash matches an active `criteria_sets` row, and PA lists whose
`pa_requirement_sets` status is `active`. Everything else routes to human review."""

from sqlalchemy import Engine, text

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.criteria.file_store import FileCriteriaStore
from app.adapters.llm.factory import build_chain, build_fast_chain
from app.adapters.llm.recorded import MockRecordedLlm
from app.adapters.pa_requirements import FilePaRequirements
from app.adapters.rag.pg_retriever import PgPolicyRetriever
from app.config import REPO_ROOT, Settings
from app.db.case_store import DbRecorder
from app.registry.catalog import load_catalog
from app.workflow.deps import WorkflowDeps


def _approved(engine: Engine) -> tuple[dict[str, str], set[str]]:
    with engine.connect() as conn:
        hashes = {
            r.id: r.file_sha256
            for r in conn.execute(text("SELECT id, file_sha256 FROM criteria_sets WHERE active"))
        }
        plans = {
            r.plan_id
            for r in conn.execute(
                text("SELECT plan_id FROM pa_requirement_sets WHERE status = 'active'")
            )
        }
    return hashes, plans


def build_deps(settings: Settings, engine: Engine) -> WorkflowDeps:
    hashes, plans = _approved(engine)
    chart = MockChart()
    recorded = settings.llm.recorded_responses
    # Recorded mode (the smoke test) replays one answer per call, so it runs without the cascade.
    cascade = settings.llm.cascade.enabled and not recorded
    return WorkflowDeps(
        settings=settings,
        catalog=load_catalog(),
        chart=chart,
        eligibility=MockEligibility(chart),
        pa_lists=FilePaRequirements(active_plans=plans),
        criteria=FileCriteriaStore(
            REPO_ROOT / "data" / "criteria",
            demo_allow_unreviewed=settings.demo_allow_unreviewed_criteria,
            approved_hashes=hashes,
        ),
        llm_backend=MockRecordedLlm.from_file(recorded) if recorded else build_chain(settings),
        recorder=DbRecorder(engine),
        # Reads chunks only; the workflow never searches, so no embedding model is loaded.
        retriever=PgPolicyRetriever(engine, None, min_similarity=settings.retrieval.min_similarity),
        fast_llm_backend=build_fast_chain(settings) if cascade else None,
    )
