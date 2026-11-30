"""Apply per-case overlays to trimmed Synthea patients → final FHIR R4 bundles (design §6.5).

The overlay replaces Coverage with the case's plan and adds the oncology details the scenario
needs (cancer Condition with stage and histology, biomarker Observations, notes as
DocumentReferences, prior-therapy MedicationStatements, the treatment-plan MedicationRequests).
Same inputs → byte-identical output. Every resource is tagged synthetic.
"""

import base64
import copy
import json
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SYNTHETIC_TAG = {
    "system": "urn:prior-auth-prototype",
    "code": "synthetic",
    "display": "Synthetic test data (Synthea base + scripted overlay)",
}
ICD10_SYSTEM = "http://hl7.org/fhir/sid/icd-10-cm"
HCPCS_SYSTEM = "https://www.cms.gov/medicare/coding-billing/healthcare-common-procedure-system"
BIOMARKER_SYSTEM = "urn:prior-auth-prototype:biomarker"
CLINICAL_STATUS_SYSTEM = "http://terminology.hl7.org/CodeSystem/condition-clinical"
VERIFICATION_STATUS_SYSTEM = "http://terminology.hl7.org/CodeSystem/condition-ver-status"
OBSERVATION_CATEGORY_SYSTEM = "http://terminology.hl7.org/CodeSystem/observation-category"
PLAN_IN_PROGRAM_URL = "urn:prior-auth-prototype:plan-in-program"
PLAN_TYPE_URL = "urn:prior-auth-prototype:plan-type"
MCODE_HISTOLOGY_URL = (
    "http://hl7.org/fhir/us/mcode/StructureDefinition/mcode-histology-morphology-behavior"
)

_REQUIRED: dict[str, tuple[str, ...]] = {
    "Patient": ("id", "gender", "birthDate"),
    "Condition": ("id", "code", "subject", "clinicalStatus"),
    "Observation": ("id", "status", "code", "subject", "valueCodeableConcept"),
    "Coverage": ("id", "status", "beneficiary", "payor"),
    "DocumentReference": ("id", "status", "content", "subject"),
    "MedicationRequest": ("id", "status", "intent", "medicationCodeableConcept", "subject"),
    "MedicationStatement": ("id", "status", "medicationCodeableConcept", "subject"),
}


class OverlayError(Exception):
    pass


def is_demo_case(case_id: str) -> bool:
    """The 5 PRD demo cases (demo-1..demo-5): listed first, and must say their expected path."""
    return case_id.startswith("demo-")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Profile(_Strict):
    min_age: int = Field(ge=18)
    max_age: int = Field(le=110)
    sex: Literal["male", "female"] | None = None


class CoverageSpec(_Strict):
    payer: str
    plan: str
    plan_type: Literal["commercial", "traditional_medicare"] = "commercial"
    member_id: str = Field(pattern=r"^SYN-")
    plan_in_program: bool


class ConditionSpec(_Strict):
    id: str
    icd10: str = Field(pattern=r"^[A-Z]\d[0-9A-Z](\.[0-9A-Z]{1,4})?$")
    display: str
    onset: date
    stage: str | None = None
    histology: str | None = None


class ObservationSpec(_Strict):
    id: str
    biomarker: str
    value: str
    date: date
    method: str | None = None


class DocumentSpec(_Strict):
    id: str
    kind: str
    date: date
    text: str = Field(min_length=1)
    author: str | None = None


class MedicationStatementSpec(_Strict):
    id: str
    drug: str
    status: Literal["completed", "stopped", "active"]
    start: date
    end: date | None = None
    note: str | None = None


class OrderedDrug(_Strict):
    id: str
    drug: str
    hcpcs: str = Field(pattern=r"^[A-V]\d{4}$")
    dose: str


class OrderSpec(_Strict):
    ordered_on: date
    drugs: tuple[OrderedDrug, ...] = Field(min_length=1)


class Overlay(_Strict):
    case_id: str
    title: str
    # What the demo should show, in plain words (PRD §6), for the "Simulate EHR order" cards.
    expected_path: str | None = Field(default=None, pattern=r"\S")  # not blank
    profile: Profile
    coverage: CoverageSpec
    conditions: tuple[ConditionSpec, ...] = ()
    observations: tuple[ObservationSpec, ...] = ()
    documents: tuple[DocumentSpec, ...] = ()
    medication_statements: tuple[MedicationStatementSpec, ...] = ()
    order: OrderSpec | None = None

    @model_validator(mode="after")
    def _demo_has_expected_path(self) -> "Overlay":
        if is_demo_case(self.case_id) and self.expected_path is None:
            raise ValueError(f"{self.case_id}: a demo case needs expected_path")
        return self

    @model_validator(mode="after")
    def _unique_ids(self) -> "Overlay":
        ids = [
            *(c.id for c in self.conditions),
            *(o.id for o in self.observations),
            *(d.id for d in self.documents),
            *(m.id for m in self.medication_statements),
            *((d.id for d in self.order.drugs) if self.order else ()),
        ]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate overlay ids: {dupes}")
        return self


def load_overlay(path: Path) -> Overlay:
    try:
        return Overlay.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        raise OverlayError(f"{path.name}: {exc}") from None


def _meta() -> dict[str, Any]:
    return {"tag": [dict(SYNTHETIC_TAG)]}


def _coverage(pid: str, spec: CoverageSpec) -> dict[str, Any]:
    return {
        "resourceType": "Coverage",
        "id": f"{pid}-coverage",
        "meta": _meta(),
        "status": "active",
        "extension": [
            {"url": PLAN_IN_PROGRAM_URL, "valueBoolean": spec.plan_in_program},
            {"url": PLAN_TYPE_URL, "valueString": spec.plan_type},
        ],
        "subscriberId": spec.member_id,
        "beneficiary": {"reference": f"Patient/{pid}"},
        "payor": [{"display": spec.payer}],
        "class": [{"type": {"text": "plan"}, "value": spec.plan, "name": spec.plan}],
    }


def _condition(pid: str, spec: ConditionSpec) -> dict[str, Any]:
    resource: dict[str, Any] = {
        "resourceType": "Condition",
        "id": f"{pid}-{spec.id}",
        "meta": _meta(),
        "clinicalStatus": {"coding": [{"system": CLINICAL_STATUS_SYSTEM, "code": "active"}]},
        "verificationStatus": {
            "coding": [{"system": VERIFICATION_STATUS_SYSTEM, "code": "confirmed"}]
        },
        "code": {
            "coding": [{"system": ICD10_SYSTEM, "code": spec.icd10, "display": spec.display}],
            "text": spec.display,
        },
        "subject": {"reference": f"Patient/{pid}"},
        "onsetDateTime": spec.onset.isoformat(),
    }
    if spec.stage:
        resource["stage"] = [{"summary": {"text": spec.stage}}]
    if spec.histology:
        resource["extension"] = [
            {"url": MCODE_HISTOLOGY_URL, "valueCodeableConcept": {"text": spec.histology}}
        ]
    return resource


def _observation(pid: str, spec: ObservationSpec) -> dict[str, Any]:
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": f"{pid}-{spec.id}",
        "meta": _meta(),
        "status": "final",
        "category": [{"coding": [{"system": OBSERVATION_CATEGORY_SYSTEM, "code": "laboratory"}]}],
        "code": {
            "coding": [{"system": BIOMARKER_SYSTEM, "code": spec.biomarker}],
            "text": f"{spec.biomarker} biomarker test",
        },
        "subject": {"reference": f"Patient/{pid}"},
        "effectiveDateTime": spec.date.isoformat(),
        "valueCodeableConcept": {"text": spec.value},
    }
    if spec.method:
        resource["method"] = {"text": spec.method}
    return resource


def _document(pid: str, spec: DocumentSpec) -> dict[str, Any]:
    data = base64.b64encode(spec.text.encode("utf-8")).decode("ascii")
    resource: dict[str, Any] = {
        "resourceType": "DocumentReference",
        "id": f"{pid}-{spec.id}",
        "meta": _meta(),
        "status": "current",
        "type": {"text": spec.kind},
        "subject": {"reference": f"Patient/{pid}"},
        "date": spec.date.isoformat(),
        "content": [
            {"attachment": {"contentType": "text/plain", "data": data, "title": spec.kind}}
        ],
    }
    if spec.author:
        resource["author"] = [{"display": spec.author}]
    return resource


def _statement(pid: str, spec: MedicationStatementSpec) -> dict[str, Any]:
    period = {
        "start": spec.start.isoformat(),
        **({"end": spec.end.isoformat()} if spec.end else {}),
    }
    resource: dict[str, Any] = {
        "resourceType": "MedicationStatement",
        "id": f"{pid}-{spec.id}",
        "meta": _meta(),
        "status": spec.status,
        "medicationCodeableConcept": {"text": spec.drug},
        "subject": {"reference": f"Patient/{pid}"},
        "effectivePeriod": period,
    }
    if spec.note:
        resource["note"] = [{"text": spec.note}]
    return resource


def _request(pid: str, order: OrderSpec, drug: OrderedDrug) -> dict[str, Any]:
    return {
        "resourceType": "MedicationRequest",
        "id": f"{pid}-{drug.id}",
        "meta": _meta(),
        "status": "active",
        "intent": "order",
        "medicationCodeableConcept": {
            "coding": [{"system": HCPCS_SYSTEM, "code": drug.hcpcs, "display": drug.drug}],
            "text": drug.drug,
        },
        "subject": {"reference": f"Patient/{pid}"},
        "authoredOn": order.ordered_on.isoformat(),
        "dosageInstruction": [{"text": drug.dose}],
    }


def _tagged(resource: dict[str, Any]) -> dict[str, Any]:
    resource = copy.deepcopy(resource)
    tags = resource.setdefault("meta", {}).setdefault("tag", [])
    if SYNTHETIC_TAG not in tags:
        tags.append(dict(SYNTHETIC_TAG))
    return resource


def apply_overlay(base: dict[str, Any], overlay_path: Path) -> dict[str, Any]:
    overlay = load_overlay(overlay_path)
    kept = [
        _tagged(e["resource"]) for e in base["entry"] if e["resource"]["resourceType"] != "Coverage"
    ]
    patients = [r for r in kept if r["resourceType"] == "Patient"]
    if len(patients) != 1:
        raise OverlayError(f"{overlay.case_id}: base bundle must have exactly one Patient")
    pid = patients[0]["id"]
    added: list[dict[str, Any]] = [_coverage(pid, overlay.coverage)]
    added += [_condition(pid, c) for c in overlay.conditions]
    added += [_observation(pid, o) for o in overlay.observations]
    added += [_document(pid, d) for d in overlay.documents]
    added += [_statement(pid, m) for m in overlay.medication_statements]
    if overlay.order:
        added += [_request(pid, overlay.order, d) for d in overlay.order.drugs]
    bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "meta": _meta(),
        "entry": [{"resource": r} for r in [*kept, *added]],
    }
    validate_bundle(bundle)
    return bundle


def validate_bundle(bundle: dict[str, Any]) -> None:
    """Basic FHIR R4 shape checks: known types, required fields, unique ids, local references."""
    problems: list[str] = []
    seen: set[str] = set()
    patient_ids = {
        e["resource"]["id"]
        for e in bundle.get("entry", [])
        if e["resource"]["resourceType"] == "Patient"
    }
    for entry in bundle.get("entry", []):
        r = entry["resource"]
        key = f"{r.get('resourceType')}/{r.get('id')}"
        required = _REQUIRED.get(r.get("resourceType", ""))
        if required is None:
            problems.append(f"{key}: unexpected resource type")
            continue
        problems += [f"{key}: missing {f}" for f in required if not r.get(f)]
        if key in seen:
            problems.append(f"{key}: duplicate id")
        seen.add(key)
        for ref_field in ("subject", "beneficiary"):
            ref = (
                r.get(ref_field, {}).get("reference")
                if isinstance(r.get(ref_field), dict)
                else None
            )
            if ref and ref.removeprefix("Patient/") not in patient_ids:
                problems.append(f"{key}: {ref_field} {ref} does not resolve")
        if SYNTHETIC_TAG not in r.get("meta", {}).get("tag", []):
            problems.append(f"{key}: missing synthetic tag")
    if problems:
        raise OverlayError("; ".join(problems))


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def build_all(
    base_dir: Path, overlay_dir: Path, selection: dict[str, str], out_dir: Path
) -> dict[str, dict[str, Any]]:
    """Build every overlay; write `<patient_id>.json` and `index.json`. Returns the index."""
    out_dir.mkdir(parents=True, exist_ok=True)
    overlays = [(path, load_overlay(path)) for path in sorted(overlay_dir.glob("*.yaml"))]
    case_ids = [o.case_id for _, o in overlays]
    dupes = sorted({c for c in case_ids if case_ids.count(c) > 1})
    if dupes:
        raise OverlayError(f"duplicate case_id in overlays: {dupes}")
    patients = [selection.get(c) for c in case_ids]
    shared = sorted({str(p) for p in patients if p is not None and patients.count(p) > 1})
    if shared:
        raise OverlayError(f"one patient selected for several cases: {shared}")
    for old in out_dir.glob("*.json"):  # a removed overlay must not leave a servable bundle
        old.unlink()
    index: dict[str, dict[str, Any]] = {}
    for path, overlay in overlays:
        pid = selection.get(overlay.case_id)
        base_path = base_dir / f"{pid}.json"
        if pid is None or not base_path.is_file():
            raise OverlayError(f"{overlay.case_id}: base patient {pid!r} not found")
        bundle = apply_overlay(json.loads(base_path.read_text(encoding="utf-8")), path)
        (out_dir / f"{pid}.json").write_text(_dump(bundle), encoding="utf-8", newline="\n")
        index[overlay.case_id] = {
            "patient_id": pid,
            "title": overlay.title,
            # Overlays list the cancer first; the scenario card relies on that.
            "cancer": overlay.conditions[0].display if overlay.conditions else None,
            "expected_path": overlay.expected_path,
            "payer": overlay.coverage.payer,
            "plan": overlay.coverage.plan,
            "drugs": [d.drug for d in overlay.order.drugs] if overlay.order else [],
            "ordered_on": overlay.order.ordered_on.isoformat() if overlay.order else None,
        }
    (out_dir / "index.json").write_text(_dump(index), encoding="utf-8", newline="\n")
    return index
