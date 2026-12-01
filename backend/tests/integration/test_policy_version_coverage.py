"""Task 35 AC4: the registry coverage matrix (`GET /registry/coverage`) marks a plan × drug whose
rules were reviewed against a different policy version than the registry now records.
Synthetic policy files and register in tmp_path, the real sync, test database only."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.registry.catalog import load_catalog
from app.registry.fingerprint import document_fingerprint
from app.registry.sources import load_sources
from app.registry.sync import sync_registry

pytestmark = pytest.mark.integration

CATALOG = """
payers:
  - id: aetna
    name: Aetna
    plans: [{id: aetna-commercial, plan_type: commercial, name: Aetna Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}]
  - id: bevacizumab
    drug_class: VEGF inhibitor
    role: target
    products: [{name: Avastin, hcpcs: J9035}]
  - id: nivolumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Opdivo, hcpcs: J9299}]
documents:
  - {id: doc-changed, file: changed.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-same, file: same.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-no-rules, file: norules.html, payer: aetna, doc_type: criteria_policy, format: html}
coverage:
  - {plan: aetna-commercial, drug: pembrolizumab, document: doc-changed}
  - {plan: aetna-commercial, drug: bevacizumab, document: doc-same}
  - {plan: aetna-commercial, drug: nivolumab, document: doc-no-rules}
"""

QUOTE = "Must be MSI-H for this drug to be covered."
HTML = f"<html><body><main><h2>Policy</h2><p>{QUOTE}</p></main></body></html>"
REVIEWED = "Last review 10/27/2026"
NOW = "Last review 03/01/2027"


def _criteria_yaml(policy_id: str, drug: str, hcpcs: str, policy_version: str) -> str:
    return f"""
policy_id: {policy_id}
payer: aetna
plan_types: [commercial]
drug: {drug}
hcpcs: [{hcpcs}]
policy_version: "{policy_version}"
as_of: 2026-11-29
source_url: https://x.test/{policy_id}
reviewed_by: maitri
reviewed_on: 2026-11-30
indications:
  - id: crc
    label: CRC
    applies_when: {{cancer: crc, single_agent: true}}
    criteria:
      - {{id: c1, text: "{QUOTE}", section: Policy, evidence_needed: [biomarker:MSI]}}
"""


def _workspace(root: Path, *, changed_version: str, same_version: str) -> dict[str, Path]:
    policies, criteria, pa = root / "policies", root / "criteria", root / "pa"
    for d in (policies, criteria, pa):
        d.mkdir(exist_ok=True)
    for name in ("changed.html", "same.html", "norules.html"):
        (policies / name).write_text(HTML, encoding="utf-8")
    sha = document_fingerprint(policies / "changed.html", "html")
    rows = [
        f"| Changed policy | `changed.html` | {changed_version} | https://x.test/c | 2026-12-01 | `{sha}` |",
        f"| Same policy | `same.html` | {same_version} | https://x.test/s | 2026-12-01 | `{sha}` |",
        f"| No rules | `norules.html` | v9 | https://x.test/n | 2026-12-01 | `{sha}` |",
    ]
    (root / "sources.md").write_text(
        "| Document | Local file | Version | URL | Retrieved | SHA-256 |\n|---|---|---|---|---|---|\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )
    (root / "payers.yaml").write_text(CATALOG, encoding="utf-8")
    (criteria / "doc-changed--pembrolizumab.yaml").write_text(
        _criteria_yaml("doc-changed", "pembrolizumab", "J9271", REVIEWED), encoding="utf-8"
    )
    (criteria / "doc-same--bevacizumab.yaml").write_text(
        _criteria_yaml("doc-same", "bevacizumab", "J9035", REVIEWED), encoding="utf-8"
    )
    return {"root": root, "policies": policies, "criteria": criteria, "pa": pa}


def _sync(ws: dict[str, Path], engine: Engine) -> None:
    report = sync_registry(
        engine,
        catalog=load_catalog(ws["root"] / "payers.yaml"),
        sources=load_sources(ws["root"] / "sources.md"),
        policies_dir=ws["policies"],
        criteria_dir=ws["criteria"],
        pa_requirements_dir=ws["pa"],
        demo_allow_unreviewed_criteria=False,
    )
    assert report.criteria == {
        "doc-changed--pembrolizumab": "active",
        "doc-same--bevacizumab": "active",
    }, "a version change warns only; it never refuses the rules"


def _rows(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/registry/coverage")
    assert response.status_code == 200
    return {r["drug_id"]: r for r in response.json()}


def test_ac4_coverage_marks_a_plan_drug_reviewed_against_a_different_version(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    _sync(_workspace(tmp_path, changed_version=NOW, same_version=REVIEWED), engine)
    row = _rows(client)["pembrolizumab"]
    assert row["version"] == NOW
    assert row["reviewed_version"] == REVIEWED
    assert row["version_changed"] is True


def test_ac4_coverage_does_not_mark_a_plan_drug_whose_version_is_unchanged(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    _sync(_workspace(tmp_path, changed_version=NOW, same_version=REVIEWED), engine)
    row = _rows(client)["bevacizumab"]
    assert row["version"] == REVIEWED
    assert row["reviewed_version"] == REVIEWED
    assert row["version_changed"] is False


def test_ac4_ac6_whitespace_only_difference_is_not_marked(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    spaced = "Last review   10/27/2026"
    _sync(_workspace(tmp_path, changed_version=NOW, same_version=spaced), engine)
    row = _rows(client)["bevacizumab"]
    assert row["reviewed_version"] == REVIEWED
    assert row["version_changed"] is False


def test_ac4_edge_plan_drug_with_no_rules_file_is_not_marked(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    _sync(_workspace(tmp_path, changed_version=NOW, same_version=REVIEWED), engine)
    row = _rows(client)["nivolumab"]
    assert row["criteria_status"] is None
    assert row["reviewed_version"] is None
    assert row["version_changed"] is False


def test_ac4_resync_after_the_register_catches_up_clears_the_mark(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    _sync(_workspace(tmp_path, changed_version=NOW, same_version=REVIEWED), engine)
    assert _rows(client)["pembrolizumab"]["version_changed"] is True
    _sync(_workspace(tmp_path, changed_version=REVIEWED, same_version=REVIEWED), engine)
    assert _rows(client)["pembrolizumab"]["version_changed"] is False
