"""Task 29: the saved G03 result for a missing prescriber attestation is "missing evidence" with
its note, and the case stays NOT_MET. Worker → Postgres, scripted FakeLlm, synthetic patient."""

import pytest
from sqlalchemy import Engine

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder, accept_event, load_case
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from tests.workflow.conftest import Harness, Verdict, order, verdicts

pytestmark = pytest.mark.integration

DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
G03_SPEC = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'


def _run_g03(engine: Engine) -> str:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order("demo-3")))
    script = {"criterion_eval": [verdicts(G03_SPEC)], "care_team_note": [NOTE]}
    base = Harness(FakeLlm(script)).deps()  # type: ignore[arg-type]
    deps = WorkflowDeps(**{**base.__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps) is True
    return accepted.case_id


def _bev(case: dict) -> dict:  # type: ignore[type-arg]
    return next(d for d in case["drugs"] if d["drug_id"] == "bevacizumab")


def test_ac1_saved_attestation_result_is_missing_evidence_with_the_note(engine: Engine) -> None:
    case = load_case(engine, _run_g03(engine))
    attest = next(r for r in _bev(case)["results"] if r["criterion_id"] == "PPC-attestation")
    assert attest["status"] == "missing_evidence"
    assert attest["verification_note"] == "no prescriber attestation found in the chart"
    assert attest["chart_citations"] == []


def test_ac4_saved_g03_case_and_drug_stay_not_met(engine: Engine) -> None:
    case = load_case(engine, _run_g03(engine))
    assert case["status"] == "NOT_MET"
    bev = _bev(case)
    assert bev["outcome"] == "NOT_MET"
    statuses = {r["criterion_id"]: r["status"] for r in bev["results"]}
    assert statuses["PPC-intolerance"] == "not_met"
