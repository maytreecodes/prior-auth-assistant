from datetime import date
from pathlib import Path

import pytest

from app.patients.select import (
    CaseProfile,
    SelectionError,
    candidates,
    select_patients,
    trim_bundle,
)
from tests.patients.conftest import synthea_bundle

AS_OF = date(2026, 11, 29)


def test_candidates_skip_minors_deceased_and_anyone_with_cancer(fake_zip: Path) -> None:
    ids = [c.patient_id for c in candidates(fake_zip, as_of=AS_OF)]
    assert ids == ["aaaa", "bbbb", "ffff"]  # sorted by id; not cccc/dddd/eeee


def test_selection_respects_age_and_is_deterministic(fake_zip: Path) -> None:
    profiles = [
        CaseProfile("medicare-case", min_age=65, max_age=90),
        CaseProfile("commercial-case", min_age=40, max_age=64),
    ]
    first = select_patients(candidates(fake_zip, as_of=AS_OF), profiles)
    again = select_patients(candidates(fake_zip, as_of=AS_OF), profiles)
    assert first == again
    assert first["medicare-case"] == "bbbb"  # 71 years old, first eligible by id
    assert first["commercial-case"] == "aaaa"  # 56


def test_each_patient_is_used_once(fake_zip: Path) -> None:
    profiles = [CaseProfile(f"c{i}", min_age=18, max_age=99) for i in range(3)]
    chosen = select_patients(candidates(fake_zip, as_of=AS_OF), profiles)
    assert len(set(chosen.values())) == 3


def test_not_enough_patients_is_a_clear_error(fake_zip: Path) -> None:
    profiles = [CaseProfile(f"c{i}", min_age=18, max_age=99) for i in range(4)]
    with pytest.raises(SelectionError, match="c3"):
        select_patients(candidates(fake_zip, as_of=AS_OF), profiles)


def test_sex_filter(fake_zip: Path) -> None:
    chosen = select_patients(
        candidates(fake_zip, as_of=AS_OF), [CaseProfile("m", min_age=18, max_age=99, sex="male")]
    )
    assert chosen == {"m": "bbbb"}


def test_trim_keeps_patient_and_active_conditions_and_drops_contact_details() -> None:
    bundle = synthea_bundle(
        "aaaa", "1970-03-01", conditions=("Hypertension (disorder)", "Asthma (disorder)")
    )
    trimmed = trim_bundle(bundle)
    types = [e["resource"]["resourceType"] for e in trimmed["entry"]]
    assert types == ["Patient", "Condition", "Condition"]  # no Claim
    patient = trimmed["entry"][0]["resource"]
    assert "telecom" not in patient and "address" not in patient
    assert patient["birthDate"] == "1970-03-01"
    assert trimmed["type"] == "collection"


def test_trim_keeps_only_non_sensitive_disorders() -> None:
    bundle = synthea_bundle(
        "aaaa",
        "1970-03-01",
        conditions=(
            "Housing unsatisfactory (finding)",
            "Transport problem (finding)",
            "Received higher education (finding)",
            "Stress (finding)",
            "Diabetes mellitus type 2 (disorder)",
            "Anemia (disorder)",
            "Dependent drug abuse (disorder)",
            "Sepsis (disorder)",
        ),
    )
    texts = [e["resource"]["code"]["text"] for e in trim_bundle(bundle)["entry"][1:]]
    assert texts == ["Diabetes mellitus type 2 (disorder)", "Anemia (disorder)"]
