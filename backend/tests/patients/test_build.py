import json
from pathlib import Path

import pytest

from app.patients.build import (
    SYNTHETIC_TAG,
    OverlayError,
    apply_overlay,
    build_all,
    validate_bundle,
)
from app.patients.select import trim_bundle
from tests.patients.conftest import synthea_bundle

OVERLAY = """
case_id: demo-1
title: Aetna NSCLC, carboplatin + pemetrexed + pembrolizumab
expected_path: Ready for review
profile: {min_age: 40, max_age: 64}
coverage: {payer: aetna, plan: aetna-commercial, member_id: SYN-0001, plan_in_program: true}
conditions:
  - id: dx-lung
    icd10: C34.11
    display: Malignant neoplasm of upper lobe, right bronchus or lung
    onset: 2026-09-15
    stage: Stage IV
    histology: Adenocarcinoma (nonsquamous)
observations:
  - {id: egfr, biomarker: EGFR, value: EGFR mutation not detected, date: 2026-10-01}
  - {id: alk, biomarker: ALK, value: ALK rearrangement not detected, date: 2026-10-01}
documents:
  - {id: path-note, kind: pathology, date: 2026-10-01, text: "Adenocarcinoma of the lung, nonsquamous."}
medication_statements: []
order:
  ordered_on: 2026-11-28
  drugs:
    - {id: mr-carbo, drug: carboplatin, hcpcs: J9045, dose: AUC 5 IV every 3 weeks}
    - {id: mr-pem, drug: pemetrexed, hcpcs: J9305, dose: 500 mg/m2 IV every 3 weeks}
    - {id: mr-pembro, drug: pembrolizumab, hcpcs: J9271, dose: 200 mg IV every 3 weeks}
"""


def _base() -> dict:  # type: ignore[type-arg]
    return trim_bundle(synthea_bundle("aaaa", "1970-03-01"))


def _overlay(tmp_path: Path, text: str = OVERLAY) -> Path:
    path = tmp_path / "demo-1.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _resources(bundle: dict, kind: str) -> list[dict]:  # type: ignore[type-arg]
    return [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == kind]


def test_overlay_adds_coverage_condition_observations_documents_and_orders(tmp_path: Path) -> None:
    bundle = apply_overlay(_base(), _overlay(tmp_path))
    (coverage,) = _resources(bundle, "Coverage")
    assert coverage["class"][0]["value"] == "aetna-commercial"
    assert coverage["payor"][0]["display"] == "aetna"
    ext = {e["url"]: e.get("valueBoolean", e.get("valueString")) for e in coverage["extension"]}
    assert ext["urn:prior-auth-prototype:plan-in-program"] is True
    cancer = next(c for c in _resources(bundle, "Condition") if c["id"] == "aaaa-dx-lung")
    assert cancer["code"]["coding"][0] == {
        "system": "http://hl7.org/fhir/sid/icd-10-cm",
        "code": "C34.11",
        "display": "Malignant neoplasm of upper lobe, right bronchus or lung",
    }
    assert cancer["stage"][0]["summary"]["text"] == "Stage IV"
    egfr = next(o for o in _resources(bundle, "Observation") if o["id"] == "aaaa-egfr")
    assert egfr["valueCodeableConcept"]["text"] == "EGFR mutation not detected"
    (doc,) = _resources(bundle, "DocumentReference")
    assert doc["content"][0]["attachment"]["contentType"] == "text/plain"
    orders = _resources(bundle, "MedicationRequest")
    assert [o["medicationCodeableConcept"]["coding"][0]["code"] for o in orders] == [
        "J9045",
        "J9305",
        "J9271",
    ]
    assert orders[2]["dosageInstruction"][0]["text"] == "200 mg IV every 3 weeks"


def test_overlay_replaces_any_existing_coverage(tmp_path: Path) -> None:
    base = _base()
    base["entry"].append(
        {"resource": {"resourceType": "Coverage", "id": "old", "status": "active"}}
    )
    bundle = apply_overlay(base, _overlay(tmp_path))
    assert [c["id"] for c in _resources(bundle, "Coverage")] == ["aaaa-coverage"]


def test_every_resource_is_tagged_synthetic_and_valid(tmp_path: Path) -> None:
    bundle = apply_overlay(_base(), _overlay(tmp_path))
    for entry in bundle["entry"]:
        assert SYNTHETIC_TAG in entry["resource"]["meta"]["tag"]
    validate_bundle(bundle)  # raises on problems


def test_ids_are_unique_and_references_resolve(tmp_path: Path) -> None:
    bundle = apply_overlay(_base(), _overlay(tmp_path))
    ids = [f"{e['resource']['resourceType']}/{e['resource']['id']}" for e in bundle["entry"]]
    assert len(ids) == len(set(ids))
    for resource in (e["resource"] for e in bundle["entry"]):
        for key in ("subject", "beneficiary", "patient"):
            if key in resource:
                assert resource[key]["reference"] == "Patient/aaaa"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("icd10: C34.11", "icd10: C3411"),  # malformed ICD-10
        ("hcpcs: J9271", "hcpcs: J927"),  # malformed HCPCS
        ("  - {id: egfr,", "  - {id: alk,"),  # duplicate id
        ("  ordered_on: 2026-11-28\n", ""),  # missing order date
    ],
)
def test_invalid_overlays_are_rejected(tmp_path: Path, old: str, new: str) -> None:
    text = OVERLAY.replace(old, new)
    assert text != OVERLAY
    with pytest.raises(OverlayError):
        apply_overlay(_base(), _overlay(tmp_path, text))


def test_validate_bundle_catches_broken_resources() -> None:
    bundle = _base()
    bundle["entry"].append({"resource": {"resourceType": "Observation", "id": "x"}})
    with pytest.raises(OverlayError, match="Observation/x"):
        validate_bundle(bundle)


def test_build_all_is_deterministic_and_reports_missing_base(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = tmp_path / "base", tmp_path / "ov", tmp_path / "out"
    for d in (base_dir, overlay_dir):
        d.mkdir()
    (base_dir / "aaaa.json").write_text(json.dumps(_base()), encoding="utf-8")
    (overlay_dir / "demo-1.yaml").write_text(OVERLAY, encoding="utf-8")
    selection = {"demo-1": "aaaa"}
    build_all(base_dir, overlay_dir, selection, out_dir)
    first = (out_dir / "aaaa.json").read_bytes()
    build_all(base_dir, overlay_dir, selection, out_dir)
    assert (out_dir / "aaaa.json").read_bytes() == first
    index = json.loads((out_dir / "index.json").read_text(encoding="utf-8"))
    assert index["demo-1"]["patient_id"] == "aaaa"
    assert index["demo-1"]["plan"] == "aetna-commercial"
    with pytest.raises(OverlayError, match="zzzz"):
        build_all(base_dir, overlay_dir, {"demo-1": "zzzz"}, out_dir)


def _dirs(tmp_path: Path) -> tuple[Path, Path, Path]:
    base_dir, overlay_dir, out_dir = tmp_path / "base", tmp_path / "ov", tmp_path / "out"
    for d in (base_dir, overlay_dir, out_dir):
        d.mkdir()
    (base_dir / "aaaa.json").write_text(json.dumps(_base()), encoding="utf-8")
    return base_dir, overlay_dir, out_dir


def test_build_all_removes_orphaned_bundles(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    (overlay_dir / "demo-1.yaml").write_text(OVERLAY, encoding="utf-8")
    (out_dir / "stale-patient.json").write_text("{}", encoding="utf-8")
    build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)
    assert sorted(p.name for p in out_dir.glob("*.json")) == ["aaaa.json", "index.json"]


def test_build_all_rejects_two_cases_sharing_a_patient(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    (overlay_dir / "a.yaml").write_text(OVERLAY, encoding="utf-8")
    second = OVERLAY.replace("case_id: demo-1", "case_id: demo-2")
    (overlay_dir / "b.yaml").write_text(second, encoding="utf-8")
    with pytest.raises(OverlayError, match="aaaa"):
        build_all(base_dir, overlay_dir, {"demo-1": "aaaa", "demo-2": "aaaa"}, out_dir)


def test_build_all_rejects_a_duplicate_case_id(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    (overlay_dir / "a.yaml").write_text(OVERLAY, encoding="utf-8")
    (overlay_dir / "b.yaml").write_text(OVERLAY, encoding="utf-8")
    with pytest.raises(OverlayError, match="demo-1"):
        build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)


def test_icd10_codes_with_a_letter_after_the_dot_are_accepted(tmp_path: Path) -> None:
    apply_overlay(_base(), _overlay(tmp_path, OVERLAY.replace("icd10: C34.11", "icd10: C7A.1")))


def test_committed_build_is_exactly_what_the_committed_inputs_produce(tmp_path: Path) -> None:
    import yaml

    from app.config import REPO_ROOT

    patients = REPO_ROOT / "data" / "patients"
    selection = yaml.safe_load((patients / "base" / "selection.yaml").read_text(encoding="utf-8"))
    build_all(patients / "base", patients / "overlays", selection, tmp_path)
    committed = sorted(p.name for p in (patients / "build").glob("*.json"))
    assert sorted(p.name for p in tmp_path.glob("*.json")) == committed
    for name in committed:
        assert (tmp_path / name).read_bytes() == (patients / "build" / name).read_bytes(), name


# ---- Task 9 AC8: scenario cards carry the cancer and the expected path

EXPECTED_LINE = "expected_path: Ready for review\n"
DISPLAY = "Malignant neoplasm of upper lobe, right bronchus or lung"


def test_index_carries_the_cancer_and_the_expected_path(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    (overlay_dir / "demo-1.yaml").write_text(OVERLAY, encoding="utf-8")
    index = build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)
    assert index["demo-1"]["cancer"] == DISPLAY  # the first condition's display
    assert index["demo-1"]["expected_path"] == "Ready for review"
    written = json.loads((out_dir / "index.json").read_text(encoding="utf-8"))
    assert written["demo-1"]["cancer"] == DISPLAY
    assert written["demo-1"]["expected_path"] == "Ready for review"


def test_a_demo_overlay_without_an_expected_path_fails_the_build(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    assert EXPECTED_LINE in OVERLAY
    (overlay_dir / "demo-1.yaml").write_text(OVERLAY.replace(EXPECTED_LINE, ""), encoding="utf-8")
    with pytest.raises(OverlayError, match="demo-1"):
        build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)


def test_an_empty_expected_path_is_rejected(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    text = OVERLAY.replace(EXPECTED_LINE, 'expected_path: ""\n')
    (overlay_dir / "demo-1.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(OverlayError):
        build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)


def test_a_non_demo_overlay_may_leave_out_the_expected_path(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    text = OVERLAY.replace(EXPECTED_LINE, "").replace("case_id: demo-1", "case_id: g99-extra")
    (overlay_dir / "g99-extra.yaml").write_text(text, encoding="utf-8")
    index = build_all(base_dir, overlay_dir, {"g99-extra": "aaaa"}, out_dir)
    assert index["g99-extra"]["expected_path"] is None
    assert index["g99-extra"]["cancer"] == DISPLAY


def test_a_whitespace_only_expected_path_is_rejected(tmp_path: Path) -> None:
    base_dir, overlay_dir, out_dir = _dirs(tmp_path)
    text = OVERLAY.replace(EXPECTED_LINE, 'expected_path: "   "\n')
    (overlay_dir / "demo-1.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(OverlayError, match="demo-1"):
        build_all(base_dir, overlay_dir, {"demo-1": "aaaa"}, out_dir)
