"""Coordinator actions (Task 10): NCCN confirmation, handoff to MockCoverMyMeds, simulated insurer
decision, sending drafts, documents received. Through the API, against the test Postgres."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from tests.integration.test_api import ME
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import Harness, Verdict, order, reviewed_criteria_copy, verdicts

pytestmark = pytest.mark.integration
OTHER = {"X-Acting-User": "sam-coordinator"}
G14 = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
DEMO2 = {
    "II.H": Verdict("missing_evidence", [("lab-pending", "content[0].attachment.data")]),
    "I.B": Verdict("not_met"),
}
DRAFT = '{"subject": "MSI result needed", "body": "Please send the MSI/MMR result."}'


def _case(
    client: TestClient,
    engine: Engine,
    tmp_path: Path,
    case: str,
    script: dict[str, list[object]],
    *,
    reviewed: bool = True,
) -> str:
    case_id: str = client.post("/events/ehr-order", json=order(case), headers=ME).json()["case_id"]
    harness = Harness(FakeLlm(script))  # type: ignore[arg-type]
    if reviewed:
        harness.reviewed_dir = reviewed_criteria_copy(tmp_path / "criteria")
    deps = WorkflowDeps(**{**harness.deps().__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps)
    return case_id


def _stand_ins(client: TestClient, case_id: str) -> list[dict[str, Any]]:
    detail = client.get(f"/cases/{case_id}").json()
    return [r for d in detail["drugs"] for r in d["results"] if r["status"] == "met_fda_stand_in"]


# ---- NCCN confirmation (FR-4a) and handoff (FR-8)


def test_handoff_is_blocked_until_the_nccn_box_is_ticked_g14(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(G14)]})
    assert client.get(f"/cases/{case_id}").json()["status"] == "READY_FOR_REVIEW"
    blocked = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert blocked.status_code == 409
    assert "NCCN" in blocked.json()["detail"]
    (stand_in,) = _stand_ins(client, case_id)
    tick = client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": stand_in["id"]}, headers=ME
    )
    assert tick.status_code == 200
    again = client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": stand_in["id"]}, headers=OTHER
    )
    assert again.status_code == 200
    (confirmed,) = _stand_ins(client, case_id)
    assert confirmed["nccn_confirmed_by"] == "maitri"  # idempotent: the first confirmation stands
    handoff = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert handoff.status_code == 200
    assert handoff.json()["reference"].startswith("CMM-")
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["status"] == "SUBMITTED"
    actions = [a["action"] for a in client.get(f"/cases/{case_id}/audit").json()["human_actions"]]
    assert actions == ["nccn_confirmed", "nccn_confirmed", "approve_handoff"]


def test_nccn_box_only_exists_on_stand_in_results(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    plain = client.get(f"/cases/{case_id}").json()["drugs"][2]["results"][0]
    r = client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": plain["id"]}, headers=ME
    )
    assert r.status_code == 409
    other_case = client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": 999999}, headers=ME
    )
    assert other_case.status_code == 404


def test_handoff_packet_holds_only_verified_facts(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    with engine.connect() as conn:
        packet = conn.execute(
            text("SELECT packet FROM submissions WHERE case_id = :c"), {"c": case_id}
        ).scalar_one()
    assert packet["plan"]["plan_id"] == "aetna-commercial"
    assert packet["diagnoses"] == [
        {"icd10": "C34.11", "display": "Malignant neoplasm of upper lobe, right bronchus or lung"}
    ]
    pembro = next(d for d in packet["drugs"] if d["hcpcs"] == "J9271")
    assert pembro["dose"] == "200 mg IV day 1 every 3 weeks"
    assert {c["criterion_id"] for c in pembro["criteria"]} == {
        "II.U.1-stage",
        "II.U.1-drivers",
        "II.U.1.c",
        "I.B",
    }
    assert all(c["verified"] for c in pembro["criteria"])
    assert packet["bundle"] == "per_drug"


def test_handoff_is_blocked_for_unreviewed_criteria_d14(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]}, reviewed=False
    )
    r = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert r.status_code == 409
    assert "unreviewed" in r.json()["detail"]


def test_handoff_from_a_case_that_is_not_ready_is_409(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-4", {})
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 409


def test_actions_need_a_known_acting_user(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert client.post(f"/cases/{case_id}/approve-handoff").status_code == 401
    assert (
        client.post(f"/cases/{case_id}/approve-handoff", headers={"X-Acting-User": "x"}).status_code
        == 403
    )


def test_a_second_handoff_is_rejected_not_resubmitted(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 409
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 1


# ---- simulated insurer decision (FR-9)


def _submitted(client: TestClient, engine: Engine, tmp_path: Path) -> str:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    return case_id


def test_approved_decision_records_the_authorization(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _submitted(client, engine, tmp_path)
    r = client.post(
        f"/cases/{case_id}/simulate-decision", json={"decision": "APPROVED"}, headers=ME
    )
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    with engine.connect() as conn:
        approval = conn.execute(
            text("SELECT codes, products, plan_id FROM approvals WHERE case_id = :c"),
            {"c": case_id},
        ).one()
    assert set(approval.codes) == {"J9045", "J9305", "J9271"}
    assert "Keytruda" in approval.products
    assert approval.plan_id == "aetna-commercial"


@pytest.mark.parametrize("decision", ["DENIED", "PENDED"])
def test_denied_or_pended_decisions(
    client: TestClient, engine: Engine, tmp_path: Path, decision: str
) -> None:
    case_id = _submitted(client, engine, tmp_path)
    r = client.post(f"/cases/{case_id}/simulate-decision", json={"decision": decision}, headers=ME)
    assert r.json()["status"] == decision
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM approvals")).scalar_one() == 0


def test_a_pended_case_can_be_resubmitted_by_a_person(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _submitted(client, engine, tmp_path)
    client.post(f"/cases/{case_id}/simulate-decision", json={"decision": "PENDED"}, headers=ME)
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    assert client.get(f"/cases/{case_id}").json()["status"] == "SUBMITTED"


def test_decision_only_from_submitted_and_only_known_values(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert (
        client.post(
            f"/cases/{case_id}/simulate-decision", json={"decision": "APPROVED"}, headers=ME
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/cases/{case_id}/simulate-decision", json={"decision": "MAYBE"}, headers=ME
        ).status_code
        == 422
    )


# ---- outbox (FR-10, FR-11) and documents received


def test_sending_a_draft_goes_through_the_notifier_once(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-2",
        {"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]},
    )
    (draft,) = client.get(f"/cases/{case_id}/outbox").json()
    sent = client.post(f"/outbox/{draft['id']}/send", headers=ME)
    assert sent.status_code == 200
    (row,) = client.get(f"/cases/{case_id}/outbox").json()
    assert (row["status"], row["sent_by"]) == ("sent", "maitri")
    assert client.post(f"/outbox/{draft['id']}/send", headers=ME).status_code == 409
    assert client.post("/outbox/999999/send", headers=ME).status_code == 404


def test_documents_received_rechecks_the_case(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-2",
        {"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]},
    )
    assert client.get(f"/cases/{case_id}").json()["status"] == "NEEDS_DOCS"
    r = client.post(f"/cases/{case_id}/docs-received", headers=ME)
    assert r.status_code == 200
    assert client.get(f"/cases/{case_id}").json()["status"] == "CHECKING"
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM jobs WHERE status = 'queued'")).scalar_one()
            == 1
        )
    assert client.post(f"/cases/{case_id}/docs-received", headers=ME).status_code == 409


def test_a_human_review_case_can_be_resolved_by_a_person(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g9-unsupported-payer", {})
    assert client.get(f"/cases/{case_id}").json()["status"] == "NEEDS_HUMAN_REVIEW"
    r = client.post(
        f"/cases/{case_id}/resolve",
        json={"to": "NOT_MET", "reason": "Cigna is out of network"},
        headers=ME,
    )
    assert r.status_code == 200
    assert client.get(f"/cases/{case_id}").json()["status"] == "NOT_MET"
    assert (
        client.post(
            f"/cases/{case_id}/resolve", json={"to": "SUBMITTED", "reason": "x"}, headers=ME
        ).status_code
        == 422
    )


def test_a_resolved_case_with_unverified_results_cannot_be_handed_off(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g9-unsupported-payer", {})
    client.post(
        f"/cases/{case_id}/resolve",
        json={"to": "READY_FOR_REVIEW", "reason": "override"},
        headers=ME,
    )
    r = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert r.status_code == 409
    assert "verified" in r.json()["detail"]


def test_a_case_with_an_unknown_criterion_cannot_be_handed_off_after_override(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    spec = {**DEMO1, "II.U.1-drivers": Verdict("unknown")}
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(spec)]})
    assert client.get(f"/cases/{case_id}").json()["status"] == "NEEDS_HUMAN_REVIEW"
    client.post(
        f"/cases/{case_id}/resolve", json={"to": "READY_FOR_REVIEW", "reason": "x"}, headers=ME
    )
    r = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert r.status_code == 409
    assert "II.U.1-drivers" in r.json()["detail"]


def test_packet_diagnoses_are_only_the_ones_the_evidence_cites(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT packet, submitted_by FROM submissions")).one()
    assert [d["icd10"] for d in row.packet["diagnoses"]] == ["C34.11"]
    assert row.submitted_by == "maitri"
    actor = client.get(f"/cases/{case_id}/audit").json()["transitions"][-1]["actor"]
    assert actor == "maitri"


def test_nccn_confirmation_records_who_and_when(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(G14)]})
    (stand_in,) = _stand_ins(client, case_id)
    client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": stand_in["id"]}, headers=ME
    )
    (confirmed,) = _stand_ins(client, case_id)
    assert confirmed["nccn_confirmed_by"] == "maitri" and confirmed["nccn_confirmed_at"]


def test_docs_received_rerun_settles_the_case_and_needs_fresh_nccn_boxes(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-2",
        {"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]},
    )
    client.post(f"/cases/{case_id}/docs-received", headers=ME)
    harness = Harness(FakeLlm({"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]}))  # type: ignore[arg-type]
    harness.reviewed_dir = reviewed_criteria_copy(tmp_path / "criteria2")
    deps = WorkflowDeps(**{**harness.deps().__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps)
    assert client.get(f"/cases/{case_id}").json()["status"] == "NEEDS_DOCS"
    assert len(client.get(f"/cases/{case_id}/outbox").json()) == 1  # re-drafted, not duplicated


def test_two_simultaneous_approvals_submit_once(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    import threading

    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    codes: list[int] = []
    threads = [
        threading.Thread(
            target=lambda: codes.append(
                client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code
            )
        )
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409, 409, 409]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 1


def test_a_draft_can_only_be_sent_while_its_case_still_needs_it(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-2",
        {"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]},
    )
    (draft,) = client.get(f"/cases/{case_id}/outbox").json()
    client.post(f"/cases/{case_id}/docs-received", headers=ME)  # case moved on to CHECKING
    r = client.post(f"/outbox/{draft['id']}/send", headers=ME)
    assert r.status_code == 409
