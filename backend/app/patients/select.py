"""Pick base patients from the Synthea 100-patient FHIR R4 sample (design §6.5, D11).

Synthea's data is synthetic ("free from cost, privacy, and security restrictions"). We still keep
only what the demo needs: the Patient (without contact details) and their active non-cancer
conditions. Candidates are adults, alive, with no cancer history, sorted by id, so the same zip
always yields the same selection.
"""

import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

_CANCER = re.compile(
    r"neoplasm|cancer|carcinoma|malignan|tumou?r|lymphoma|leukemia|melanoma|sarcoma", re.I
)
_PATIENT_KEEP = ("resourceType", "id", "meta", "text", "name", "gender", "birthDate")
# Kept comorbidities are medical disorders only, minus sensitive ones that add nothing to a
# PA demo (Synthea also generates social findings, abuse and sepsis histories).
_SENSITIVE = re.compile(r"abuse|violence|sepsis|septic|suicid|assault", re.I)
MAX_COMORBIDITIES = 4


class SelectionError(Exception):
    pass


@dataclass(frozen=True)
class Candidate:
    patient_id: str
    sex: str
    age: int
    file: str


@dataclass(frozen=True)
class CaseProfile:
    case_id: str
    min_age: int
    max_age: int
    sex: str | None = None


def _age(birth: str, as_of: date) -> int:
    born = date.fromisoformat(birth)
    return as_of.year - born.year - ((as_of.month, as_of.day) < (born.month, born.day))


def _resources(bundle: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [e["resource"] for e in bundle.get("entry", []) if e["resource"]["resourceType"] == kind]


def _condition_text(condition: dict[str, Any]) -> str:
    code = condition.get("code", {})
    return " ".join([code.get("text", "")] + [c.get("display", "") for c in code.get("coding", [])])


def read_bundle(zip_path: Path, name: str) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as z:
        data: dict[str, Any] = json.loads(z.read(name))
    return data


def candidates(zip_path: Path, *, as_of: date) -> list[Candidate]:
    found: list[Candidate] = []
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.endswith(".json") and "Information" not in n]
        for name in names:
            bundle = json.loads(z.read(name))
            patients = _resources(bundle, "Patient")
            if len(patients) != 1:
                continue
            patient = patients[0]
            if patient.get("deceasedDateTime") or patient.get("deceasedBoolean"):
                continue
            age = _age(patient["birthDate"], as_of)
            if age < 18:
                continue
            if any(_CANCER.search(_condition_text(c)) for c in _resources(bundle, "Condition")):
                continue
            found.append(Candidate(patient["id"], patient.get("gender", "unknown"), age, name))
    return sorted(found, key=lambda c: c.patient_id)


def select_patients(pool: list[Candidate], profiles: list[CaseProfile]) -> dict[str, str]:
    """Assign one distinct patient to each case, first match by id. Deterministic."""
    chosen: dict[str, str] = {}
    used: set[str] = set()
    for profile in profiles:
        match = next(
            (
                c
                for c in pool
                if c.patient_id not in used
                and profile.min_age <= c.age <= profile.max_age
                and (profile.sex is None or c.sex == profile.sex)
            ),
            None,
        )
        if match is None:
            raise SelectionError(f"no remaining patient fits case {profile.case_id}")
        chosen[profile.case_id] = match.patient_id
        used.add(match.patient_id)
    return chosen


def _is_active(condition: dict[str, Any]) -> bool:
    codes = condition.get("clinicalStatus", {}).get("coding", [])
    return any(c.get("code") == "active" for c in codes)


def trim_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Patient (no telecom/address/identifiers) + up to 4 active non-cancer conditions."""
    (patient,) = _resources(bundle, "Patient")
    kept_patient = {k: patient[k] for k in _PATIENT_KEEP if k in patient}
    conditions = [
        {
            "resourceType": "Condition",
            "id": c["id"],
            "clinicalStatus": c["clinicalStatus"],
            "code": c["code"],
            "subject": {"reference": f"Patient/{patient['id']}"},
            **({"onsetDateTime": c["onsetDateTime"]} if "onsetDateTime" in c else {}),
        }
        for c in _resources(bundle, "Condition")
        if _is_active(c)
        and "(disorder)" in _condition_text(c)
        and not _CANCER.search(_condition_text(c))
        and not _SENSITIVE.search(_condition_text(c))
    ][:MAX_COMORBIDITIES]
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [{"resource": r} for r in [kept_patient, *conditions]],
    }
