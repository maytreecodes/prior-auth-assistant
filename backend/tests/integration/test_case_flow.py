"""Events → cases → jobs → worker → persisted results, against the test Postgres."""

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder, accept_event, load_case
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from tests.workflow.conftest import Harness, Verdict, order, verdicts

pytestmark = pytest.mark.integration

CASE_TABLES = (
    "outbox",
    "agent_steps",
    "criterion_results",
    "case_drugs",
    "case_transitions",
    "jobs",
    "cases",
    "ehr_events",
)
DEMO1 = {
    "II.U.1-stage": Verdict("met", [("dx-nsclc", "stage[0].summary.text")]),
    "II.U.1-drivers": Verdict(
        "met", [(m, "valueCodeableConcept.text") for m in ("egfr", "alk", "ros1", "ret")]
    ),
    "II.U.1.c": Verdict(
        "met",
        [
            ("dx-nsclc", "extension[0].valueCodeableConcept.text"),
            ("mr-pemetrexed", "medicationCodeableConcept.text"),
        ],
    ),
    "I.B": Verdict("not_met"),
}


@pytest.fixture
def engine(clean_engine: Engine) -> Iterator[Engine]:
    with clean_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(CASE_TABLES)} CASCADE"))
    yield clean_engine


def _deps(engine: Engine, script: dict[str, list[object]]) -> WorkflowDeps:
    base = Harness(FakeLlm(script)).deps()  # type: ignore[arg-type]
    return WorkflowDeps(**{**base.__dict__, "recorder": DbRecorder(engine)})


def _count(engine: Engine, table: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())  # noqa: S608


def test_same_event_twice_gives_one_case_and_one_job_g13(engine: Engine) -> None:
    event = EhrOrderEvent.model_validate(order("demo-1"))
    first = accept_event(engine, event)
    second = accept_event(engine, event)
    assert first.created is True and second.created is False
    assert first.case_id == second.case_id
    assert (_count(engine, "cases"), _count(engine, "jobs"), _count(engine, "ehr_events")) == (
        1,
        1,
        1,
    )
    assert load_case(engine, first.case_id)["status"] == "NEW"


def test_racing_duplicate_events_still_give_one_case(engine: Engine) -> None:
    event = EhrOrderEvent.model_validate(order("demo-2"))
    ids: list[str] = []
    threads = [
        threading.Thread(target=lambda: ids.append(accept_event(engine, event).case_id))
        for _ in range(5)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(ids)) == 1
    assert _count(engine, "cases") == 1


def test_worker_runs_the_job_and_persists_everything(engine: Engine) -> None:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-1")))
    deps = _deps(engine, {"criterion_eval": [verdicts(DEMO1)]})
    assert process_next_job(engine, lambda: deps) is True
    assert process_next_job(engine, lambda: deps) is False  # queue empty
    case = load_case(engine, accepted.case_id)
    assert case["status"] == "READY_FOR_REVIEW"
    assert case["used_unreviewed_criteria"] is False  # signed off by Maitri (PR #9)
    assert {d["drug_id"]: d["outcome"] for d in case["drugs"]} == {
        "carboplatin": "NO_PA_REQUIRED",
        "pemetrexed": "NO_PA_REQUIRED",
        "pembrolizumab": "READY_FOR_REVIEW",
    }
    pembro = next(d for d in case["drugs"] if d["drug_id"] == "pembrolizumab")
    assert {r["criterion_id"] for r in pembro["results"]} == {
        "II.U.1-stage",
        "II.U.1-drivers",
        "II.U.1.c",
        "I.B",
    }
    with engine.connect() as conn:
        statuses = [
            r[0] for r in conn.execute(text("SELECT to_status FROM case_transitions ORDER BY id"))
        ]
        nodes = [r[0] for r in conn.execute(text("SELECT node FROM agent_steps ORDER BY id"))]
        job = conn.execute(text("SELECT status, attempts FROM jobs")).one()
    assert statuses == ["NEW", "CHECKING", "READY_FOR_REVIEW"]
    assert "evaluate_criteria" in nodes
    assert (job.status, job.attempts) == ("done", 1)


def test_two_workers_never_take_the_same_job(engine: Engine) -> None:
    for case_id in ("demo-4", "g9-unsupported-payer", "g10-unsupported-drug"):
        accept_event(engine, EhrOrderEvent.model_validate(order(case_id)))
    processed: list[bool] = []

    def worker() -> None:
        deps = _deps(engine, {})
        while process_next_job(engine, lambda: deps):
            processed.append(True)

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(processed) == 3
    with engine.connect() as conn:
        assert [r[0] for r in conn.execute(text("SELECT attempts FROM jobs"))] == [1, 1, 1]


def test_a_job_that_keeps_failing_ends_in_human_review_not_stuck_checking(engine: Engine) -> None:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-1")))

    def broken() -> WorkflowDeps:
        raise RuntimeError("adapter exploded")

    for _ in range(3):  # settings.worker.max_attempts
        process_next_job(engine, broken)
    case = load_case(engine, accepted.case_id)
    assert case["status"] == "NEEDS_HUMAN_REVIEW"
    with engine.connect() as conn:
        job = conn.execute(text("SELECT status, attempts, last_error FROM jobs")).one()
    assert (job.status, job.attempts) == ("failed", 3)
    assert "RuntimeError" in job.last_error


def test_a_failed_attempt_is_retried(engine: Engine) -> None:
    accept_event(engine, EhrOrderEvent.model_validate(order("demo-4")))
    calls = {"n": 0}
    good = _deps(engine, {})

    def flaky() -> WorkflowDeps:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return good

    process_next_job(engine, flaky)
    process_next_job(engine, flaky)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM cases")).scalar_one() == "NO_PA_REQUIRED"


def test_agent_steps_never_store_patient_names(engine: Engine) -> None:
    accept_event(engine, EhrOrderEvent.model_validate(order("demo-1")))
    process_next_job(engine, lambda: _deps(engine, {"criterion_eval": [verdicts(DEMO1)]}))
    from app.adapters.chart.mock import MockChart
    from tests.workflow.conftest import patient

    name = MockChart().get(patient("demo-1"))["entry"][0]["resource"]["name"][0]["family"]
    with engine.connect() as conn:
        dumped = " ".join(
            str(r) for r in conn.execute(text("SELECT inputs, output FROM agent_steps"))
        )
    assert name not in dumped


def test_production_deps_only_trust_what_the_registry_sync_approved(engine: Engine) -> None:
    from app.config import load_settings
    from app.domain.criteria import InvalidCriteria
    from app.domain.pa_requirements import PaListNotActive
    from app.workflow.factory import build_deps

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO pa_requirement_sets (plan_id, file_path, file_sha256, status)"
                " VALUES ('aetna-commercial', 'aetna-commercial.yaml', :sha, 'active'),"
                " ('uhc-commercial', 'uhc-commercial.yaml', :sha, 'refused_quote_not_found')"
            ),
            {"sha": "0" * 64},
        )
    deps = build_deps(load_settings(env={"DEMO_ALLOW_UNREVIEWED_CRITERIA": "true"}), engine)
    assert deps.pa_lists.for_plan("aetna-commercial").plan == "aetna-commercial"
    with pytest.raises(PaListNotActive):
        deps.pa_lists.for_plan("uhc-commercial")
    with pytest.raises(InvalidCriteria, match="sync"):  # no active criteria_sets rows yet
        deps.criteria.load("aetna-cpb-0890", "pembrolizumab")


def test_a_job_left_running_by_a_killed_worker_is_reclaimed(engine: Engine) -> None:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-4")))
    with engine.begin() as conn:  # simulate a worker killed mid-run an hour ago
        conn.execute(
            text(
                "UPDATE jobs SET status='running', attempts=1, locked_at=now() - interval '1 hour'"
            )
        )
    assert process_next_job(engine, lambda: _deps(engine, {})) is True
    assert load_case(engine, accepted.case_id)["status"] == "NO_PA_REQUIRED"


def test_a_recently_claimed_running_job_is_not_stolen(engine: Engine) -> None:
    accept_event(engine, EhrOrderEvent.model_validate(order("demo-4")))
    with engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET status='running', attempts=1, locked_at=now()"))
    assert process_next_job(engine, lambda: _deps(engine, {})) is False


def test_final_status_and_results_are_saved_together(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.db.case_store as store

    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-1")))
    original = store._insert_drugs

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(store, "_insert_drugs", broken)
    process_next_job(engine, lambda: _deps(engine, {"criterion_eval": [verdicts(DEMO1)] * 3}))
    assert load_case(engine, accepted.case_id)["status"] == "CHECKING"  # not READY without evidence
    monkeypatch.setattr(store, "_insert_drugs", original)
    process_next_job(engine, lambda: _deps(engine, {"criterion_eval": [verdicts(DEMO1)]}))
    case = load_case(engine, accepted.case_id)
    assert case["status"] == "READY_FOR_REVIEW"
    assert case["drugs"]


def test_a_crash_mid_run_does_not_duplicate_drafts(engine: Engine) -> None:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-2")))
    script = {
        "criterion_eval": [
            verdicts(
                {
                    "II.H": Verdict(
                        "missing_evidence", [("lab-pending", "content[0].attachment.data")]
                    ),
                    "I.B": Verdict("not_met"),
                }
            )
        ],
        "doc_request": ['{"subject": "s", "body": "b"}'],
    }

    class CrashAfterDraft(DbRecorder):
        def add_outbox(self, case_id, draft):  # type: ignore[no-untyped-def]
            super().add_outbox(case_id, draft)
            raise RuntimeError("worker died after drafting")

    first = _deps(engine, script)
    crashing = WorkflowDeps(**{**first.__dict__, "recorder": CrashAfterDraft(engine)})
    process_next_job(engine, lambda: crashing)
    process_next_job(
        engine, lambda: _deps(engine, {**script, "criterion_eval": list(script["criterion_eval"])})
    )
    assert load_case(engine, accepted.case_id)["status"] == "NEEDS_DOCS"
    assert _count(engine, "outbox") == 1


def test_no_identifiers_or_names_anywhere_in_the_audit_or_job_tables(engine: Engine) -> None:
    from app.adapters.chart.mock import MockChart
    from tests.workflow.conftest import patient

    accept_event(engine, EhrOrderEvent.model_validate(order("demo-2")))
    script = {
        "criterion_eval": [
            verdicts({"II.H": Verdict("missing_evidence"), "I.B": Verdict("not_met")})
        ],
        "doc_request": ['{"subject": "s", "body": "b"}'],
    }
    process_next_job(engine, lambda: _deps(engine, script))
    family = MockChart().get(patient("demo-2"))["entry"][0]["resource"]["name"][0]["family"]
    with engine.connect() as conn:
        steps = " ".join(
            str(r) for r in conn.execute(text("SELECT inputs, output, raw_output FROM agent_steps"))
        )
        reasons = " ".join(
            str(r) for r in conn.execute(text("SELECT reason FROM case_transitions"))
        )
        errors = " ".join(str(r) for r in conn.execute(text("SELECT last_error FROM jobs")))
    for blob in (steps, reasons, errors):
        assert family not in blob
    assert "SYN-AET-0002" not in steps  # the member id is an identifier: not in the audit inputs


# ---- Task 8 AC8–AC10: chunk citations, register details and cautions reach the stored case


def test_stored_results_keep_chunk_ids_register_details_and_caution(engine: Engine) -> None:
    from tests.workflow.conftest import committed_criteria, register_row

    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-3")))
    script = {
        "criterion_eval": [
            verdicts(
                {
                    "DSC-crc": Verdict("met", [("dx-crc", "code.text")]),
                    "PPC-intolerance": Verdict("not_met"),
                    "PPC-attestation": Verdict("not_met"),
                }
            )
        ],
        "care_team_note": ['{"subject": "s", "body": "b"}'],
    }
    process_next_job(engine, lambda: _deps(engine, script))
    case = load_case(engine, accepted.case_id)
    assert case["status"] == "NOT_MET"
    bev = next(d for d in case["drugs"] if d["drug_id"] == "bevacizumab")
    stored = {r["criterion_id"]: r for r in bev["results"]}
    uhc = committed_criteria()["uhc-oncology-medication--bevacizumab"]
    caution = next(c.caution for c in uhc.all_criteria() if c.id == "PPC-intolerance")
    assert caution
    assert stored["PPC-intolerance"]["caution"] == caution
    assert stored["DSC-crc"]["caution"] is None
    policy = stored["PPC-intolerance"]["policy_citation"]
    row = register_row("uhc-oncology-medication")
    assert policy["chunk_ids"]
    assert (policy["document_id"], policy["version"], policy["url"], policy["as_of"]) == (
        row.id,
        row.version,
        row.url,
        row.retrieved,
    )


def test_production_deps_read_policy_chunks_from_the_database(engine: Engine) -> None:
    from app.adapters.rag.pg_retriever import PgPolicyRetriever
    from app.config import load_settings
    from app.workflow.factory import build_deps

    deps = build_deps(load_settings(env={}), engine)
    assert isinstance(deps.retriever, PgPolicyRetriever)


def test_worker_run_with_unreviewed_criteria_and_the_demo_switch_on_is_tagged(
    engine: Engine, tmp_path: Path
) -> None:
    from tests.workflow.conftest import unsigned_criteria_dir

    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-1")))
    harness = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1)]}),  # type: ignore[arg-type]
        demo=True,
        criteria_dir=unsigned_criteria_dir(tmp_path / "criteria"),
    )
    deps = WorkflowDeps(**{**harness.deps().__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps) is True
    case = load_case(engine, accepted.case_id)
    assert case["used_unreviewed_criteria"] is True
    pembro = next(d for d in case["drugs"] if d["drug_id"] == "pembrolizumab")
    assert pembro["unreviewed_criteria"] is True
