"""Task 34 AC4: `GET /cases/{id}/packets` adds `kind` ("criterion" | "exclusion" | "product") to
every packet criterion, looked up from the drug's criteria file, without changing the stored
packet. A criterion whose criteria file is gone, or whose ID isn't in it, gets no `kind` key (the
tab then falls back to its ordinary wording).

Cases run through the worker with FakeLlm (scripted verdicts); every patient is synthetic."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.integration.test_api import ME
from tests.integration.test_sent_packets_api import _handed_off, _packets, _stored_packets

pytestmark = pytest.mark.integration

KEYTRUDA_KINDS = {
    "II.U.1-stage": "criterion",
    "II.U.1-drivers": "criterion",
    "II.U.1.c": "criterion",
    "I.B": "exclusion",
}


def _kinds(sent: dict[str, Any], hcpcs: str) -> dict[str, str | None]:
    drug = next(d for d in sent["packet"]["drugs"] if d["hcpcs"] == hcpcs)
    return {c["criterion_id"]: c.get("kind") for c in drug["criteria"]}


def _rewrite_stored_packet(engine: Engine, case_id: str, change: Any) -> None:
    """Apply `change(packet)` to the stored packet, as an older or since-retired one would be."""
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT id, packet FROM submissions WHERE case_id = :c"), {"c": case_id}
        ).one()
        packet = row.packet
        change(packet)
        conn.execute(
            text("UPDATE submissions SET packet = CAST(:p AS jsonb) WHERE id = :id"),
            {"p": json.dumps(packet), "id": row.id},
        )


def test_ac4_every_packet_criterion_gets_its_kind_from_the_criteria_file(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    assert _kinds(sent, "J9271") == KEYTRUDA_KINDS


def test_ac4_drugs_with_no_criteria_get_no_criteria_and_nothing_else_changes(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    others = [d for d in sent["packet"]["drugs"] if d["hcpcs"] != "J9271"]
    assert others and all(d["criteria"] == [] for d in others)


def test_ac4_the_stored_packet_is_unchanged_and_only_kind_and_titles_are_added(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    (sent,) = _packets(client, case_id)
    (stored,) = _stored_packets(engine, case_id)
    # Nothing was written back to the stored row.
    assert all("kind" not in c for d in stored["drugs"] for c in d["criteria"])
    # The response is the stored packet plus `kind` (and Task 25's `document_title`) only.
    shown = sent["packet"]
    for drug in shown["drugs"]:
        if drug["pa_citation"]:
            drug["pa_citation"].pop("document_title")
        for c in drug["criteria"]:
            assert c.pop("kind") in ("criterion", "exclusion", "product")
            if c["policy_citation"]:
                c["policy_citation"].pop("document_title")
    assert shown == stored


def test_ac4_reading_twice_gives_the_same_kinds(client: TestClient, engine: Engine) -> None:
    case_id, _ = _handed_off(client, engine)
    assert _packets(client, case_id) == _packets(client, case_id)


def test_ac4_every_sent_packet_gets_kinds_first_hand_off_and_resubmission(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)
    client.post(f"/cases/{case_id}/simulate-decision", json={"decision": "PENDED"}, headers=ME)
    more = {"additional_information": "Synthetic addendum for the insurer."}
    assert client.post(f"/cases/{case_id}/resubmit", json=more, headers=ME).status_code == 200
    sent = _packets(client, case_id)
    assert len(sent) == 2
    for item in sent:
        assert _kinds(item, "J9271") == KEYTRUDA_KINDS


def test_edge_a_criterion_id_not_in_the_criteria_file_has_no_kind(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _handed_off(client, engine)

    def retire(packet: dict[str, Any]) -> None:
        drug = next(d for d in packet["drugs"] if d["hcpcs"] == "J9271")
        next(c for c in drug["criteria"] if c["criterion_id"] == "I.B")["criterion_id"] = (
            "I.Z-retired"
        )

    _rewrite_stored_packet(engine, case_id, retire)
    (sent,) = _packets(client, case_id)
    drug = next(d for d in sent["packet"]["drugs"] if d["hcpcs"] == "J9271")
    retired = next(c for c in drug["criteria"] if c["criterion_id"] == "I.Z-retired")
    assert "kind" not in retired
    # The rules still in the file keep theirs.
    assert {c["criterion_id"]: c.get("kind") for c in drug["criteria"]} == {
        "II.U.1-stage": "criterion",
        "II.U.1-drivers": "criterion",
        "II.U.1.c": "criterion",
        "I.Z-retired": None,
    }


def test_edge_a_criterion_whose_criteria_file_is_gone_has_no_kind_and_the_read_still_works(
    client: TestClient, engine: Engine
) -> None:
    """Every key that could name the criteria file points at one that doesn't exist: the case's
    drug row (policy and drug), the packet's drug and the citations' document."""
    case_id, _ = _handed_off(client, engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE case_drugs SET policy_id = 'synthetic-retired-policy',"
                " drug_id = 'synthetic-retired-drug' WHERE case_id = :c AND hcpcs = 'J9271'"
            ),
            {"c": case_id},
        )

    def orphan(packet: dict[str, Any]) -> None:
        drug = next(d for d in packet["drugs"] if d["hcpcs"] == "J9271")
        drug["drug_id"] = "synthetic-retired-drug"
        for c in drug["criteria"]:
            if c["policy_citation"]:
                c["policy_citation"]["document_id"] = "synthetic-retired-policy"

    _rewrite_stored_packet(engine, case_id, orphan)
    r = client.get(f"/cases/{case_id}/packets")
    assert r.status_code == 200, r.text
    (sent,) = r.json()
    drug = next(d for d in sent["packet"]["drugs"] if d["hcpcs"] == "J9271")
    assert len(drug["criteria"]) == 4
    assert all("kind" not in c for c in drug["criteria"])


def test_edge_a_case_with_no_packets_still_returns_an_empty_list(
    client: TestClient, engine: Engine
) -> None:
    from tests.integration.test_friendly_labels_api import _ready_case

    case_id = _ready_case(client, engine)
    assert _packets(client, case_id) == []
