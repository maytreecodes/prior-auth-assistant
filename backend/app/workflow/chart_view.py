"""Render a FHIR bundle as citable lines for the model, and read the facts that pick the policy
indication. Each line is one field: `- <Resource/id> · <path> · "<value>"  (context)`, so any
quote the model copies can be verified against that exact field (design D10)."""

import json
from typing import Any

from app.domain.citations import resolve_path
from app.domain.criteria import CaseFacts
from app.ports.chart import FhirBundle

ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"

# (resource type, field path, short context label) — the fields the criteria can need.
_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("Condition", "code.text", "diagnosis"),
    ("Condition", "stage[0].summary.text", "stage"),
    ("Condition", "extension[0].valueCodeableConcept.text", "histology"),
    ("Observation", "valueCodeableConcept.text", "result"),
    ("MedicationRequest", "medicationCodeableConcept.text", "ordered drug"),
    ("MedicationRequest", "medicationCodeableConcept.coding[0].code", "HCPCS code"),
    ("MedicationRequest", "dosageInstruction[0].text", "dose"),
    ("MedicationStatement", "medicationCodeableConcept.text", "prior therapy"),
    ("MedicationStatement", "status", "prior therapy status"),
    ("MedicationStatement", "note[0].text", "prior therapy note"),
    ("DocumentReference", "content[0].attachment.data", "note"),
)


def _resources(bundle: FhirBundle) -> list[dict[str, Any]]:
    return [e["resource"] for e in bundle.get("entry", []) if "resource" in e]


def _context(resource: dict[str, Any], label: str) -> str:
    kind = resource["resourceType"]
    if kind == "Observation":
        test = resource.get("code", {}).get("text", "test")
        method = resource.get("method", {}).get("text")
        return f"{test}{', ' + method if method else ''}, {resource.get('effectiveDateTime', '')}"
    if kind == "DocumentReference":
        return f"{resource.get('type', {}).get('text', 'note')}, {resource.get('date', '')}"
    if kind == "MedicationStatement":
        period = resource.get("effectivePeriod", {})
        return f"{label}, {period.get('start', '')} to {period.get('end', 'ongoing')}"
    return label


def render_chart(bundle: FhirBundle) -> str:
    lines = []
    for resource in _resources(bundle):
        for kind, path, label in _FIELDS:
            if resource.get("resourceType") != kind:
                continue
            value = resolve_path(resource, path)
            if value:
                ref = f"{kind}/{resource['id']}"
                quoted = json.dumps(value, ensure_ascii=False)
                lines.append(f"- {ref} · {path} · {quoted}  ({_context(resource, label)})")
    return "\n".join(lines)


def _cancer(condition: dict[str, Any]) -> str | None:
    for coding in condition.get("code", {}).get("coding", []):
        code = coding.get("code", "")
        if coding.get("system") != ICD10:
            continue
        if code.startswith("C34"):
            return "nsclc"
        if code[:3] in ("C18", "C19", "C20"):
            return "crc"
    return None


def _histology(condition: dict[str, Any]) -> str | None:
    text = (resolve_path(condition, "extension[0].valueCodeableConcept.text") or "").lower()
    if "nonsquamous" in text or "non-squamous" in text:
        return "nonsquamous"
    if "squamous" in text:
        return "squamous"
    return None


def case_facts(bundle: FhirBundle, regimen: frozenset[str], target_drug: str) -> CaseFacts:
    """Cancer type (ICD-10 C34 → NSCLC, C18–C20 → CRC) and histology from the chart."""
    cancers = [c for c in _resources(bundle) if c.get("resourceType") == "Condition" and _cancer(c)]
    cancer = _cancer(cancers[0]) if len(cancers) == 1 else None  # 0 or several: can't pick
    histology = _histology(cancers[0]) if len(cancers) == 1 else None
    return CaseFacts(cancer, histology, regimen, target_drug)
