"""Wire the real workflow dependencies (design §5). Runtime trusts only what the registry sync
approved: criteria files whose hash matches an active `criteria_sets` row, and PA lists whose
`pa_requirement_sets` status is `active`. Everything else routes to human review."""

from sqlalchemy import Engine

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.criteria.file_store import FileCriteriaStore
from app.adapters.llm.factory import build_chain, build_fast_chain
from app.adapters.llm.recorded import MockRecordedLlm
from app.adapters.pa_requirements import FilePaRequirements
from app.adapters.rag.pg_retriever import PgPolicyRetriever
from app.config import CRITERIA_DIR, Settings
from app.db.case_store import DbRecorder
from app.db.registry_state import active_criteria_and_plans
from app.registry.catalog import load_catalog
from app.workflow.deps import WorkflowDeps


def build_deps(settings: Settings, engine: Engine) -> WorkflowDeps:
    hashes, plans = active_criteria_and_plans(engine)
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
            CRITERIA_DIR,
            demo_allow_unreviewed=settings.demo_allow_unreviewed_criteria,
            approved_hashes=hashes,
        ),
        llm_backend=MockRecordedLlm.from_file(recorded) if recorded else build_chain(settings),
        recorder=DbRecorder(engine),
        # Reads chunks only; the workflow never searches, so no embedding model is loaded.
        retriever=PgPolicyRetriever(engine, None, min_similarity=settings.retrieval.min_similarity),
        fast_llm_backend=build_fast_chain(settings) if cascade else None,
    )
