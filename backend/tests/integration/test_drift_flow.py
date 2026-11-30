"""Seeded approvals and regimen-change events end to end (demo case 5, golden G6)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder, load_case
from app.db.seeds import load_seed_approvals
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from tests.integration.test_api import ME
from tests.workflow.conftest import Harness, Verdict, patient, reviewed_criteria_copy, verdicts

pytestmark = pytest.mark.integration
CRC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}


def _work(engine: Engine, tmp_path: Path, script: dict[str, list[object]]) -> None:
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    h.reviewed_dir = reviewed_criteria_copy(tmp_path / "criteria")
    deps = WorkflowDeps(**{**h.deps().__dict__, "recorder": DbRecorder(engine)})
    while process_next_job(engine, lambda: deps):
        pass


def _seeded(engine: Engine) -> dict[str, str]:
    seeded = load_seed_approvals(engine)
    assert set(seeded) == {"demo-5", "g6-keytruda-to-qlex"}
    return seeded


def test_seed_loading_is_idempotent(engine: Engine) -> None:
    first = _seeded(engine)
    second = load_seed_approvals(engine)
    assert first == second
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM approvals")).scalar_one() == 2
        statuses = {r[0] for r in conn.execute(text("SELECT status FROM cases"))}
    assert statuses == {"APPROVED"}


def test_demo_5_regimen_change_detects_drift_and_opens_a_new_case(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["demo-5"]
    r = client.post(
        "/simulation/regimen-change",
        json={"case_id": approved_case, "preset": "demo-5"},
        headers=ME,
    )
    assert r.status_code == 202
    new_case = r.json()["case_id"]
    assert new_case != approved_case
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    old = load_case(engine, approved_case)
    assert old["status"] == "DRIFT_DETECTED"
    assert any("will require new authorization" in reason for reason in old["reasons"])
    alerts = client.get(f"/cases/{approved_case}/outbox").json()
    assert [(a["kind"], a["recipient"]) for a in alerts] == [("drift_alert", "coordinator")]
    assert "J9206" in alerts[0]["body"]
    fresh = load_case(engine, new_case)
    assert fresh["status"] == "READY_FOR_REVIEW"  # the new regimen is evaluated as its own case
    assert {d["hcpcs"] for d in fresh["drugs"]} == {"J9206", "J0640", "J9190", "Q5107"}


def test_g6_keytruda_to_qlex_is_drift_at_aetna(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["g6-keytruda-to-qlex"]
    client.post(
        "/simulation/regimen-change",
        json={"case_id": approved_case, "preset": "g6-keytruda-to-qlex"},
        headers=ME,
    )
    drivers = [(m, "valueCodeableConcept.text") for m in ("egfr", "alk", "ros1", "ret")]
    spec = {
        "II.U.1-stage": Verdict("met", [("dx-nsclc", "stage[0].summary.text")]),
        "II.U.1-drivers": Verdict("met", drivers),
        "II.U.1.c": Verdict(
            "met",
            [
                ("dx-nsclc", "extension[0].valueCodeableConcept.text"),
                ("mr-pemetrexed", "medicationCodeableConcept.text"),
            ],
        ),
        "I.B": Verdict("not_met"),
    }
    new_case = client.get("/cases").json()[0]["id"]
    _work(engine, tmp_path, {"criterion_eval": [verdicts(spec)]})
    assert load_case(engine, approved_case)["status"] == "DRIFT_DETECTED"
    fresh = load_case(engine, new_case)
    assert fresh["status"] == "READY_FOR_REVIEW"  # criteria still met; a new request for J9277
    assert "J9277" in {d["hcpcs"] for d in fresh["drugs"]}
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT active FROM approvals WHERE case_id = :c"), {"c": approved_case}
            ).scalar_one()
            is False
        )


def test_unchanged_regimen_keeps_the_approval(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["demo-5"]
    body = {"case_id": approved_case, "hcpcs": ["J9263", "J0640", "J9190", "Q5107"]}
    new_case = client.post("/simulation/regimen-change", json=body, headers=ME).json()["case_id"]
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    assert load_case(engine, approved_case)["status"] == "APPROVED"
    assert client.get(f"/cases/{approved_case}/outbox").json() == []
    fresh = load_case(engine, new_case)
    # Never a second hand-off-able request for a regimen that is already approved (Proposal).
    assert fresh["status"] == "NEEDS_HUMAN_REVIEW"
    assert any(approved_case in r and "covered" in r for r in fresh["reasons"])


def test_regimen_change_without_an_approval_is_just_a_new_order(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    from tests.workflow.conftest import order

    event = {**order("g14-uhc-mvasi"), "event_id": "rc-1", "kind": "regimen_change"}
    case_id = client.post("/events/ehr-order", json=event, headers=ME).json()["case_id"]
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    assert load_case(engine, case_id)["status"] == "READY_FOR_REVIEW"


def test_regimen_change_only_from_an_approved_case(client: TestClient, engine: Engine) -> None:
    from tests.workflow.conftest import order

    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    r = client.post(
        "/simulation/regimen-change", json={"case_id": case_id, "preset": "demo-5"}, headers=ME
    )
    assert r.status_code == 409
    assert (
        client.post(
            "/simulation/regimen-change", json={"case_id": "nope", "preset": "demo-5"}, headers=ME
        ).status_code
        == 404
    )


def test_seeded_approvals_belong_to_the_right_patients(engine: Engine) -> None:
    seeded = _seeded(engine)
    assert load_case(engine, seeded["demo-5"])["patient_id"] == patient("demo-5")


def test_a_regimen_change_without_replaces_finds_the_patients_approval(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["demo-5"]
    event = {
        "event_id": "ehr-rc-1",
        "kind": "regimen_change",
        "patient_id": patient("demo-5"),
        "ordered_on": "2026-11-29",
        "drugs": [{"hcpcs": c} for c in ("J9206", "J0640", "J9190", "Q5107")],
    }
    client.post("/events/ehr-order", json=event, headers=ME)
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    assert load_case(engine, approved_case)["status"] == "DRIFT_DETECTED"


def test_replaces_pointing_at_another_patients_case_goes_to_review(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    seeded = _seeded(engine)
    event = {
        "event_id": "ehr-rc-2",
        "kind": "regimen_change",
        "patient_id": patient("demo-5"),
        "ordered_on": "2026-11-29",
        "drugs": [{"hcpcs": "J9206"}],
        "replaces_case_id": seeded["g6-keytruda-to-qlex"],
    }
    case_id = client.post("/events/ehr-order", json=event, headers=ME).json()["case_id"]
    _work(engine, tmp_path, {})
    case = load_case(engine, case_id)
    assert case["status"] == "NEEDS_HUMAN_REVIEW"
    assert any("replaces" in r for r in case["reasons"])
    assert load_case(engine, seeded["g6-keytruda-to-qlex"])["status"] == "APPROVED"


def test_a_plan_change_since_the_approval_is_drift(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["demo-5"]
    with engine.begin() as conn:  # the approval was under another plan than today's coverage
        conn.execute(
            text("UPDATE approvals SET plan_id = 'aetna-commercial' WHERE case_id = :c"),
            {"c": approved_case},
        )
    body = {"case_id": approved_case, "hcpcs": ["J9263", "J0640", "J9190", "Q5107"]}
    client.post("/simulation/regimen-change", json=body, headers=ME)
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    old = load_case(engine, approved_case)
    assert old["status"] == "DRIFT_DETECTED"
    assert any("plan" in r for r in old["reasons"])


def test_the_drift_check_is_in_the_audit_trail(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    approved_case = _seeded(engine)["demo-5"]
    new_case = client.post(
        "/simulation/regimen-change",
        json={"case_id": approved_case, "preset": "demo-5"},
        headers=ME,
    ).json()["case_id"]
    _work(engine, tmp_path, {"criterion_eval": [verdicts(CRC)]})
    (step,) = [
        s
        for s in client.get(f"/cases/{new_case}/audit").json()["steps"]
        if s["node"] == "drift_check"
    ]
    assert step["inputs"]["approved_case_id"] == approved_case
    assert step["output"]["drift"] is True
    assert "will require new authorization" in step["output"]["citation"]


def test_a_preset_only_applies_to_its_own_scenario(client: TestClient, engine: Engine) -> None:
    seeded = _seeded(engine)
    r = client.post(
        "/simulation/regimen-change",
        json={"case_id": seeded["demo-5"], "preset": "g6-keytruda-to-qlex"},
        headers=ME,
    )
    assert r.status_code == 422


def test_seeded_drugs_say_whether_they_need_pa_per_the_plan(engine: Engine) -> None:
    seeded = _seeded(engine)
    drugs = {
        d["hcpcs"]: d["pa_required"]
        for d in load_case(engine, seeded["g6-keytruda-to-qlex"])["drugs"]
    }
    assert drugs == {"J9045": False, "J9305": False, "J9271": True}
