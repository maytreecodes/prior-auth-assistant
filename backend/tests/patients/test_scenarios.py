"""Scenario fidelity: each committed patient still carries the evidence its case is built to test
(PRD §6 demo cases, §9 golden set). An overlay edit that breaks a case fails here."""

import base64
import json
from typing import Any

import pytest

from app.config import REPO_ROOT

BUILD = REPO_ROOT / "data" / "patients" / "build"
INDEX = json.loads((BUILD / "index.json").read_text(encoding="utf-8"))
ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"


def _bundle(case_id: str) -> list[dict[str, Any]]:
    data = json.loads((BUILD / f"{INDEX[case_id]['patient_id']}.json").read_text(encoding="utf-8"))
    return [e["resource"] for e in data["entry"]]


def _of(case_id: str, kind: str) -> list[dict[str, Any]]:
    return [r for r in _bundle(case_id) if r["resourceType"] == kind]


def _biomarkers(case_id: str, name: str) -> list[str]:
    return [
        o["valueCodeableConcept"]["text"]
        for o in _of(case_id, "Observation")
        if o["code"]["coding"][0]["code"] == name
    ]


def _codes(case_id: str) -> list[str]:
    return [
        m["medicationCodeableConcept"]["coding"][0]["code"]
        for m in _of(case_id, "MedicationRequest")
    ]


def _notes(case_id: str) -> str:
    return " ".join(
        base64.b64decode(d["content"][0]["attachment"]["data"]).decode("utf-8")
        for d in _of(case_id, "DocumentReference")
    )


def _plan(case_id: str) -> str:
    (coverage,) = _of(case_id, "Coverage")
    plan: str = coverage["class"][0]["value"]
    return plan


@pytest.mark.parametrize("case_id", ["demo-1", "g15-branded-backbone", "g6-keytruda-to-qlex"])
def test_nsclc_cases_have_all_four_driver_results_negative(case_id: str) -> None:
    for marker in ("EGFR", "ALK", "ROS1", "RET"):
        (value,) = _biomarkers(case_id, marker)
        assert "not detected" in value


def test_demo_1_is_aetna_with_the_pemetrexed_platinum_regimen() -> None:
    assert _plan("demo-1") == "aetna-commercial"
    assert set(_codes("demo-1")) == {"J9045", "J9305", "J9271"}


def test_demo_2_has_no_msi_result_but_a_pending_outside_lab_note() -> None:
    assert _biomarkers("demo-2", "MSI") == []
    assert _biomarkers("demo-2", "MMR") == []
    assert "result pending" in _notes("demo-2")
    assert _codes("demo-2") == ["J9271"]  # single agent


def test_demo_3_is_uhc_avastin_with_no_mvasi_intolerance() -> None:
    assert _plan("demo-3") == "uhc-commercial"
    assert "J9035" in _codes("demo-3")
    assert "Q5107" not in _codes("demo-3")
    assert "intoleran" not in _notes("demo-3").lower()


def test_demo_4_is_traditional_medicare_with_a_biosimilar() -> None:
    assert _plan("demo-4") == "medicare-traditional"
    assert "Q5118" in _codes("demo-4")


def test_demo_5_is_the_approved_folfox_mvasi_regimen() -> None:
    assert _plan("demo-5") == "uhc-commercial"
    assert set(_codes("demo-5")) == {"J9263", "J0640", "J9190", "Q5107"}


def test_g6_note_does_not_describe_a_maintenance_only_regimen() -> None:
    assert "maintenance" not in _notes("g6-keytruda-to-qlex").lower()
    assert set(_codes("g6-keytruda-to-qlex")) == {"J9045", "J9305", "J9271"}


def test_g7_prior_folfox_was_stopped_for_progression() -> None:
    (prior,) = _of("g7-policy-silent", "MedicationStatement")
    assert prior["status"] == "stopped"


def test_g8_has_two_disagreeing_egfr_results() -> None:
    values = _biomarkers("g8-conflicting-egfr", "EGFR")
    assert len(values) == 2
    assert any("not detected" in v for v in values)
    assert any("deletion detected" in v for v in values)


def test_g9_g10_unsupported_payer_and_drug() -> None:
    assert _plan("g9-unsupported-payer") == "cigna-commercial"
    assert "J9299" in _codes("g10-unsupported-drug")


def test_g11_egfr_exon_19_deletion() -> None:
    assert _biomarkers("g11-egfr-positive", "EGFR") == ["EGFR exon 19 deletion detected"]


def test_g12_prior_pd1_progression_is_documented() -> None:
    (prior,) = _of("g12-prior-pd1-progression", "MedicationStatement")
    assert prior["medicationCodeableConcept"]["text"] == "nivolumab"
    assert prior["status"] == "stopped"
    assert "progression while on nivolumab" in _notes("g12-prior-pd1-progression")


def test_g14_is_uhc_mvasi_and_g15_uses_pemfexy() -> None:
    assert _plan("g14-uhc-mvasi") == "uhc-commercial"
    assert "Q5107" in _codes("g14-uhc-mvasi")
    assert "J9304" in _codes("g15-branded-backbone")


def test_spare_patient_has_no_cancer_and_no_order() -> None:
    systems = [c["code"]["coding"][0].get("system") for c in _of("spare-1", "Condition")]
    assert ICD10 not in systems
    assert _of("spare-1", "MedicationRequest") == []


def test_kept_comorbidities_are_disorders_only_and_not_sensitive() -> None:
    for case in INDEX:
        for c in _of(case, "Condition"):
            if c["code"]["coding"][0].get("system") == ICD10:
                continue  # the overlay's cancer diagnosis
            text = c["code"].get("text", "")
            assert "(disorder)" in text, text
            assert not any(w in text.lower() for w in ("abuse", "sepsis", "septic", "violence"))


# ---- Task 9 AC8: the committed scenario cards are complete

DEMO_PATHS = {
    "demo-1": lambda p: p == "Ready for review",
    "demo-2": lambda p: p.startswith("Needs documents"),
    "demo-3": lambda p: p.startswith("Not met"),
    "demo-4": lambda p: p.startswith("No PA required"),
    "demo-5": lambda p: "drift" in p.lower(),
}


@pytest.mark.parametrize("case_id", sorted(DEMO_PATHS))
def test_demo_scenarios_name_their_cancer_and_expected_path(case_id: str) -> None:
    entry = INDEX[case_id]
    conditions = _of(case_id, "Condition")
    assert entry["cancer"]
    assert entry["cancer"] in {c["code"]["text"] for c in conditions}
    assert entry["expected_path"]
    assert DEMO_PATHS[case_id](entry["expected_path"]), entry["expected_path"]


def test_non_demo_scenarios_have_no_expected_path() -> None:
    others = [c for c in INDEX if not c.startswith("demo-")]
    assert others
    for case_id in others:
        assert "expected_path" in INDEX[case_id], case_id
        assert INDEX[case_id]["expected_path"] is None, case_id
