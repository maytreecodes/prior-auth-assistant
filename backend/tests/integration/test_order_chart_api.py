"""Task 22: the simulated EHR order and the patient chart behind each case.

AC1 `GET /cases/{id}/order`: the case's stored EHR order event, each drug with its registry
product name (null when the code isn't in the registry). 404 for an unknown case.
AC2 `GET /cases/{id}/chart`: the patient's chart bundle through the chart port (`app.state.chart`),
404 for an unknown case, 404 "patient chart not found" when the port has no chart. Logs carry the
case id only, never chart content.

All data here is synthetic.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.adapters.chart.mock import MockChart
from app.db.seeds import load_seed_approvals
from app.ports.chart import FhirBundle, PatientNotFound
from tests.integration.test_api import ME
from tests.workflow.conftest import order, patient

pytestmark = pytest.mark.integration

# Registry rows for demo-1's codes, with the product names the catalog (config/payers.yaml) uses.
REGISTRY_ROWS = (
    ("carboplatin", "platinum chemotherapy", "backbone", "J9045", "carboplatin"),
    ("pemetrexed", "antifolate chemotherapy", "backbone", "J9305", "pemetrexed"),
    ("pembrolizumab", "PD-1 inhibitor", "target", "J9271", "Keytruda"),
)
NAMES = {hcpcs: name for _, _, _, hcpcs, name in REGISTRY_ROWS}
NOT_IN_REGISTRY = "J9999"

# Marker strings that only exist inside the fake chart: none of them may reach a log line.
CHART_MARKERS = (
    "Chartmarker-Family-7731",
    "Chartmarker-Given-7731",
    "SYN-MEMBER-7731",
    "Chartmarker note text 7731",
    "1951-03-04",
)


def _fake_bundle(patient_id: str) -> FhirBundle:
    """A synthetic bundle that is deliberately unlike any file in data/patients/build."""
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "id": "fake-port-bundle-7731",
        "entry": [
            {
                "resource": {
                    "resourceType": "Patient",
                    "id": patient_id,
                    "name": [{"family": CHART_MARKERS[0], "given": [CHART_MARKERS[1]]}],
                    "gender": "female",
                    "birthDate": CHART_MARKERS[4],
                }
            },
            {
                "resource": {
                    "resourceType": "Coverage",
                    "id": "fake-coverage",
                    "status": "active",
                    "subscriberId": CHART_MARKERS[2],
                    "payor": [{"display": "aetna"}],
                    "class": [{"type": {"text": "plan"}, "value": "aetna-commercial"}],
                }
            },
            {
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": "fake-note",
                    "status": "current",
                    "type": {"text": "oncology consult note"},
                    "content": [
                        {"attachment": {"contentType": "text/plain", "data": CHART_MARKERS[3]}}
                    ],
                }
            },
        ],
    }


class FakeChart:
    """A chart port stand-in that records which patients were asked for."""

    def __init__(self, bundle: FhirBundle | None) -> None:
        self._bundle = bundle
        self.asked: list[str] = []

    def get(self, patient_id: str) -> FhirBundle:
        self.asked.append(patient_id)
        if self._bundle is None:
            raise PatientNotFound(patient_id)
        return self._bundle


@pytest.fixture
def registry(engine: Engine) -> Iterator[None]:
    with engine.begin() as conn:
        for drug_id, drug_class, role, hcpcs, name in REGISTRY_ROWS:
            conn.execute(
                text(
                    "INSERT INTO drugs (id, drug_class, role, supported)"
                    " VALUES (:id, :cls, :role, true)"
                ),
                {"id": drug_id, "cls": drug_class, "role": role},
            )
            conn.execute(
                text(
                    "INSERT INTO drug_codes (hcpcs, drug_id, product_name, biosimilar, branded)"
                    " VALUES (:h, :d, :n, false, false)"
                ),
                {"h": hcpcs, "d": drug_id, "n": name},
            )
    yield


def _post(client: TestClient, event: dict[str, Any]) -> str:
    response = client.post("/events/ehr-order", json=event, headers=ME)
    assert response.status_code == 202, response.text
    case_id: str = response.json()["case_id"]
    return case_id


# ---- AC1: order API


def test_ac1_order_returns_the_stored_event_with_registry_product_names(
    client: TestClient, registry: None
) -> None:
    event = order("demo-1")
    case_id = _post(client, event)
    response = client.get(f"/cases/{case_id}/order")
    assert response.status_code == 200
    body = response.json()
    assert body["event_id"] == "evt-demo-1"
    assert body["kind"] == "order"
    assert body["patient_id"] == patient("demo-1")
    assert body["ordered_on"] == "2026-11-28"
    sent = event["drugs"]
    assert isinstance(sent, list)
    assert [(d["hcpcs"], d["dose"], d["product_name"]) for d in body["drugs"]] == [
        (d["hcpcs"], d["dose"], NAMES[d["hcpcs"]]) for d in sent
    ]


def test_ac1_drug_code_missing_from_the_registry_has_a_null_product_name(
    client: TestClient, registry: None
) -> None:
    event = {
        **order("demo-1"),
        "event_id": "evt-task22-unknown-code",
        "drugs": [
            {"hcpcs": "J9271", "dose": "200 mg IV day 1 every 3 weeks"},
            {"hcpcs": NOT_IN_REGISTRY, "dose": None},
        ],
    }
    case_id = _post(client, event)
    response = client.get(f"/cases/{case_id}/order")
    assert response.status_code == 200
    drugs = response.json()["drugs"]
    assert drugs == [
        {"hcpcs": "J9271", "dose": "200 mg IV day 1 every 3 weeks", "product_name": "Keytruda"},
        {"hcpcs": NOT_IN_REGISTRY, "dose": None, "product_name": None},
    ]


def test_ac1_regimen_change_case_shows_its_own_event(client: TestClient, engine: Engine) -> None:
    approved_case = load_seed_approvals(engine)["demo-5"]
    r = client.post(
        "/simulation/regimen-change",
        json={"case_id": approved_case, "preset": "demo-5"},
        headers=ME,
    )
    assert r.status_code == 202, r.text
    new_case = r.json()["case_id"]
    sent_event = r.json()["event"]

    changed = client.get(f"/cases/{new_case}/order")
    assert changed.status_code == 200
    body = changed.json()
    assert body["event_id"] == sent_event["event_id"]
    assert body["kind"] == "regimen_change"
    assert body["patient_id"] == patient("demo-5")
    assert {d["hcpcs"] for d in body["drugs"]} == {"J9206", "J0640", "J9190", "Q5107"}

    original = client.get(f"/cases/{approved_case}/order").json()
    assert original["kind"] == "order"
    assert original["event_id"] != body["event_id"]
    assert "J9263" in {d["hcpcs"] for d in original["drugs"]}


def test_ac1_order_for_an_unknown_case_is_404(client: TestClient) -> None:
    response = client.get("/cases/case-does-not-exist/order")
    assert response.status_code == 404
    assert response.json()["detail"] == "case not found"


# ---- AC2: chart API


def test_ac2_chart_returns_the_patients_bundle_from_the_mock_chart_port(
    client: TestClient,
) -> None:
    case_id = _post(client, order("demo-1"))
    response = client.get(f"/cases/{case_id}/chart")
    assert response.status_code == 200
    assert response.json() == MockChart().get(patient("demo-1"))


def test_ac2_chart_goes_through_the_chart_port_not_the_files(client: TestClient) -> None:
    case_id = _post(client, order("demo-1"))
    fake = FakeChart(_fake_bundle(patient("demo-1")))
    client.app.state.chart = fake  # type: ignore[attr-defined]
    response = client.get(f"/cases/{case_id}/chart")
    assert response.status_code == 200
    assert response.json() == _fake_bundle(patient("demo-1"))
    assert fake.asked == [patient("demo-1")]


def test_ac2_port_without_a_chart_is_404_patient_chart_not_found(client: TestClient) -> None:
    case_id = _post(client, order("demo-1"))
    client.app.state.chart = FakeChart(None)  # type: ignore[attr-defined]
    response = client.get(f"/cases/{case_id}/chart")
    assert response.status_code == 404
    assert response.json()["detail"] == "patient chart not found"


def test_ac2_chart_for_an_unknown_case_is_404_without_asking_the_port(
    client: TestClient,
) -> None:
    fake = FakeChart(_fake_bundle("nobody"))
    client.app.state.chart = fake  # type: ignore[attr-defined]
    response = client.get("/cases/case-does-not-exist/chart")
    assert response.status_code == 404
    assert response.json()["detail"] == "case not found"
    assert fake.asked == []


def _log_lines(path: Path, start: int) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8")[start:].splitlines()


def test_ac2_logs_carry_the_case_id_never_chart_content(
    client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_file = tmp_path / "app.jsonl"  # the `client` fixture logs here
    with client:  # runs the lifespan, which turns on file logging
        case_id = _post(client, order("demo-1"))
        start = len(log_file.read_text(encoding="utf-8")) if log_file.exists() else 0
        capsys.readouterr()
        client.app.state.chart = FakeChart(_fake_bundle(patient("demo-1")))  # type: ignore[attr-defined]
        assert client.get(f"/cases/{case_id}/chart").status_code == 200
        client.app.state.chart = FakeChart(None)  # type: ignore[attr-defined]
        assert client.get(f"/cases/{case_id}/chart").status_code == 404
        console = capsys.readouterr()
    lines = _log_lines(log_file, start)
    written = "\n".join(lines) + console.out + console.err
    for marker in CHART_MARKERS:
        assert marker not in written, f"chart content leaked into the logs: {marker}"
    assert patient("demo-1") not in written, "chart request logs carry the case id only"
    for line in lines:
        record = json.loads(line)
        assert record.get("case_id") in (case_id, None)
