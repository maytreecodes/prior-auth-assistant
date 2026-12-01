"""Task 26: the forced Unknown is what is saved and shown; the Observation references stay in the
audit trail, not on the drug card or the case header. Worker → Postgres, scripted FakeLlm."""

import json

import pytest
from sqlalchemy import Engine

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder, accept_event, load_audit, load_case
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from tests.workflow.conftest import Harness, Verdict, order, patient, verdicts
from tests.workflow.test_workflow import DEMO1_MET, DRIVERS

pytestmark = pytest.mark.integration

G8 = "g8-conflicting-egfr"
G8_SPEC = {
    **DEMO1_MET,
    "II.U.1-drivers": Verdict("met", [("egfr-tissue", "valueCodeableConcept.text"), *DRIVERS[1:]]),
}


def _run_g8(engine: Engine) -> str:
    accepted = accept_event(engine, EhrOrderEvent.model_validate(order(G8)))
    base = Harness(FakeLlm({"criterion_eval": [verdicts(G8_SPEC)]})).deps()  # type: ignore[arg-type, list-item]
    deps = WorkflowDeps(**{**base.__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps) is True
    return accepted.case_id


def _keytruda(case: dict) -> dict:  # type: ignore[type-arg]
    return next(d for d in case["drugs"] if d["drug_id"] == "pembrolizumab")


def test_saved_result_is_the_forced_unknown_with_the_conflict_note(engine: Engine) -> None:
    case_id = _run_g8(engine)
    case = load_case(engine, case_id)
    assert case["status"] == "NEEDS_HUMAN_REVIEW"
    keytruda = _keytruda(case)
    assert keytruda["outcome"] == "NEEDS_HUMAN_REVIEW"
    drivers = next(r for r in keytruda["results"] if r["criterion_id"] == "II.U.1-drivers")
    assert drivers["status"] == "unknown"
    assert drivers["verified"] is False
    assert drivers["verification_note"] == "conflicting EGFR results in the chart"
    assert drivers["reasons"] == "scripted met"  # the model's claim is kept for a person to see
    others = {r["criterion_id"]: r["status"] for r in keytruda["results"]}
    assert others["II.U.1-stage"] == "met" and others["II.U.1.c"] == "met"


def test_saved_drug_notes_and_case_reasons_have_no_observation_ids(engine: Engine) -> None:
    case_id = _run_g8(engine)
    case = load_case(engine, case_id)
    keytruda = _keytruda(case)
    notes = keytruda["notes"]
    reasons = case["reasons"]
    assert "the chart has results for EGFR that disagree" in notes
    assert "Keytruda: the chart has results for EGFR that disagree" in reasons
    for text in [*notes, *reasons]:
        assert "Observation/" not in text, text


def test_audit_trail_keeps_both_conflicting_observation_references(engine: Engine) -> None:
    case_id = _run_g8(engine)
    audit = json.dumps(load_audit(engine, case_id), default=str)
    pid = patient(G8)
    assert f"Observation/{pid}-egfr-tissue" in audit
    assert f"Observation/{pid}-egfr-liquid" in audit
