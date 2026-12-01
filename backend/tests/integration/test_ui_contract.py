"""The UI's test fixtures are recorded from this API, and this test keeps them honest.

`frontend/src/test/fixtures/*.json` are real responses from the endpoints below, recorded with
FakeLlm and synthetic patients. This test replays the same flows and fails when the shape of a
response (its keys, recursively) no longer matches the committed fixture, so a backend change
can't silently break the UI's assumptions. Limit: it compares keys, not value types, nullability or
enum values; the frontend's own tests cover how values are shown.

The policy register values in the recorded citations (version, URL, retrieval date) come from
the test retriever (`register_row` in tests/workflow/conftest.py), so they're synthetic.

Re-record after an intended API change:  RECORD_UI_FIXTURES=1 uv run pytest tests/integration/test_ui_contract.py
"""

import json
import os
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from app.db.case_store import DbRecorder
from app.db.seeds import load_seed_approvals
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from tests.integration.test_api import ME, _run_worker, seed_coverage_row
from tests.integration.test_case_flow import DEMO1
from tests.integration.test_drift_flow import CRC, _work
from tests.integration.test_friendly_labels_api import _seed_documents
from tests.workflow.conftest import (
    Harness,
    Verdict,
    committed_retriever,
    order,
    reviewed_versions,
    verdicts,
)

pytestmark = pytest.mark.integration
FIXTURES = REPO_ROOT / "frontend" / "src" / "test" / "fixtures"
RECORD = os.environ.get("RECORD_UI_FIXTURES") == "1"
# Volatile values are replaced so re-recording gives a stable diff.
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+(\+00:00|Z)?$")


def _stable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _stable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_stable(v) for v in value]
    if isinstance(value, str) and _STAMP.match(value):
        return "2026-11-29T12:00:00+00:00"
    return value


def _shape(value: Any) -> Any:
    """The keys of every object, recursively; lists are described by the union of their items."""
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        merged: dict[str, Any] = {}
        for item in value:
            shape = _shape(item)
            if isinstance(shape, dict):
                merged.update(shape)
        return [merged] if merged else []
    return None


def _check(name: str, body: Any) -> None:
    path = FIXTURES / f"{name}.json"
    if RECORD:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_stable(body), indent=2) + "\n", encoding="utf-8")
        return
    committed = json.loads(path.read_text(encoding="utf-8"))
    assert _shape(body) == _shape(committed), f"{name}.json no longer matches the API; re-record"


def _ok(client: TestClient, url: str) -> Any:
    r = client.get(url)
    assert r.status_code == 200, url
    return r.json()


def test_case_fixtures_match_the_api(client: TestClient, engine: Engine) -> None:
    ready = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    _work(engine, {"criterion_eval": [verdicts(DEMO1)]})  # criteria are signed off: hand-off-able
    docs = client.post("/events/ehr-order", json=order("demo-2"), headers=ME).json()["case_id"]
    _run_worker(  # demo-2: missing MSI result -> Needs docs (signed-off criteria)
        engine,
        {
            "criterion_eval": [
                verdicts({"II.H": Verdict("missing_evidence"), "I.B": Verdict("not_met")})
            ],
            "doc_request": ['{"subject": "MSI result needed", "body": "Please send the MSI."}'],
        },
    )
    approved = load_seed_approvals(engine)["demo-5"]
    changed = client.post(
        "/simulation/regimen-change", json={"case_id": approved, "preset": "demo-5"}, headers=ME
    ).json()["case_id"]
    _work(engine, {"criterion_eval": [verdicts(CRC)]})

    _check("queue", _ok(client, "/cases"))
    _check("case-ready", _ok(client, f"/cases/{ready}"))
    _check("case-needs-docs", _ok(client, f"/cases/{docs}"))
    _check("case-drift", _ok(client, f"/cases/{approved}"))
    _check("case-after-drift", _ok(client, f"/cases/{changed}"))
    _check("audit-ready", _ok(client, f"/cases/{ready}/audit"))
    _check("outbox-needs-docs", _ok(client, f"/cases/{docs}/outbox"))
    _check("outbox-drift", _ok(client, f"/cases/{approved}/outbox"))


# The source register's titles for the documents a UHC bevacizumab case cites.
UHC_TITLES = {
    "uhc-injectable-chemo-pa": "UHC PA for injectable chemotherapy and related cancer therapies",
    "uhc-oncology-medication": (
        "UHC Oncology Medication Clinical Coverage (Commercial and Individual Exchange)"
    ),
    "fda-label-bevacizumab": "FDA label (DailyMed SPL): AVASTIN (bevacizumab), NCCN stand-in",
}


def test_avastin_case_fixture_matches_the_api(client: TestClient, engine: Engine) -> None:
    """Task 34 AC7: G03 (demo-3), UHC FOLFOX + brand Avastin. Avastin is non-preferred, so its
    preferred-product rules (with their reviewer cautions) are on the case: the UI's caution
    tests use this case, now that a Mvasi order has no product rules (Task 27)."""
    case_id = client.post("/events/ehr-order", json=order("demo-3"), headers=ME).json()["case_id"]
    no_intolerance = ("onc-note", "content[0].attachment.data")
    # The register holds each policy's reviewed version as written (no "policy has changed" note),
    # so the recorded citations show the version a coordinator would read.
    retriever = committed_retriever(versions=reviewed_versions())
    script: dict[str, list[object]] = {
        "criterion_eval": [
            verdicts(
                {
                    "DSC-crc": Verdict("met", [("dx-crc", "code.text")]),
                    "PPC-intolerance": Verdict("not_met", [no_intolerance]),
                    "PPC-attestation": Verdict("missing_evidence"),
                }
            )
        ],
        "care_team_note": ['{"subject": "Avastin: criteria not met", "body": "Reasons."}'],
    }
    h = Harness(FakeLlm(script), retriever=retriever)  # type: ignore[arg-type]
    deps = WorkflowDeps(**{**h.deps().__dict__, "recorder": DbRecorder(engine)})
    while process_next_job(engine, lambda: deps):
        pass
    _seed_documents(engine, UHC_TITLES)  # the cited documents' register titles (Task 24)
    _check("case-avastin", _ok(client, f"/cases/{case_id}"))


def test_packet_fixture_matches_the_api(client: TestClient, engine: Engine) -> None:
    """Task 25: demo-1 handed off, pended by the (simulated) insurer, then resubmitted."""
    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    _work(engine, {"criterion_eval": [verdicts(DEMO1)]})
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    pend = {"decision": "PENDED"}
    assert client.post(f"/cases/{case_id}/simulate-decision", json=pend, headers=ME).is_success
    more = {"additional_information": "Attached the pathology addendum the insurer asked for."}
    assert client.post(f"/cases/{case_id}/resubmit", json=more, headers=ME).status_code == 200
    _check("packets-resubmitted", _ok(client, f"/cases/{case_id}/packets"))


def test_reference_fixtures_match_the_api(client: TestClient, engine: Engine) -> None:
    seed_coverage_row(engine)
    _check("coverage", _ok(client, "/registry/coverage"))
    _check("scenarios", _ok(client, "/simulation/scenarios"))
    _check("regimens", _ok(client, "/simulation/regimens"))
    _check("users", _ok(client, "/users"))
    _check("health", _ok(client, "/health"))
