"""Task 34 AC3: `drug_id` means the catalog drug ID everywhere, or null where no single catalog
drug applies, in the rows the code writes from now on:

- seeded approvals (`load_seed_approvals`): the catalog ID looked up from the code, never the
  lower-cased product name; a code the catalog doesn't know → null;
- drift alerts: `drug_id` null, the added codes in `codes` (`GET /cases/{id}/outbox`);
- every other outbox row: its drug's catalog ID and `codes` `[]`.

Cases run through the worker with FakeLlm (scripted verdicts); every patient is synthetic."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.db.seeds import SEEDS, load_seed_approvals
from tests.integration.test_api import ME, _run_worker
from tests.integration.test_drift_flow import CRC, _work
from tests.workflow.conftest import Verdict, order, verdicts

pytestmark = pytest.mark.integration


def _seeded_drugs(engine: Engine, case_id: str) -> dict[str, str | None]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT hcpcs, drug_id FROM case_drugs WHERE case_id = :c ORDER BY id"),
            {"c": case_id},
        ).all()
    return {r.hcpcs: r.drug_id for r in rows}


def _outbox(client: TestClient, case_id: str) -> list[dict[str, Any]]:
    r = client.get(f"/cases/{case_id}/outbox")
    assert r.status_code == 200, r.text
    body: list[dict[str, Any]] = r.json()
    return body


# ---- seeded approvals -----------------------------------------------------------------------


def test_ac3_seeded_drugs_store_the_catalog_drug_id_of_their_code(engine: Engine) -> None:
    seeded = load_seed_approvals(engine)
    assert _seeded_drugs(engine, seeded["demo-5"]) == {
        "J9263": "oxaliplatin",
        "J0640": "leucovorin",
        "J9190": "fluorouracil",
        "Q5107": "bevacizumab",  # was "mvasi" (the product name, lower-cased)
    }
    assert _seeded_drugs(engine, seeded["g6-keytruda-to-qlex"]) == {
        "J9045": "carboplatin",
        "J9305": "pemetrexed",
        "J9271": "pembrolizumab",  # was "keytruda"
    }


def test_ac3_seeded_drugs_keep_their_product_name_in_product(engine: Engine) -> None:
    seeded = load_seed_approvals(engine)
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT hcpcs, product, role FROM case_drugs WHERE case_id = :c ORDER BY id"),
            {"c": seeded["demo-5"]},
        ).all()
    assert [(r.hcpcs, r.product, r.role) for r in rows] == [
        ("J9263", "oxaliplatin", "seeded"),
        ("J0640", "leucovorin", "seeded"),
        ("J9190", "fluorouracil", "seeded"),
        ("Q5107", "Mvasi", "seeded"),
    ]


def test_edge_a_seeded_code_the_catalog_doesnt_know_gets_a_null_drug_id(
    engine: Engine, tmp_path: Path
) -> None:
    """Never the product name: a synthetic seed file with one code no catalog drug has."""
    seeds = tmp_path / "approvals.yaml"
    seeds.write_text(
        "approvals:\n"
        "  - scenario: demo-5\n"
        "    payer: uhc\n"
        "    plan: uhc-commercial\n"
        "    approved_on: 2026-08-05\n"
        "    drugs:\n"
        "      - {hcpcs: J9263, product: oxaliplatin}\n"
        "      - {hcpcs: J9998, product: Synthetic Mystery}\n"
        "regimen_changes: {}\n",
        encoding="utf-8",
    )
    seeded = load_seed_approvals(engine, seeds)
    assert _seeded_drugs(engine, seeded["demo-5"]) == {"J9263": "oxaliplatin", "J9998": None}


def test_edge_seeding_twice_keeps_the_catalog_ids(engine: Engine) -> None:
    first = load_seed_approvals(engine)
    load_seed_approvals(engine, SEEDS)
    assert _seeded_drugs(engine, first["demo-5"])["Q5107"] == "bevacizumab"
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM case_drugs")).scalar_one() == 7


# ---- drift alerts ---------------------------------------------------------------------------


def test_ac3_a_new_drug_drift_alert_has_no_drug_id_and_lists_the_added_code(
    client: TestClient, engine: Engine
) -> None:
    approved = load_seed_approvals(engine)["demo-5"]
    client.post(
        "/simulation/regimen-change", json={"case_id": approved, "preset": "demo-5"}, headers=ME
    )
    _work(engine, {"criterion_eval": [verdicts(CRC)]})
    (alert,) = _outbox(client, approved)
    assert alert["kind"] == "drift_alert"
    assert alert["drug_id"] is None
    assert alert["codes"] == ["J9206"]
    with engine.connect() as conn:  # stored that way, not only shown
        row = conn.execute(
            text("SELECT drug_id, codes FROM outbox WHERE case_id = :c"), {"c": approved}
        ).one()
    assert (row.drug_id, row.codes) == (None, ["J9206"])


def test_ac3_a_product_code_change_drift_alert_lists_the_new_code(
    client: TestClient, engine: Engine
) -> None:
    approved = load_seed_approvals(engine)["g6-keytruda-to-qlex"]
    client.post(
        "/simulation/regimen-change",
        json={"case_id": approved, "preset": "g6-keytruda-to-qlex"},
        headers=ME,
    )
    _work(engine, {"criterion_eval": [verdicts({"I.B": Verdict("not_met")})]})
    (alert,) = _outbox(client, approved)
    assert (alert["kind"], alert["drug_id"], alert["codes"]) == ("drift_alert", None, ["J9277"])


def test_ac3_a_plan_change_drift_alert_lists_the_codes_the_drift_result_holds(
    client: TestClient, engine: Engine
) -> None:
    """A plan change drifts with `added` = every code of the new order, sorted (the drift check
    before Task 34 stored them comma-joined), so `codes` holds them all."""
    approved = load_seed_approvals(engine)["demo-5"]
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE approvals SET plan_id = 'aetna-commercial' WHERE case_id = :c"),
            {"c": approved},
        )
    body = {"case_id": approved, "hcpcs": ["J9263", "J0640", "J9190", "Q5107"]}
    client.post("/simulation/regimen-change", json=body, headers=ME)
    _work(engine, {"criterion_eval": [verdicts(CRC)]})
    (alert,) = _outbox(client, approved)
    assert alert["drug_id"] is None
    assert alert["codes"] == ["J0640", "J9190", "J9263", "Q5107"]


# ---- other outbox rows ----------------------------------------------------------------------


def test_ac3_a_document_request_keeps_its_catalog_drug_id_and_has_no_codes(
    client: TestClient, engine: Engine
) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-2"), headers=ME).json()["case_id"]
    _run_worker(
        engine,
        {
            "criterion_eval": [
                verdicts({"II.H": Verdict("missing_evidence"), "I.B": Verdict("not_met")})
            ],
            "doc_request": ['{"subject": "MSI result needed", "body": "Please send the MSI."}'],
        },
    )
    (draft,) = _outbox(client, case_id)
    assert draft["kind"] == "document_request"
    assert draft["drug_id"] == "pembrolizumab"
    assert draft["codes"] == []


def test_ac3_a_care_team_note_keeps_its_catalog_drug_id_and_has_no_codes(
    client: TestClient, engine: Engine
) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-3"), headers=ME).json()["case_id"]
    _run_worker(
        engine,
        {
            "criterion_eval": [
                verdicts(
                    {
                        "DSC-crc": Verdict("met", [("dx-crc", "code.text")]),
                        "PPC-intolerance": Verdict("not_met"),
                        "PPC-attestation": Verdict("not_met"),
                    }
                )
            ],
            "care_team_note": ['{"subject": "Criteria not met", "body": "Reasons."}'],
        },
    )
    (note,) = _outbox(client, case_id)
    assert note["kind"] == "care_team_note"
    assert note["drug_id"] == "bevacizumab"
    assert note["codes"] == []
