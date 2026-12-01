"""Task 28 through the worker and the API, against the test Postgres, with a FakeLlm that has no
scripted reply (any model call fails). An order with an unsupported code stores one drug row per
code: the known drugs with their PA answers, each unsupported code with `drug_id` null, role
`unsupported`, `pa_required` null and outcome NEEDS_HUMAN_REVIEW. Synthetic patients only."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.adapters.llm.fake import FakeLlm
from app.db.case_store import DbRecorder, accept_event, load_case
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from tests.integration.test_api import ME
from tests.workflow.conftest import Harness, order

pytestmark = pytest.mark.integration

UNSUPPORTED_NOTE = "this drug isn't supported yet, so no PA answer or rules check"
NOT_CHECKED_NOTE = "not checked: the order includes a drug that isn't supported"
OLD_HALT_PREFIX = "unsupported drug code(s):"


def _deps(engine: Engine, llm: FakeLlm) -> WorkflowDeps:
    base = Harness(llm).deps()
    return WorkflowDeps(**{**base.__dict__, "recorder": DbRecorder(engine)})


def _post(client: TestClient, body: dict[str, Any]) -> str:
    response = client.post("/events/ehr-order", json=body, headers=ME)
    assert response.status_code == 202
    case_id: str = response.json()["case_id"]
    return case_id


def _work(engine: Engine, llm: FakeLlm | None = None) -> FakeLlm:
    llm = llm or FakeLlm({})
    deps = _deps(engine, llm)
    assert process_next_job(engine, lambda: deps)
    return llm


def _g10(client: TestClient, engine: Engine) -> tuple[str, FakeLlm]:
    case_id = _post(client, order("g10-unsupported-drug"))
    llm = _work(engine)
    return case_id, llm


def _mixed_order() -> dict[str, Any]:
    """demo-1's patient (Aetna) with J9299 and Keytruda (J9271, PA required)."""
    return {
        **order("demo-1"),
        "event_id": "evt-t28-mixed",
        "drugs": [{"hcpcs": "J9299", "dose": None}, {"hcpcs": "J9271", "dose": None}],
    }


def _drug(detail: dict[str, Any], hcpcs: str) -> dict[str, Any]:
    rows = [d for d in detail["drugs"] if d["hcpcs"] == hcpcs]
    assert len(rows) == 1, f"{hcpcs}: {len(rows)} rows"
    return rows[0]


def _stored_rows(engine: Engine, case_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT drug_id, hcpcs, product, role, pa_required, pa_citation, outcome, notes"
                " FROM case_drugs WHERE case_id = :c ORDER BY id"
            ),
            {"c": case_id},
        ).mappings()
        return [dict(r) for r in rows]


# ---- AC2: the stored unsupported row -------------------------------------------------------


def test_ac2_g10_stores_the_unsupported_code_as_a_drug_row(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _g10(client, engine)
    rows = {r["hcpcs"]: r for r in _stored_rows(engine, case_id)}
    assert sorted(rows) == ["J9045", "J9299", "J9305"]
    nivo = rows["J9299"]
    assert nivo["drug_id"] is None
    assert nivo["role"] == "unsupported"
    assert nivo["product"] == "J9299"
    assert nivo["pa_required"] is None
    assert nivo["pa_citation"] is None
    assert nivo["outcome"] == "NEEDS_HUMAN_REVIEW"
    assert list(nivo["notes"]) == [UNSUPPORTED_NOTE]


# ---- AC1 + AC3: the known drugs' stored answers ----------------------------------------------


def test_ac1_ac3_g10_stores_the_known_drugs_pa_answers_with_citations(
    client: TestClient, engine: Engine
) -> None:
    case_id, llm = _g10(client, engine)
    rows = {r["hcpcs"]: r for r in _stored_rows(engine, case_id)}
    for code, drug_id in (("J9045", "carboplatin"), ("J9305", "pemetrexed")):
        assert rows[code]["drug_id"] == drug_id
        assert rows[code]["pa_required"] is False
        assert rows[code]["pa_citation"] is not None
        assert rows[code]["outcome"] == "NO_PA_REQUIRED"
    assert llm.calls == []


def test_ac3_target_needing_pa_is_stored_pa_needed_not_checked_with_no_criteria(
    client: TestClient, engine: Engine
) -> None:
    case_id = _post(client, _mixed_order())
    llm = _work(engine)
    assert llm.calls == []
    detail = client.get(f"/cases/{case_id}").json()
    keytruda = _drug(detail, "J9271")
    assert keytruda["drug_id"] == "pembrolizumab"
    assert keytruda["pa_required"] is True
    assert keytruda["pa_citation"] is not None
    assert keytruda["pa_citation"]["document_id"]
    assert keytruda["results"] == []
    assert keytruda["outcome"] == "NEEDS_HUMAN_REVIEW"
    assert keytruda["notes"] == [NOT_CHECKED_NOTE]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM criterion_results")).scalar_one() == 0


# ---- AC4: case status and header through the API ---------------------------------------------


def test_ac4_case_detail_is_needs_human_review_with_a_plain_blocker(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _g10(client, engine)
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["status"] == "NEEDS_HUMAN_REVIEW"
    assert detail["reasons"] == [f"J9299: {UNSUPPORTED_NOTE}"]
    assert not any(r.startswith(OLD_HALT_PREFIX) for r in detail["reasons"])
    nivo = _drug(detail, "J9299")
    assert (nivo["drug_id"], nivo["role"], nivo["product"], nivo["pa_required"]) == (
        None,
        "unsupported",
        "J9299",
        None,
    )
    assert nivo["results"] == []
    assert nivo["outcome"] == "NEEDS_HUMAN_REVIEW"


def test_ac4_queue_lists_the_case_with_its_products(client: TestClient, engine: Engine) -> None:
    case_id, _ = _g10(client, engine)
    (row,) = client.get("/cases").json()
    assert row["id"] == case_id
    assert row["status"] == "NEEDS_HUMAN_REVIEW"
    assert sorted(row["products"]) == sorted(["carboplatin", "pemetrexed", "J9299"])


def test_ac4_a_human_review_case_with_an_unsupported_drug_cannot_be_handed_off(
    client: TestClient, engine: Engine
) -> None:
    case_id = _post(client, _mixed_order())
    _work(engine)
    assert client.post(f"/cases/{case_id}/approve-handoff", headers=ME).status_code == 409


# ---- AC5: audit --------------------------------------------------------------------------------


def test_ac5_audit_records_the_unsupported_codes_and_the_known_decisions(
    client: TestClient, engine: Engine
) -> None:
    case_id, _ = _g10(client, engine)
    audit = client.get(f"/cases/{case_id}/audit").json()
    nodes = [s["node"] for s in audit["steps"]]
    split = next(s for s in audit["steps"] if s["node"] == "split_regimen")
    assert split["inputs"]["unsupported"] == ["J9299"]
    pa = [s for s in audit["steps"] if s["node"] == "pa_requirements"]
    assert len(pa) == 1, nodes
    decisions = pa[0]["inputs"]["decisions"]
    assert decisions["J9045"] is False and decisions["J9305"] is False
    assert decisions.get("J9299") is None
    assert "evaluate_criteria" not in nodes
    assert [t["to_status"] for t in audit["transitions"]] == [
        "NEW",
        "CHECKING",
        "NEEDS_HUMAN_REVIEW",
    ]
    assert UNSUPPORTED_NOTE in audit["transitions"][-1]["reason"]


# ---- AC6: no drafts ----------------------------------------------------------------------------


def test_ac6_no_drafts_for_g10_or_a_target_needing_pa(client: TestClient, engine: Engine) -> None:
    g10, _ = _g10(client, engine)
    mixed = _post(client, _mixed_order())
    _work(engine)
    assert client.get(f"/cases/{g10}/outbox").json() == []
    assert client.get(f"/cases/{mixed}/outbox").json() == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM outbox")).scalar_one() == 0


# ---- edge cases ------------------------------------------------------------------------------


def test_edge_every_code_unsupported_stores_only_unsupported_rows(
    client: TestClient, engine: Engine
) -> None:
    body = {
        **order("demo-1"),
        "event_id": "evt-t28-all-unsupported",
        "drugs": [{"hcpcs": "J9299"}, {"hcpcs": "XYZ"}],
    }
    case_id = _post(client, body)
    _work(engine)
    rows = _stored_rows(engine, case_id)
    assert sorted(r["hcpcs"] for r in rows) == ["J9299", "XYZ"]
    for r in rows:
        assert (r["drug_id"], r["role"], r["product"], r["pa_required"], r["outcome"]) == (
            None,
            "unsupported",
            r["hcpcs"],
            None,
            "NEEDS_HUMAN_REVIEW",
        )
    assert load_case(engine, case_id)["status"] == "NEEDS_HUMAN_REVIEW"


def test_edge_same_unsupported_code_twice_stores_one_row(
    client: TestClient, engine: Engine
) -> None:
    body = {
        **order("demo-1"),
        "event_id": "evt-t28-twice",
        "drugs": [{"hcpcs": "J9045"}, {"hcpcs": "J9299"}, {"hcpcs": " j9299 "}],
    }
    case_id = _post(client, body)
    _work(engine)
    codes = [r["hcpcs"] for r in _stored_rows(engine, case_id)]
    assert codes.count("J9299") == 1
    assert sorted(codes) == ["J9045", "J9299"]


def test_edge_same_order_event_twice_gives_one_case_with_one_set_of_rows(
    client: TestClient, engine: Engine
) -> None:
    event = EhrOrderEvent.model_validate(order("g10-unsupported-drug"))
    first, second = accept_event(engine, event), accept_event(engine, event)
    assert first.case_id == second.case_id and second.created is False
    _work(engine)
    assert not process_next_job(engine, lambda: _deps(engine, FakeLlm({})))  # one job only
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM cases")).scalar_one() == 1
    rows = _stored_rows(engine, first.case_id)
    assert sorted(r["hcpcs"] for r in rows) == ["J9045", "J9299", "J9305"]
    assert load_case(engine, first.case_id)["status"] == "NEEDS_HUMAN_REVIEW"
