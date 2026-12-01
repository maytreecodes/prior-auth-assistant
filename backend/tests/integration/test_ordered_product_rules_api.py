"""Task 27 AC6: the packet and the case screen's data show no product rules for a
preferred-product order (G14, UHC FOLFOX + Mvasi), and the note is stored with the drug's other
notes. A non-preferred order (demo-3, Avastin) still stores its product rules. Through the API,
against the test Postgres, with FakeLlm; every patient is synthetic."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.integration.test_actions import _case, _stand_ins
from tests.integration.test_api import ME
from tests.workflow.conftest import Verdict, verdicts

pytestmark = pytest.mark.integration
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
DEMO3 = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
CARE_NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'
MVASI_NOTE = "Mvasi is the insurer's preferred product, so the preferred-product rules don't apply"


def _drug(detail: dict[str, Any], hcpcs: str) -> dict[str, Any]:
    return next(d for d in detail["drugs"] if d["hcpcs"] == hcpcs)


def test_ac6_case_detail_for_a_mvasi_order_has_no_product_rules_and_the_note(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["status"] == "READY_FOR_REVIEW"
    mvasi = _drug(detail, "Q5107")
    assert [r["kind"] for r in mvasi["results"] if r["kind"] == "product"] == []
    assert not any(r["criterion_id"].startswith("PPC-") for r in mvasi["results"])
    assert [r["criterion_id"] for r in mvasi["results"]] == ["DSC-crc"]
    assert mvasi["notes"].count(MVASI_NOTE) == 1
    assert MVASI_NOTE not in detail.get("reasons", [])  # not a blocker in the case header


def test_ac6_handoff_packet_for_a_mvasi_order_lists_no_product_rules(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(client, engine, tmp_path, "g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    (stand_in,) = _stand_ins(client, case_id)
    tick = client.post(
        f"/cases/{case_id}/nccn-confirmations", json={"result_id": stand_in["id"]}, headers=ME
    )
    assert tick.status_code == 200
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 200
    with engine.connect() as conn:
        packet = conn.execute(
            text("SELECT packet FROM submissions WHERE case_id = :c"), {"c": case_id}
        ).scalar_one()
    mvasi = next(d for d in packet["drugs"] if d["hcpcs"] == "Q5107")
    assert [c["criterion_id"] for c in mvasi["criteria"]] == ["DSC-crc"]
    sent = client.get(f"/cases/{case_id}/packets").json()
    (entry,) = sent
    sent_mvasi = next(d for d in entry["packet"]["drugs"] if d["hcpcs"] == "Q5107")
    assert not any(c["criterion_id"].startswith("PPC-") for c in sent_mvasi["criteria"])


def test_ac6_a_non_preferred_avastin_order_still_stores_its_product_rules_and_no_note(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = _case(
        client,
        engine,
        tmp_path,
        "demo-3",
        {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [CARE_NOTE]},
    )
    detail = client.get(f"/cases/{case_id}").json()
    avastin = _drug(detail, "J9035")
    product = {r["criterion_id"]: r["status"] for r in avastin["results"] if r["kind"] == "product"}
    assert product == {
        "PPC-intolerance": "not_met",
        "PPC-attestation": "missing_evidence",
    }  # Task 29
    assert not any("preferred product" in n for n in avastin["notes"])
