"""The REST API (design §12) against the test Postgres."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url, text

from app.adapters.llm.fake import FakeLlm
from app.config import Settings, load_settings
from app.db.case_store import DbRecorder
from app.main import create_app
from app.worker.loop import process_next_job
from app.workflow.deps import WorkflowDeps
from tests.integration.test_case_flow import CASE_TABLES, DEMO1
from tests.workflow.conftest import (
    Harness,
    Verdict,
    committed_criteria,
    order,
    register_row,
    unsigned_criteria_dir,
    verdicts,
)

pytestmark = pytest.mark.integration
ME = {"X-Acting-User": "maitri"}


@pytest.fixture
def engine(clean_engine: Engine) -> Iterator[Engine]:
    with clean_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(CASE_TABLES)} CASCADE"))
    yield clean_engine


@pytest.fixture
def client(engine: Engine, migrated_db_url: str, tmp_path: Any) -> TestClient:
    settings = load_settings(env={"DATABASE_URL": migrated_db_url})
    settings = Settings(**{**settings.__dict__, "log_file": tmp_path / "app.jsonl"})
    return TestClient(create_app(settings))


def _run_worker(engine: Engine, script: dict[str, list[object]]) -> None:
    base = Harness(FakeLlm(script)).deps()  # type: ignore[arg-type]
    deps = WorkflowDeps(**{**base.__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps)


def test_new_event_is_202_and_a_duplicate_returns_the_same_case_g13(client: TestClient) -> None:
    first = client.post("/events/ehr-order", json=order("demo-1"), headers=ME)
    assert first.status_code == 202
    again = client.post("/events/ehr-order", json=order("demo-1"), headers=ME)
    assert again.status_code == 200
    assert again.json()["case_id"] == first.json()["case_id"]
    assert again.json()["duplicate"] is True


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.pop("event_id"),
        lambda e: e.update(drugs=[]),
        lambda e: e.update(ordered_on="not-a-date"),
        lambda e: e.update(event_id="has spaces"),
        lambda e: e.update(unexpected="x"),
    ],
)
def test_invalid_events_are_422(
    client: TestClient, mutate: Callable[[dict[str, Any]], Any]
) -> None:
    event = order("demo-1")
    mutate(event)
    assert client.post("/events/ehr-order", json=event, headers=ME).status_code == 422


@pytest.mark.parametrize(("headers", "code"), [({}, 401), ({"X-Acting-User": "mallory"}, 403)])
def test_writes_need_a_known_acting_user(
    client: TestClient, headers: dict[str, str], code: int
) -> None:
    assert (
        client.post("/events/ehr-order", json=order("demo-1"), headers=headers).status_code == code
    )


def test_users_list_for_the_acting_as_picker(client: TestClient) -> None:
    users = client.get("/users").json()
    assert {"id": "maitri", "name": "Maitri", "role": "coordinator"} in users


def test_queue_and_case_detail_after_the_worker_ran(client: TestClient, engine: Engine) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    _run_worker(engine, {"criterion_eval": [verdicts(DEMO1)]})
    queue = client.get("/cases").json()
    (row,) = queue
    assert row["id"] == case_id
    assert row["status"] == "READY_FOR_REVIEW"
    assert row["payer"] == "aetna"
    assert "Keytruda" in row["products"]
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["plan_in_program"] is True
    assert "confirm against the member's benefit document" in detail["plan_note"]  # FR-12
    pembro = next(d for d in detail["drugs"] if d["drug_id"] == "pembrolizumab")
    met = next(r for r in pembro["results"] if r["criterion_id"] == "II.U.1.c")
    assert met["policy_citation"]["document_id"] == "aetna-cpb-0890"
    assert met["policy_citation"]["version"]
    assert met["chart_citations"]
    assert detail["used_unreviewed_criteria"] is False  # signed off by Maitri (PR #9)


def test_queue_can_be_filtered_by_status(client: TestClient, engine: Engine) -> None:
    client.post("/events/ehr-order", json=order("demo-4"), headers=ME)
    _run_worker(engine, {})
    assert [
        c["status"] for c in client.get("/cases", params={"status": "NO_PA_REQUIRED"}).json()
    ] == ["NO_PA_REQUIRED"]
    assert client.get("/cases", params={"status": "READY_FOR_REVIEW"}).json() == []
    assert client.get("/cases", params={"status": "NOT_A_STATUS"}).status_code == 422


def test_audit_trail_lists_steps_and_transitions_in_order(
    client: TestClient, engine: Engine
) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    _run_worker(engine, {"criterion_eval": [verdicts(DEMO1)]})
    audit = client.get(f"/cases/{case_id}/audit").json()
    assert [t["to_status"] for t in audit["transitions"]] == ["NEW", "CHECKING", "READY_FOR_REVIEW"]
    llm = next(s for s in audit["steps"] if s["node"] == "evaluate_criteria")
    assert (llm["provider"], llm["model"], llm["prompt_id"], llm["prompt_version"]) == (
        "fake",
        "fake-model",
        "criterion_eval",
        3,  # Task 8 AC10: criterion_eval v3 shows policy exceptions
    )
    assert llm["retrieved_chunk_ids"]  # Task 8 AC8: the chunks the citations name
    assert all(cid.startswith("aetna-cpb-0890#") for cid in llm["retrieved_chunk_ids"])
    assert audit["human_actions"] == []


def test_outbox_shows_drafts(client: TestClient, engine: Engine) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-2"), headers=ME).json()["case_id"]
    from tests.workflow.conftest import Verdict

    _run_worker(
        engine,
        {
            "criterion_eval": [
                verdicts({"II.H": Verdict("missing_evidence"), "I.B": Verdict("not_met")})
            ],
            "doc_request": ['{"subject": "MSI result needed", "body": "Please send it."}'],
        },
    )
    (draft,) = client.get(f"/cases/{case_id}/outbox").json()
    assert (draft["recipient"], draft["status"], draft["subject"]) == (
        "outside_lab",
        "draft",
        "MSI result needed",
    )


@pytest.mark.parametrize("path", ["/cases/nope", "/cases/nope/audit", "/cases/nope/outbox"])
def test_unknown_case_is_404(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_simulation_scenarios_list_the_five_demo_cases_first(client: TestClient) -> None:
    scenarios = client.get("/simulation/scenarios").json()
    assert [s["id"] for s in scenarios[:5]] == ["demo-1", "demo-2", "demo-3", "demo-4", "demo-5"]
    assert all(s["label_is_simulation"] for s in scenarios)
    assert {"payer", "plan", "drugs", "title", "patient_id"} <= set(scenarios[0])


def test_simulating_an_order_posts_a_real_event_with_a_fresh_id(client: TestClient) -> None:
    a = client.post("/simulation/ehr-order", json={"scenario_id": "demo-3"}, headers=ME)
    b = client.post("/simulation/ehr-order", json={"scenario_id": "demo-3"}, headers=ME)
    assert a.status_code == b.status_code == 202
    assert a.json()["case_id"] != b.json()["case_id"]  # each click is a new order
    assert a.json()["event"]["drugs"]


def test_resending_the_last_event_shows_no_duplicate(client: TestClient) -> None:
    a = client.post("/simulation/ehr-order", json={"scenario_id": "demo-1"}, headers=ME).json()
    again = client.post("/events/ehr-order", json=a["event"], headers=ME)
    assert again.status_code == 200 and again.json()["case_id"] == a["case_id"]


def test_custom_order_with_any_prepared_patient(client: TestClient) -> None:
    body = {"patient_id": order("spare-1")["patient_id"], "hcpcs": ["J9271"]}
    assert client.post("/simulation/ehr-order", json=body, headers=ME).status_code == 202


@pytest.mark.parametrize(
    "body",
    [
        {"scenario_id": "no-such"},
        {"patient_id": "no-such", "hcpcs": ["J9271"]},
        {},
        {"scenario_id": "demo-1", "patient_id": "x", "hcpcs": ["J9271"]},
    ],
)
def test_bad_simulation_requests_are_422(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/simulation/ehr-order", json=body, headers=ME).status_code == 422


def test_coverage_matrix(client: TestClient, engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO payers (id, name) VALUES ('aetna', 'Aetna')"))
        conn.execute(
            text(
                "INSERT INTO plans (id, payer_id, plan_type, name, supported)"
                " VALUES ('aetna-commercial', 'aetna', 'commercial', 'Aetna Commercial', true)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO drugs (id, drug_class, role) VALUES ('pembrolizumab', 'PD-1', 'target')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO policy_documents (id, payer_id, doc_type, title, version, url, retrieved,"
                " local_file, format, status) VALUES ('aetna-cpb-0890', 'aetna', 'criteria_policy',"
                " 'CPB 0890', 'Last review 10/27/2026', 'https://x', '2026-11-29', 'f', 'html', 'current')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO policy_coverage (plan_id, drug_id, document_id)"
                " VALUES ('aetna-commercial', 'pembrolizumab', 'aetna-cpb-0890')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO criteria_sets (id, document_id, file_path, file_sha256, status, active, unreviewed)"
                " VALUES ('aetna-cpb-0890--pembrolizumab', 'aetna-cpb-0890', 'f', :sha, 'refused_unreviewed', false, false)"
            ),
            {"sha": "0" * 64},
        )
    (row,) = client.get("/registry/coverage").json()
    assert row["plan_id"] == "aetna-commercial"
    assert row["drug_id"] == "pembrolizumab"
    assert row["version"] == "Last review 10/27/2026"
    assert row["criteria_status"] == "refused_unreviewed"
    assert row["reviewed_by"] is None and row["reviewed_on"] is None
    assert row["retrieved"] == "2026-11-29"


SENTINEL_NIM = "test-sentinel-nim-123"
SENTINEL_OPENROUTER = "test-sentinel-or-456"
SECRET_SETTING_NAMES = (
    "api_key",
    "NVIDIA_API_KEY",
    "OPENROUTER_API_KEY",
    "nvidia_api_key",
    "openrouter_api_key",
    "database_url",
    "DATABASE_URL",
)


def test_no_secret_ever_appears_in_responses(
    engine: Engine, migrated_db_url: str, tmp_path: Any
) -> None:
    settings = load_settings(
        env={
            "DATABASE_URL": migrated_db_url,
            "NVIDIA_API_KEY": SENTINEL_NIM,
            "OPENROUTER_API_KEY": SENTINEL_OPENROUTER,
        }
    )
    assert settings.nvidia_api_key is not None  # the sentinels really are loaded
    assert settings.nvidia_api_key.get_secret_value() == SENTINEL_NIM
    settings = Settings(**{**settings.__dict__, "log_file": tmp_path / "app.jsonl"})
    client = TestClient(create_app(settings))
    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    _run_worker(engine, {"criterion_eval": [verdicts(DEMO1)]})
    password = make_url(migrated_db_url).password
    secrets = [SENTINEL_NIM, SENTINEL_OPENROUTER, migrated_db_url]
    if password:
        secrets.append(f":{password}@")
    paths = [
        "/health",
        "/users",
        "/simulation/scenarios",
        "/cases",
        f"/cases/{case_id}",
        f"/cases/{case_id}/audit",
        f"/cases/{case_id}/outbox",
        "/registry/coverage",
        "/logs",
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        body = response.text
        for secret in secrets:
            assert secret not in body, path
        for name in SECRET_SETTING_NAMES:
            assert name not in body, (path, name)
        assert "nvapi-" not in body and "sk-or-" not in body and "priorauth:priorauth" not in body


def _spare() -> str:
    pid: str = order("spare-1")["patient_id"]  # type: ignore[assignment]
    return pid


@pytest.mark.parametrize("codes", [[""], ["J9271J9271J9271"], []])
def test_bad_custom_codes_are_422_not_500(client: TestClient, codes: list[str]) -> None:
    body = {"patient_id": _spare(), "hcpcs": codes}
    assert client.post("/simulation/ehr-order", json=body, headers=ME).status_code == 422


def test_simulation_needs_an_acting_user(client: TestClient) -> None:
    assert client.post("/simulation/ehr-order", json={"scenario_id": "demo-1"}).status_code == 401


def test_a_scenario_without_a_treatment_plan_is_422(client: TestClient) -> None:
    assert (
        client.post(
            "/simulation/ehr-order", json={"scenario_id": "spare-1"}, headers=ME
        ).status_code
        == 422
    )


def test_scenarios_use_their_scripted_order_date_custom_orders_use_today(
    client: TestClient,
) -> None:
    from datetime import UTC, datetime

    scenario = client.post(
        "/simulation/ehr-order", json={"scenario_id": "g6-keytruda-to-qlex"}, headers=ME
    )
    assert scenario.json()["event"]["ordered_on"] == "2026-06-01"
    custom = client.post(
        "/simulation/ehr-order", json={"patient_id": _spare(), "hcpcs": ["J9271"]}, headers=ME
    )
    assert custom.json()["event"]["ordered_on"] == datetime.now(UTC).date().isoformat()


def test_a_malformed_chart_order_is_a_clear_error_not_a_crash() -> None:
    from app.api.simulation import order_from_bundle

    broken = {"entry": [{"resource": {"resourceType": "MedicationRequest", "id": "x"}}]}
    with pytest.raises(ValueError, match="MedicationRequest/x"):
        order_from_bundle(broken)


def test_simulated_orders_are_logged_without_patient_details(client: TestClient) -> None:
    from structlog.testing import capture_logs

    with capture_logs() as logs:
        client.post("/simulation/ehr-order", json={"scenario_id": "demo-1"}, headers=ME)
    (line,) = [e for e in logs if e["event"] == "simulated_ehr_order"]
    assert set(line) <= {"event", "log_level", "case_id", "duplicate", "actor", "scenario_id"}


def test_case_detail_shows_unreviewed_criteria_used_with_the_demo_switch_on(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    case_id = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()["case_id"]
    harness = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1)]}),  # type: ignore[arg-type]
        demo=True,
        criteria_dir=unsigned_criteria_dir(tmp_path / "criteria"),
    )
    deps = WorkflowDeps(**{**harness.deps().__dict__, "recorder": DbRecorder(engine)})
    assert process_next_job(engine, lambda: deps)
    detail = client.get(f"/cases/{case_id}").json()
    assert detail["used_unreviewed_criteria"] is True
    pembro = next(d for d in detail["drugs"] if d["drug_id"] == "pembrolizumab")
    assert pembro["unreviewed_criteria"] is True


def test_case_detail_results_carry_caution_and_chunk_citations(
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
            "care_team_note": ['{"subject": "s", "body": "b"}'],
        },
    )
    detail = client.get(f"/cases/{case_id}").json()
    bev = next(d for d in detail["drugs"] if d["drug_id"] == "bevacizumab")
    results = {r["criterion_id"]: r for r in bev["results"]}
    for r in results.values():
        assert "caution" in r  # null or the reviewer's text
    uhc = committed_criteria()["uhc-oncology-medication--bevacizumab"]
    caution = next(c.caution for c in uhc.all_criteria() if c.id == "PPC-intolerance")
    assert caution and results["PPC-intolerance"]["caution"] == caution
    assert results["DSC-crc"]["caution"] is None
    policy = results["PPC-intolerance"]["policy_citation"]
    assert policy["chunk_ids"]
    assert policy["url"] == register_row("uhc-oncology-medication").url


def test_simulation_scenarios_carry_the_cancer_and_the_expected_path(client: TestClient) -> None:
    scenarios = {s["id"]: s for s in client.get("/simulation/scenarios").json()}
    for case_id in ("demo-1", "demo-2", "demo-3", "demo-4", "demo-5"):
        assert scenarios[case_id]["cancer"], case_id
        assert scenarios[case_id]["expected_path"], case_id
    assert scenarios["demo-1"]["expected_path"] == "Ready for review"
    assert scenarios["demo-2"]["expected_path"].startswith("Needs documents")
    assert scenarios["demo-3"]["expected_path"].startswith("Not met")
    assert scenarios["demo-4"]["expected_path"].startswith("No PA required")
    assert "drift" in scenarios["demo-5"]["expected_path"].lower()
    others = [s for cid, s in scenarios.items() if not cid.startswith("demo-")]
    assert others
    assert all(s["expected_path"] is None for s in others)
