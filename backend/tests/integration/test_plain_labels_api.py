"""Task 21 AC1: `GET /cases/{id}` returns each criterion result's plain name as `plain_label`.

The name comes from `config/criteria-labels.yaml`, looked up by the drug's `policy_id` and the
result's `criterion_id`. No entry gives `plain_label: null`, never an error.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import REPO_ROOT, Settings, load_criteria_labels, load_settings
from app.main import create_app
from tests.integration.test_api import ME, _run_worker
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import order, verdicts

pytestmark = pytest.mark.integration

COMMITTED_LABELS = REPO_ROOT / "config" / "criteria-labels.yaml"
ONLY_ONE_LABEL = 'aetna-cpb-0890:\n  II.U.1.c: "Given with pemetrexed and a platinum drug"\n'


def _client_with_labels(migrated_db_url: str, tmp_path: Path, labels_yaml: str) -> TestClient:
    path = tmp_path / "criteria-labels.yaml"
    path.write_text(labels_yaml, encoding="utf-8")
    base = load_settings(env={"DATABASE_URL": migrated_db_url})
    settings = Settings(
        **{**base.__dict__, "log_file": tmp_path / "app.jsonl", "criteria_labels_file": path}
    )
    return TestClient(create_app(settings))


def _ready_case(client: TestClient, engine: Engine) -> str:
    case_id: str = client.post("/events/ehr-order", json=order("demo-1"), headers=ME).json()[
        "case_id"
    ]
    _run_worker(engine, {"criterion_eval": [verdicts(DEMO1)]})
    return case_id


def _results(detail: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [(d, r) for d in detail["drugs"] for r in d["results"]]


def test_ac1_case_detail_returns_the_plain_label_for_every_result(
    client: TestClient, engine: Engine
) -> None:
    labels = load_criteria_labels(COMMITTED_LABELS)
    case_id = _ready_case(client, engine)
    response = client.get(f"/cases/{case_id}")
    assert response.status_code == 200
    pairs = _results(response.json())
    assert pairs, "demo-1 should have criterion results"
    for drug, result in pairs:
        expected = labels[drug["policy_id"]][result["criterion_id"]]
        assert result["plain_label"] == expected, result["criterion_id"]


def test_ac1_plain_label_does_not_replace_the_policy_wording(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)
    for _, result in _results(client.get(f"/cases/{case_id}").json()):
        assert result["criterion_text"], "the policy's own wording is still returned"
        assert result["plain_label"] != result["criterion_text"]


def test_ac1_unknown_criterion_id_gives_null_not_an_error(
    engine: Engine, migrated_db_url: str, tmp_path: Path
) -> None:
    client = _client_with_labels(migrated_db_url, tmp_path, ONLY_ONE_LABEL)
    case_id = _ready_case(client, engine)
    response = client.get(f"/cases/{case_id}")
    assert response.status_code == 200
    by_id = {r["criterion_id"]: r for _, r in _results(response.json())}
    assert by_id["II.U.1.c"]["plain_label"] == "Given with pemetrexed and a platinum drug"
    others = [r for cid, r in by_id.items() if cid != "II.U.1.c"]
    assert others
    assert all("plain_label" in r and r["plain_label"] is None for r in others)


def test_ac1_unknown_policy_id_gives_null_not_an_error(
    engine: Engine, migrated_db_url: str, tmp_path: Path
) -> None:
    other_policy = 'uhc-oncology-medication:\n  DSC-crc: "An approved use for colorectal cancer"\n'
    client = _client_with_labels(migrated_db_url, tmp_path, other_policy)
    case_id = _ready_case(client, engine)
    response = client.get(f"/cases/{case_id}")
    assert response.status_code == 200
    pairs = _results(response.json())
    assert pairs
    assert all("plain_label" in r and r["plain_label"] is None for _, r in pairs)


def test_ac1_policy_id_missing_from_the_labels_file_after_the_run_gives_null(
    client: TestClient, engine: Engine
) -> None:
    case_id = _ready_case(client, engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE case_drugs SET policy_id = 'no-such-policy' WHERE case_id = :id"),
            {"id": case_id},
        )
    response = client.get(f"/cases/{case_id}")
    assert response.status_code == 200
    pairs = _results(response.json())
    assert pairs
    assert all(r["plain_label"] is None for _, r in pairs)
