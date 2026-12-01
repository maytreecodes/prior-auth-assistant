"""Task 25 AC1: `GET /cases/{case_id}/packets` returns what was sent to CoverMyMeds (mock).

Read-only. One entry per row in `submissions`, newest first, each with `reference`,
`submitted_by`, `submitted_at`, `decision` (null until the insurer decides), `decided_at` and the
stored `packet`. Each `pa_citation` and `policy_citation` inside the packet gets `document_title`
from the registry with the Task 24 rule (unknown document, or a title that is only the ID → null).
A case with no submissions gives `[]`; an unknown case gives 404.

Cases run through the worker with FakeLlm (scripted verdicts); every patient is synthetic.
Registry rows are inserted after the worker ran, so they can't change the evaluation itself.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.integration.test_api import ME
from tests.integration.test_friendly_labels_api import (
    CPB_TITLE,
    PA_LIST_TITLE,
    _ready_case,
    _seed_documents,
)
from tests.workflow.conftest import order

pytestmark = pytest.mark.integration

MORE = {"additional_information": "Attached the pathology addendum the insurer asked for."}
FIELDS = {"reference", "submitted_by", "submitted_at", "decision", "decided_at", "packet"}


def _handed_off(client: TestClient, engine: Engine) -> tuple[str, str]:
    """demo-1 handed off by Maitri. Returns (case id, CoverMyMeds reference)."""
    case_id = _ready_case(client, engine)
    r = client.post(f"/cases/{case_id}/approve-handoff", headers=ME)
    assert r.status_code == 200
    return case_id, r.json()["reference"]


def _resubmitted(client: TestClient, engine: Engine) -> tuple[str, str, str]:
    """Handed off, pended by the (simulated) insurer, then resubmitted with more information.
    Returns (case id, first reference, resubmission reference)."""
    case_id, first = _handed_off(client, engine)
    pend = client.post(
        f"/cases/{case_id}/simulate-decision", json={"decision": "PENDED"}, headers=ME
    )
    assert pend.json()["status"] == "PENDED"
    r = client.post(f"/cases/{case_id}/resubmit", json=MORE, headers=ME)
    assert r.status_code == 200
    return case_id, first, r.json()["reference"]


def _packets(client: TestClient, case_id: str) -> list[dict[str, Any]]:
    r = client.get(f"/cases/{case_id}/packets")
    assert r.status_code == 200, r.text
    body: list[dict[str, Any]] = r.json()
    return body


def _citations(packet: dict[str, Any]) -> list[dict[str, Any]]:
    """Every PA-list citation and policy citation inside a sent packet."""
    out = [d["pa_citation"] for d in packet["drugs"] if d["pa_citation"]]
    out += [
        c["policy_citation"] for d in packet["drugs"] for c in d["criteria"] if c["policy_citation"]
    ]
    return out


def _stored_packets(engine: Engine, case_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT packet FROM submissions WHERE case_id = :c ORDER BY id"), {"c": case_id}
        ).scalars()
        return list(rows)


# ---- AC1: the endpoint and its fields ---------------------------------------------------


def test_ac1_a_handed_off_case_returns_its_packet_with_every_field(
    client: TestClient, engine: Engine
) -> None:
    case_id, reference = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    assert set(sent) >= FIELDS
    assert sent["reference"] == reference
    assert sent["submitted_by"] == "maitri"
    assert sent["submitted_at"]
    assert sent["decision"] is None
    assert sent["decided_at"] is None
    packet = sent["packet"]
    assert packet["case_id"] == case_id
    assert packet["patient"]["member_id"] == "SYN-AET-0001"
    assert packet["plan"]["plan_id"] == "aetna-commercial"
    assert packet["diagnoses"] == [
        {"icd10": "C34.11", "display": "Malignant neoplasm of upper lobe, right bronchus or lung"}
    ]
    keytruda = next(d for d in packet["drugs"] if d["hcpcs"] == "J9271")
    assert keytruda["product"] == "Keytruda"
    assert keytruda["dose"] == "200 mg IV day 1 every 3 weeks"
    assert keytruda["pa_required"] is True
    assert {c["criterion_id"] for c in keytruda["criteria"]} == {
        "II.U.1-stage",
        "II.U.1-drivers",
        "II.U.1.c",
        "I.B",
    }
    assert "additional_information" not in packet  # a first hand-off carries none


def test_ac1_the_packet_is_the_one_that_was_stored_apart_from_titles(
    client: TestClient, engine: Engine
) -> None:
    """The API shows exactly what was sent: the stored packet, plus only `document_title` and
    (Task 34) each criterion's `kind`."""
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    (stored,) = _stored_packets(engine, case_id)
    for citation in _citations(sent["packet"]):
        assert "document_title" in citation
        del citation["document_title"]
    for drug in sent["packet"]["drugs"]:
        for criterion in drug["criteria"]:
            assert criterion.pop("kind") in ("criterion", "exclusion", "product")
    assert sent["packet"] == stored


def test_ac1_reading_packets_changes_nothing_and_is_repeatable(
    client: TestClient, engine: Engine
) -> None:
    """Read-only: the stored packet gains no title, and a second read gives the same answer."""
    case_id, _ = _handed_off(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE, "aetna-cpb-0890": CPB_TITLE})
    first = _packets(client, case_id)
    second = _packets(client, case_id)
    assert first == second
    (stored,) = _stored_packets(engine, case_id)
    assert all("document_title" not in c for c in _citations(stored))
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 1


def test_ac1_a_case_with_no_submissions_returns_an_empty_list(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)  # Ready for review, never handed off
    assert _packets(client, case_id) == []


def test_ac1_an_unknown_case_is_404(client: TestClient, engine: Engine) -> None:
    _handed_off(client, engine)  # a packet exists, but for another case
    assert client.get("/cases/case-000000000000/packets").status_code == 404
    assert client.get("/cases/not-a-case/packets").status_code == 404


def test_ac1_packets_are_only_the_cases_own(client: TestClient, engine: Engine) -> None:
    case_id, reference = _handed_off(client, engine)
    other = client.post("/events/ehr-order", json=order("demo-2"), headers=ME).json()["case_id"]
    assert other != case_id
    assert _packets(client, other) == []
    assert [p["reference"] for p in _packets(client, case_id)] == [reference]


# ---- AC1: document_title inside the packet ------------------------------------------------


def test_ac1_packet_citations_carry_the_registry_titles(client: TestClient, engine: Engine) -> None:
    case_id, _ = _handed_off(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE, "aetna-cpb-0890": CPB_TITLE})
    (sent,) = _packets(client, case_id)
    drugs = sent["packet"]["drugs"]
    pa = [d["pa_citation"] for d in drugs if d["pa_citation"]]
    assert pa, "demo-1's drugs should cite the PA list"
    assert all(c["document_title"] == PA_LIST_TITLE for c in pa)
    policy = [c["policy_citation"] for d in drugs for c in d["criteria"]]
    assert policy and all(policy), "every sent rule should cite the policy"
    assert all(c["document_title"] == CPB_TITLE for c in policy)
    assert all(c["document_id"] for c in _citations(sent["packet"]))  # the ID is still returned


def test_edge_a_document_missing_from_the_registry_gives_a_null_title(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE})  # the policy isn't registered
    (sent,) = _packets(client, case_id)
    citations = _citations(sent["packet"])
    assert citations
    for citation in citations:
        assert "document_title" in citation
        expected = PA_LIST_TITLE if citation["document_id"] == "aetna-precert-list" else None
        assert citation["document_title"] == expected, citation["document_id"]


def test_edge_an_empty_registry_gives_null_titles_not_an_error(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    citations = _citations(sent["packet"])
    assert citations
    assert all("document_title" in c and c["document_title"] is None for c in citations)


def test_edge_a_title_that_is_only_the_document_id_is_null(
    client: TestClient, engine: Engine
) -> None:
    """Task 24 rule: the registry sync stores the ID as the title when it has no title."""
    case_id, _ = _handed_off(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE, "aetna-cpb-0890": CPB_TITLE})
    with engine.begin() as conn:
        conn.execute(text("UPDATE policy_documents SET title = id WHERE id = 'aetna-cpb-0890'"))
    (sent,) = _packets(client, case_id)
    for citation in _citations(sent["packet"]):
        expected = PA_LIST_TITLE if citation["document_id"] == "aetna-precert-list" else None
        assert citation["document_title"] == expected, citation["document_id"]


# ---- edge cases: resubmission, decisions, regimen partners --------------------------------


def test_edge_handed_off_pended_resubmitted_gives_two_packets_resubmission_first(
    client: TestClient, engine: Engine
) -> None:
    case_id, first, resubmission = _resubmitted(client, engine)
    packets = _packets(client, case_id)
    assert [p["reference"] for p in packets] == [resubmission, first]
    newest, oldest = packets
    assert newest["packet"]["additional_information"] == MORE["additional_information"]
    assert "additional_information" not in oldest["packet"]
    assert newest["submitted_at"] >= oldest["submitted_at"]


def test_edge_the_insurers_decision_is_on_the_packet_it_belongs_to(
    client: TestClient, engine: Engine
) -> None:
    case_id, first, resubmission = _resubmitted(client, engine)
    newest, oldest = _packets(client, case_id)
    assert (oldest["reference"], oldest["decision"]) == (first, "PENDED")
    assert oldest["decided_at"]
    assert (newest["reference"], newest["decision"], newest["decided_at"]) == (
        resubmission,
        None,
        None,
    )
    approve = client.post(
        f"/cases/{case_id}/simulate-decision", json={"decision": "APPROVED"}, headers=ME
    )
    assert approve.status_code == 200
    newest, oldest = _packets(client, case_id)
    assert (newest["reference"], newest["decision"]) == (resubmission, "APPROVED")
    assert newest["decided_at"]
    assert (oldest["reference"], oldest["decision"]) == (first, "PENDED")


@pytest.mark.parametrize("decision", ["APPROVED", "DENIED", "PENDED"])
def test_ac1_decision_after_the_insurer_decides(
    client: TestClient, engine: Engine, decision: str
) -> None:
    case_id, reference = _handed_off(client, engine)
    r = client.post(f"/cases/{case_id}/simulate-decision", json={"decision": decision}, headers=ME)
    assert r.status_code == 200
    (sent,) = _packets(client, case_id)
    assert sent["reference"] == reference
    assert sent["decision"] == decision
    assert sent["decided_at"]


def test_edge_a_regimen_partner_is_sent_as_pa_not_needed_with_no_rules(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    partners = [d for d in sent["packet"]["drugs"] if d["hcpcs"] in {"J9045", "J9305"}]
    assert {d["product"] for d in partners} == {"carboplatin", "pemetrexed"}
    for drug in partners:
        assert drug["pa_required"] is False
        assert drug["criteria"] == []
