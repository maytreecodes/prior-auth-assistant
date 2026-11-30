"""MockChart / MockEligibility over the committed data/patients/build/ bundles."""

import json

import pytest

from app.adapters.chart.mock import MockChart, MockEligibility
from app.config import REPO_ROOT
from app.patients.build import SYNTHETIC_TAG
from app.ports.chart import PatientNotFound, UnsupportedCoverage

BUILD = REPO_ROOT / "data" / "patients" / "build"
INDEX = json.loads((BUILD / "index.json").read_text(encoding="utf-8"))


def _patient(case_id: str) -> str:
    patient_id: str = INDEX[case_id]["patient_id"]
    return patient_id


def test_every_case_in_the_index_has_a_bundle_and_one_patient_per_case() -> None:
    patients = [c["patient_id"] for c in INDEX.values()]
    assert len(patients) == len(set(patients))
    for pid in patients:
        assert (BUILD / f"{pid}.json").is_file()


def test_get_returns_the_bundle() -> None:
    bundle = MockChart().get(_patient("demo-1"))
    assert bundle["resourceType"] == "Bundle"


def test_unknown_patient() -> None:
    with pytest.raises(PatientNotFound):
        MockChart().get("no-such-patient")


@pytest.mark.parametrize("bad", ["../etc/passwd", "a/b", ""])
def test_patient_id_cannot_escape_the_build_folder(bad: str) -> None:
    with pytest.raises(PatientNotFound):
        MockChart().get(bad)


def test_eligibility_reads_payer_plan_and_program_flag() -> None:
    result = MockEligibility(MockChart()).check(_patient("demo-1"))
    assert (result.payer, result.plan_id, result.plan_type) == (
        "aetna",
        "aetna-commercial",
        "commercial",
    )
    assert result.plan_in_program is True
    assert result.member_id.startswith("SYN-")


def test_medicare_case_is_traditional_medicare() -> None:
    result = MockEligibility(MockChart()).check(_patient("demo-4"))
    assert result.plan_id == "medicare-traditional"


def test_unsupported_insurer_case_g9_is_still_returned_for_the_workflow_to_refuse() -> None:
    result = MockEligibility(MockChart()).check(_patient("g9-unsupported-payer"))
    assert result.payer == "cigna"


def test_no_active_coverage_is_unsupported() -> None:
    bundle = {
        "resourceType": "Bundle",
        "entry": [{"resource": {"resourceType": "Patient", "id": "p"}}],
    }

    class OneBundle(MockChart):
        def get(self, patient_id: str) -> dict:  # type: ignore[type-arg, override]
            return bundle

    with pytest.raises(UnsupportedCoverage):
        MockEligibility(OneBundle()).check("p")


def test_every_committed_resource_is_tagged_synthetic() -> None:
    for case in INDEX.values():
        bundle = json.loads((BUILD / f"{case['patient_id']}.json").read_text(encoding="utf-8"))
        for entry in bundle["entry"]:
            assert SYNTHETIC_TAG in entry["resource"]["meta"]["tag"]


PLAN_EXTENSIONS = [
    "urn:prior-auth-prototype:plan-type",
    "urn:prior-auth-prototype:plan-in-program",
]


@pytest.mark.parametrize("missing", PLAN_EXTENSIONS)
def test_coverage_missing_an_extension_is_unsupported_not_guessed(missing: str) -> None:
    edited = MockChart().get(_patient("demo-4"))
    for entry in edited["entry"]:
        resource = entry["resource"]
        if resource["resourceType"] == "Coverage":
            resource["extension"] = [e for e in resource["extension"] if e["url"] != missing]

    class Edited(MockChart):
        def get(self, patient_id: str) -> dict:  # type: ignore[type-arg, override]
            return edited

    with pytest.raises(UnsupportedCoverage):
        MockEligibility(Edited()).check("x")


@pytest.mark.parametrize("bad", ["INDEX", "index", "abc\n"])
def test_index_and_trailing_newline_ids_are_not_patients(bad: str) -> None:
    with pytest.raises(PatientNotFound):
        MockChart().get(bad)
