"""Task 24 AC2 and AC5: the API names plans and policy documents the way the registry does.

- `plan_name` (from the `plans` table) on queue items, case detail, coverage rows and scenarios.
  A plan the registry doesn't know gives `plan_name: null`; the UI then shows the plan's ID.
- `document_title` (from `policy_documents.title`) on each drug's `pa_citation` and each result's
  `policy_citation` in case detail. A document the registry doesn't know gives `null`; the UI
  then shows "Insurer document".

Registry rows are inserted after the worker ran, so they can't change the evaluation itself.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.integration.test_api import ME, _run_worker, seed_coverage_row
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import order, verdicts

pytestmark = pytest.mark.integration

PLAN_NAME = "Aetna Commercial"
CPB_TITLE = "Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex)"
PA_LIST_TITLE = "Aetna participating provider precertification list"


def _ready_case(client: TestClient, engine: Engine) -> str:
    case_id: str = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()[
        "case_id"
    ]
    _run_worker(engine, {"criterion_eval": [verdicts(DEMO1)]})
    return case_id


def _seed_plan(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO payers (id, name) VALUES ('aetna', 'Aetna')"))
        conn.execute(
            text(
                "INSERT INTO plans (id, payer_id, plan_type, name, supported)"
                " VALUES ('aetna-commercial', 'aetna', 'commercial', :name, true)"
            ),
            {"name": PLAN_NAME},
        )


def _seed_documents(engine: Engine, titles: dict[str, str]) -> None:
    with engine.begin() as conn:
        for doc_id, title in titles.items():
            conn.execute(
                text(
                    "INSERT INTO policy_documents (id, payer_id, doc_type, title, version, url,"
                    " retrieved, local_file, format, status) VALUES (:id, NULL, 'criteria_policy',"
                    " :title, 'v', 'https://x', '2026-11-29', 'f', 'html', 'current')"
                ),
                {"id": doc_id, "title": title},
            )


def _citations(detail: dict[str, Any]) -> list[dict[str, Any]]:
    """Every PA-list citation and policy citation in a case detail."""
    out = [d["pa_citation"] for d in detail["drugs"] if d["pa_citation"]]
    out += [
        r["policy_citation"] for d in detail["drugs"] for r in d["results"] if r["policy_citation"]
    ]
    return out


# ---- AC5: plan_name ---------------------------------------------------------------------


def test_ac5_queue_items_carry_the_plan_name(client: TestClient, engine: Engine) -> None:
    case_id = _ready_case(client, engine)
    _seed_plan(engine)
    (row,) = client.get("/cases").json()
    assert row["id"] == case_id
    assert row["plan_id"] == "aetna-commercial"
    assert row["plan_name"] == PLAN_NAME


def test_ac5_case_detail_carries_the_plan_name(client: TestClient, engine: Engine) -> None:
    case_id = _ready_case(client, engine)
    _seed_plan(engine)
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["plan_id"] == "aetna-commercial"
    assert detail["plan_name"] == PLAN_NAME


def test_edge_plan_unknown_to_the_registry_gives_null_plan_name(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)
    _seed_plan(engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE cases SET plan_id = 'no-such-plan' WHERE id = :id"), {"id": case_id}
        )
    (row,) = client.get("/cases").json()
    assert "plan_name" in row and row["plan_name"] is None
    detail = client.get(f"/cases/{case_id}").json()
    assert "plan_name" in detail and detail["plan_name"] is None
    assert detail["plan_id"] == "no-such-plan"


def test_edge_case_without_a_plan_gives_null_plan_name(client: TestClient, engine: Engine) -> None:
    case_id = _ready_case(client, engine)
    _seed_plan(engine)
    with engine.begin() as conn:
        conn.execute(text("UPDATE cases SET plan_id = NULL WHERE id = :id"), {"id": case_id})
    (row,) = client.get("/cases").json()
    assert "plan_name" in row and row["plan_name"] is None
    assert client.get(f"/cases/{case_id}").json()["plan_name"] is None


def test_ac5_queue_filtered_by_status_still_carries_the_plan_name(
    client: TestClient, engine: Engine
) -> None:
    _ready_case(client, engine)
    _seed_plan(engine)
    rows = client.get("/cases", params={"status": "READY_FOR_REVIEW"}).json()
    assert [r["plan_name"] for r in rows] == [PLAN_NAME]


def test_ac5_coverage_rows_carry_the_plan_name(client: TestClient, engine: Engine) -> None:
    seed_coverage_row(engine)  # plan 'aetna-commercial' named 'Aetna Commercial'
    (row,) = client.get("/registry/coverage").json()
    assert row["plan_id"] == "aetna-commercial"
    assert row["plan_name"] == "Aetna Commercial"


def test_edge_coverage_title_that_is_only_the_document_id_is_null(
    client: TestClient, engine: Engine
) -> None:
    """Reviewer finding (main-session test): the registry sync stores the ID as the title when
    the source register has no entry; the Coverage page then shows "Insurer document"."""
    seed_coverage_row(engine)
    with engine.begin() as conn:
        conn.execute(text("UPDATE policy_documents SET title = id WHERE id = 'aetna-cpb-0890'"))
    (row,) = client.get("/registry/coverage").json()
    assert row["title"] is None
    assert row["document_id"] == "aetna-cpb-0890"


def test_ac5_scenarios_carry_the_plan_name(client: TestClient, engine: Engine) -> None:
    _seed_plan(engine)
    scenarios = client.get("/simulation/scenarios").json()
    demo1 = next(s for s in scenarios if s["id"] == "demo-1")
    assert demo1["plan"] == "aetna-commercial"
    assert demo1["plan_name"] == PLAN_NAME
    assert all("plan_name" in s for s in scenarios)


# ---- AC2: document_title ----------------------------------------------------------------


def test_ac2_pa_citation_carries_the_pa_list_title(client: TestClient, engine: Engine) -> None:
    case_id = _ready_case(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE, "aetna-cpb-0890": CPB_TITLE})
    detail = client.get(f"/cases/{case_id}").json()
    pa = [d["pa_citation"] for d in detail["drugs"] if d["pa_citation"]]
    assert pa, "demo-1's drugs should cite the PA list"
    for citation in pa:
        assert citation["document_id"] == "aetna-precert-list"
        assert citation["document_title"] == PA_LIST_TITLE


def test_ac2_policy_citation_carries_the_policy_title(client: TestClient, engine: Engine) -> None:
    case_id = _ready_case(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE, "aetna-cpb-0890": CPB_TITLE})
    detail = client.get(f"/cases/{case_id}").json()
    policy = [r["policy_citation"] for d in detail["drugs"] for r in d["results"]]
    assert policy and all(policy), "demo-1's results should all cite the policy"
    for citation in policy:
        assert citation["document_id"] == "aetna-cpb-0890"
        assert citation["document_title"] == CPB_TITLE
    assert all(c["document_id"] for c in _citations(detail))  # the ID is still returned


def test_edge_document_missing_from_the_registry_gives_null_title(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)
    _seed_documents(engine, {"aetna-precert-list": PA_LIST_TITLE})  # the policy isn't registered
    detail = client.get(f"/cases/{case_id}").json()
    citations = _citations(detail)
    assert citations
    for citation in citations:
        assert "document_title" in citation
        expected = PA_LIST_TITLE if citation["document_id"] == "aetna-precert-list" else None
        assert citation["document_title"] == expected, citation["document_id"]


def test_edge_empty_registry_gives_null_titles_not_an_error(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)
    response = client.get(f"/cases/{case_id}")
    assert response.status_code == 200
    citations = _citations(response.json())
    assert citations
    assert all("document_title" in c and c["document_title"] is None for c in citations)
