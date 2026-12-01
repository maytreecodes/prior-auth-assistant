"""Task 33 AC3 and AC4: every refused coordinator action writes one `action_refused` WARNING, and
every drift check writes one `drift_checked` INFO line. Neither carries patient data.

Through the API and the worker, against the test Postgres, with FakeLlm. Log lines are captured
with structlog's `capture_logs` (before redaction runs, so the PHI check is strict).
"""

import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from structlog.testing import capture_logs

from app.adapters.chart.mock import MockChart
from app.adapters.llm.fake import FakeLlm
from app.db import actions
from app.db.case_store import DbRecorder
from app.db.seeds import load_seed_approvals
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from tests.integration.test_actions import DEMO2, DRAFT, _case, _stand_ins
from tests.integration.test_api import ME
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import INDEX, Harness, Verdict, verdicts

pytestmark = pytest.mark.integration

ACTOR = ME["X-Acting-User"]
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
MISSING_CASE = "00000000-0000-4000-8000-000000000033"
MISSING_MESSAGE = 999_999_033
MORE = {"additional_information": "Attached the pathology addendum the insurer asked for."}
CRC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
G14 = CRC
# Approved demo-5 regimen: FOLFOX + Mvasi.
DEMO5_APPROVED = ["J9263", "J0640", "J9190", "Q5107"]


# ---- the synthetic patients' identifiers: none may appear in any log line


def _synthetic_identifiers() -> set[str]:
    chart = MockChart()
    found: set[str] = set()
    for entry in INDEX.values():
        pid = entry["patient_id"]
        found.add(pid)
        bundle = chart.get(pid)
        for e in bundle["entry"]:
            r = e["resource"]
            if r["resourceType"] == "Patient":
                for name in r.get("name", []):
                    found.add(name["family"])
                    found.update(name.get("given", []))
            if r["resourceType"] == "Coverage" and r.get("subscriberId"):
                found.add(r["subscriberId"])  # the member ID eligibility reports
    found.discard("")
    return found


IDENTIFIERS = _synthetic_identifiers()


def _assert_no_patient_data(line: dict[str, Any]) -> None:
    raw = json.dumps(line, default=str)
    leaked = sorted(i for i in IDENTIFIERS if i in raw)
    assert leaked == [], f"patient identifiers in a log line: {leaked}"
    for key in ("patient_id", "member_id", "name", "patient", "subscriber_id"):
        assert key not in line, key


def test_the_identifier_list_holds_ids_member_ids_and_names() -> None:
    assert INDEX["demo-1"]["patient_id"] in IDENTIFIERS
    assert "SYN-AET-0001" in IDENTIFIERS
    assert "Turner526" in IDENTIFIERS and "Gabriel934" in IDENTIFIERS


# ---- helpers


@contextmanager
def _captured() -> Iterator[list[dict[str, Any]]]:
    with capture_logs() as logs:
        yield logs


def _refused(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in logs if e.get("event") == "action_refused"]


def _one_refusal(logs: list[dict[str, Any]], action: str) -> dict[str, Any]:
    lines = _refused(logs)
    assert len(lines) == 1, f"expected one action_refused line, got {lines}"
    (line,) = lines
    assert line["log_level"] == "warning"
    assert line["action"] == action
    assert SNAKE.match(str(line["reason_code"])), line["reason_code"]
    assert line["actor"] == ACTOR
    _assert_no_patient_data(line)
    return line


def _refuse(
    client: TestClient, call: Callable[[], Any], action: str, status: int
) -> dict[str, Any]:
    with _captured() as logs:
        response = call()
    assert response.status_code == status, response.text
    return _one_refusal(logs, action)


def _ready_demo1(client: TestClient, engine: Engine, tmp_path: Path) -> str:
    case_id = _case(client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]})
    assert client.get(f"/cases/{case_id}").json()["status"] == "READY_FOR_REVIEW"
    return case_id


# ---- AC3: hand-off


def test_ac3_handoff_with_unreviewed_criteria_logs_unreviewed_criteria(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client, engine, tmp_path, "demo-1", {"criterion_eval": [verdicts(DEMO1)]}, reviewed=False
    )
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/approve-handoff", headers=ME),
        "approve_handoff",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "unreviewed_criteria"


def test_ac3_handoff_from_the_wrong_status_logs_wrong_status(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "demo-4", {})  # NO_PA_REQUIRED
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/approve-handoff", headers=ME),
        "approve_handoff",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "wrong_status"


def test_ac3_handoff_with_unverified_results_logs_not_all_met_and_verified(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g9-unsupported-payer", {})
    resolved = client.post(
        f"/cases/{case_id}/resolve",
        json={"to": "READY_FOR_REVIEW", "reason": "override"},
        headers=ME,
    )
    assert resolved.status_code == 200
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/approve-handoff", headers=ME),
        "approve_handoff",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "not_all_met_and_verified"


def test_ac3_handoff_with_an_unticked_nccn_box_logs_a_refusal(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(G14)]})
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/approve-handoff", headers=ME),
        "approve_handoff",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] not in ("wrong_status", "unreviewed_criteria", "case_not_found")


def test_ac3_a_successful_handoff_logs_no_refusal(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    with _captured() as logs:
        assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    assert _refused(logs) == []


# ---- AC3: resubmit, simulated decision, resolve, documents received


def test_ac3_resubmit_of_a_case_that_is_not_pended_logs_wrong_status(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/resubmit", json=MORE, headers=ME),
        "resubmit",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "wrong_status"


def test_ac3_simulated_decision_before_submission_logs_wrong_status(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    line = _refuse(
        client,
        lambda: client.post(
            f"/cases/{case_id}/simulate-decision", json={"decision": "APPROVED"}, headers=ME
        ),
        "simulate_decision",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "wrong_status"


def test_ac3_resolve_of_a_case_not_in_human_review_logs_wrong_status(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    line = _refuse(
        client,
        lambda: client.post(
            f"/cases/{case_id}/resolve", json={"to": "NOT_MET", "reason": "x"}, headers=ME
        ),
        "resolve_review",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "wrong_status"


def test_ac3_documents_received_twice_logs_wrong_status_once(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-2",
        {"criterion_eval": [verdicts(DEMO2)], "doc_request": [DRAFT]},
    )
    with _captured() as first:
        assert client.post(f"/cases/{case_id}/docs-received", headers=ME).status_code == 200
    assert _refused(first) == []
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{case_id}/docs-received", headers=ME),
        "docs_received",
        409,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] == "wrong_status"


# ---- AC3: NCCN confirmation


def test_ac3_nccn_confirmation_on_a_plain_result_logs_a_refusal(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    plain = client.get(f"/cases/{case_id}").json()["drugs"][2]["results"][0]
    line = _refuse(
        client,
        lambda: client.post(
            f"/cases/{case_id}/nccn-confirmations", json={"result_id": plain["id"]}, headers=ME
        ),
        "nccn_confirmed",
        409,
    )
    assert line["case_id"] == case_id


def test_ac3_nccn_confirmation_of_a_result_not_on_the_case_logs_a_refusal(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _ready_demo1(client, engine, tmp_path)
    line = _refuse(
        client,
        lambda: client.post(
            f"/cases/{case_id}/nccn-confirmations", json={"result_id": 999_999}, headers=ME
        ),
        "nccn_confirmed",
        404,
    )
    assert line["case_id"] == case_id
    assert line["reason_code"] != "case_not_found"  # the case exists; the result doesn't


def test_ac3_ticking_an_nccn_box_twice_logs_no_refusal(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(G14)]})
    (stand_in,) = _stand_ins(client, case_id)
    url = f"/cases/{case_id}/nccn-confirmations"
    with _captured() as logs:
        assert client.post(url, json={"result_id": stand_in["id"]}, headers=ME).status_code == 200
        assert client.post(url, json={"result_id": stand_in["id"]}, headers=ME).status_code == 200
    assert _refused(logs) == []  # a duplicate tick is a no-op, not a refusal


# ---- AC3: outbox send (names a message, not a case)


def test_ac3_sending_a_message_twice_logs_a_refusal_with_the_message_id(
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
    assert client.post(f"/outbox/{draft['id']}/send", headers=ME).status_code == 200
    line = _refuse(
        client,
        lambda: client.post(f"/outbox/{draft['id']}/send", headers=ME),
        "send_message",
        409,
    )
    assert str(line["message_id"]) == str(draft["id"])


def test_ac3_sending_a_draft_no_longer_current_logs_a_refusal(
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
    client.post(f"/cases/{case_id}/docs-received", headers=ME)  # the case moved on
    line = _refuse(
        client,
        lambda: client.post(f"/outbox/{draft['id']}/send", headers=ME),
        "send_message",
        409,
    )
    assert str(line["message_id"]) == str(draft["id"])


def test_ac3_sending_an_unknown_message_logs_a_refusal_with_the_message_id(
    client: TestClient,
) -> None:
    line = _refuse(
        client,
        lambda: client.post(f"/outbox/{MISSING_MESSAGE}/send", headers=ME),
        "send_message",
        404,
    )
    assert str(line["message_id"]) == str(MISSING_MESSAGE)


# ---- AC3: an unknown case ID → case_not_found, for every case action


@pytest.mark.parametrize(
    ("path", "body", "action"),
    [
        ("approve-handoff", None, "approve_handoff"),
        ("resubmit", MORE, "resubmit"),
        ("simulate-decision", {"decision": "APPROVED"}, "simulate_decision"),
        ("resolve", {"to": "NOT_MET", "reason": "x"}, "resolve_review"),
        ("nccn-confirmations", {"result_id": 1}, "nccn_confirmed"),
        ("docs-received", None, "docs_received"),
    ],
)
def test_ac3_unknown_case_logs_case_not_found(
    client: TestClient, path: str, body: dict[str, Any] | None, action: str
) -> None:
    line = _refuse(
        client,
        lambda: client.post(f"/cases/{MISSING_CASE}/{path}", json=body, headers=ME),
        action,
        404,
    )
    assert line["case_id"] == MISSING_CASE
    assert line["reason_code"] == "case_not_found"


def test_ac3_action_error_carries_its_reason_code(engine: Engine) -> None:
    with pytest.raises(actions.ActionError) as raised:
        actions.docs_received(engine, MISSING_CASE, ACTOR)
    assert raised.value.status_code == 404
    assert raised.value.reason_code == "case_not_found"


# ---- AC4: drift check


def _work(engine: Engine, script: dict[str, list[object]]) -> None:
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    deps = WorkflowDeps(**{**h.deps().__dict__, "recorder": DbRecorder(engine)})
    while process_next_job(engine, lambda: deps):
        pass


def _demo5(engine: Engine) -> str:
    seeded = load_seed_approvals(engine)
    return seeded["demo-5"]


def _drift_lines(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in logs if e.get("event") == "drift_checked"]


def _change(client: TestClient, engine: Engine, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Post a regimen change, run the worker, and return (new case id, its drift_checked line)."""
    r = client.post("/simulation/regimen-change", json=body, headers=ME)
    assert r.status_code == 202, r.text
    new_case: str = r.json()["case_id"]
    with _captured() as logs:
        _work(engine, {"criterion_eval": [verdicts(CRC)]})
    lines = _drift_lines(logs)
    assert len(lines) == 1, f"expected one drift_checked line, got {lines}"
    (line,) = lines
    assert line["log_level"] == "info"
    assert line["case_id"] == new_case
    assert isinstance(line["drift"], bool)
    _assert_no_patient_data(line)
    return new_case, line


def test_ac4_demo5_new_drug_logs_drift_true_new_drug(client: TestClient, engine: Engine) -> None:
    approved = _demo5(engine)
    _, line = _change(client, engine, {"case_id": approved, "preset": "demo-5"})
    assert line["drift"] is True
    assert line["reason_code"] == "new_drug"


def test_ac4_product_code_change_logs_drift_true_product_code_change(
    client: TestClient, engine: Engine
) -> None:
    approved = _demo5(engine)
    codes = ["J9263", "J0640", "J9190", "J9035"]  # Mvasi → Avastin: same medicine, new code
    _, line = _change(client, engine, {"case_id": approved, "hcpcs": codes})
    assert line["drift"] is True
    assert line["reason_code"] == "product_code_change"


def test_ac4_plan_change_logs_drift_true_plan_changed(client: TestClient, engine: Engine) -> None:
    approved = _demo5(engine)
    with engine.begin() as conn:  # the approval was under another plan than today's coverage
        conn.execute(
            text("UPDATE approvals SET plan_id = 'aetna-commercial' WHERE case_id = :c"),
            {"c": approved},
        )
    _, line = _change(client, engine, {"case_id": approved, "hcpcs": DEMO5_APPROVED})
    assert line["drift"] is True
    assert line["reason_code"] == "plan_changed"


def test_ac4_stopping_a_drug_only_logs_drift_false_stopped_only(
    client: TestClient, engine: Engine
) -> None:
    approved = _demo5(engine)
    codes = ["J0640", "J9190", "Q5107"]  # oxaliplatin stopped, nothing added
    _, line = _change(client, engine, {"case_id": approved, "hcpcs": codes})
    assert line["drift"] is False
    assert line["reason_code"] == "stopped_only"


def test_ac4_unchanged_regimen_logs_drift_false_covered(client: TestClient, engine: Engine) -> None:
    approved = _demo5(engine)
    _, line = _change(client, engine, {"case_id": approved, "hcpcs": DEMO5_APPROVED})
    assert line["drift"] is False
    assert line["reason_code"] == "covered"


def test_ac4_a_plain_order_runs_no_drift_check_and_logs_no_drift_line(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    with _captured() as logs:
        _ready_demo1(client, engine, tmp_path)
    assert _drift_lines(logs) == []
