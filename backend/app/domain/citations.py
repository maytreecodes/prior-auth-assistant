"""Strict citation verification (design D10, PRD FR-4/FR-5).

Chart quotes:
- the resource must exist and the field path must hold a value;
- a coded/structured field (allow-listed below) must be quoted **whole**: a fragment like
  "detected" out of "EGFR exon 19 deletion detected" proves nothing;
- free text (notes, anything not allow-listed) needs a substantial quote on word boundaries.
Policy quotes must be a real quote (Task 4 rules) of the reviewed criterion's own text.
For biomarker criteria, a Met needs a verified citation for every biomarker group, each from an
Observation of that biomarker. Anything that fails becomes **Unknown**, with the reason.
"""

import base64
import binascii
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.criteria import normalise, quote_found
from app.domain.results import (
    ChartCitation,
    CriterionResult,
    PolicyCitation,
    VerifiedResult,
)
from app.ports.chart import FhirBundle

_REF = re.compile(r"^([A-Za-z]+)/([A-Za-z0-9\-.]+)$")
_STEP = re.compile(r"^([A-Za-z]+)(?:\[(\d+)\])?$")
_CODED = r"(text|coding\[\d+\]\.(code|display))"
# Fields whose value is coded or short structured data, per resource type (an allow-list:
# anything else, e.g. DiagnosticReport.conclusion or a note, counts as free text).
_STRUCTURED: dict[str, re.Pattern[str]] = {
    "Observation": re.compile(
        rf"^(valueCodeableConcept\.{_CODED}|code\.{_CODED}|valueQuantity\.(value|unit))$"
    ),
    "Condition": re.compile(
        rf"^(code\.{_CODED}|stage\[\d+\]\.summary\.text"
        r"|extension\[\d+\]\.valueCodeableConcept\.text)$"
    ),
    "MedicationRequest": re.compile(
        rf"^(medicationCodeableConcept\.{_CODED}|dosageInstruction\[\d+\]\.text)$"
    ),
    "MedicationStatement": re.compile(rf"^(medicationCodeableConcept\.{_CODED}|status)$"),
    "Coverage": re.compile(r"^(class\[\d+\]\.value|payor\[\d+\]\.display)$"),
}
MIN_FREE_TEXT_QUOTE = 15


@dataclass(frozen=True)
class Verification:
    ok: bool
    reason: str = ""
    structured: bool = False
    biomarker: str | None = None


def resolve_path(resource: dict[str, Any], path: str) -> str | None:
    """Follow `a.b[0].c`. An `attachment.data` value is base64-decoded to text. None if absent."""
    value: Any = resource
    for step in path.split("."):
        match = _STEP.match(step)
        if match is None or not isinstance(value, dict):
            return None
        value = value.get(match.group(1))
        if match.group(2) is not None:
            index = int(match.group(2))
            if not isinstance(value, list) or index >= len(value):
                return None
            value = value[index]
    if path.endswith("attachment.data") and isinstance(value, str):
        try:
            return base64.b64decode(value, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    return value if isinstance(value, str) else None


def _find(bundle: FhirBundle, kind: str, rid: str) -> dict[str, Any] | None:
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") == kind and r.get("id") == rid:
            found: dict[str, Any] = r
            return found
    return None


def _biomarker(resource: dict[str, Any]) -> str | None:
    if resource.get("resourceType") != "Observation":
        return None
    codings = resource.get("code", {}).get("coding", [])
    code = codings[0].get("code") if codings else None
    return str(code) if code else None


def _free_text_match(quote: str, value: str) -> bool:
    q, v = normalise(quote), normalise(value)
    if len(q) < MIN_FREE_TEXT_QUOTE:
        return False
    return re.search(rf"(?<!\w){re.escape(q)}(?!\w)", v) is not None


def verify_chart_citation(bundle: FhirBundle, citation: ChartCitation) -> Verification:
    if not normalise(citation.quote):
        return Verification(False, "empty chart quote")
    match = _REF.match(citation.resource)
    if match is None:
        return Verification(False, f"bad resource reference {citation.resource!r}")
    kind = match.group(1)
    resource = _find(bundle, kind, match.group(2))
    if resource is None:
        return Verification(False, f"no resource {citation.resource} in the chart")
    value = resolve_path(resource, citation.path)
    if value is None:
        return Verification(False, f"path {citation.path!r} has no value in {citation.resource}")
    pattern = _STRUCTURED.get(kind)
    if pattern is not None and pattern.match(citation.path):
        if normalise(citation.quote) != normalise(value):
            return Verification(
                False, f"quote not found as the whole value of {citation.resource} {citation.path}"
            )
        return Verification(True, structured=True, biomarker=_biomarker(resource))
    if not _free_text_match(citation.quote, value):
        return Verification(False, f"quote not found in {citation.resource} {citation.path}")
    return Verification(True, structured=False, biomarker=_biomarker(resource))


def verify_policy_citation(citation: PolicyCitation, criterion_text: str) -> Verification:
    if not citation.quote.strip():
        return Verification(False, "empty policy quote")
    if quote_found(citation.quote, criterion_text):
        return Verification(True)
    return Verification(False, "policy quote is not a quote of the reviewed criterion text")


def _unknown(result: CriterionResult, note: str) -> VerifiedResult:
    return VerifiedResult(
        criterion_id=result.criterion_id,
        status="unknown",
        verified=False,
        structured_evidence=False,
        policy=result.policy,
        charts=result.charts,
        reasons=result.reasons,
        verification_note=note,
    )


def _uncovered_groups(checks: Sequence[Verification], groups: Sequence[Sequence[str]]) -> list[str]:
    """Biomarker groups (e.g. ("biomarker:EGFR",)) with no verified Observation of that marker."""
    cited = {c.biomarker for c in checks if c.biomarker}
    missing = []
    for group in groups:
        markers = {tag.split(":", 1)[1] for tag in group if tag.startswith("biomarker:")}
        if markers and not markers & cited:
            missing.append("|".join(sorted(markers)))
    return missing


def verify_criterion_result(
    result: CriterionResult,
    bundle: FhirBundle,
    criterion_text: str,
    evidence_groups: Sequence[Sequence[str]] = (),
    *,
    not_met_by_absence: bool = False,
) -> VerifiedResult:
    """Verify one result. Rules:
    - Met / Not met need a verified policy citation and at least one verified chart citation;
      a Met also needs one per biomarker group the criterion lists.
    - With `not_met_by_absence` (exclusions, preferred-product rules), "not_met" may rest on
      absence: nothing in the chart shows the exclusion or the intolerance. "met" still needs
      chart evidence.
    - Missing evidence may cite a note (e.g. "result pending"); every citation given must verify,
      and so must a policy citation if one is given.
    """
    if result.status == "unknown":
        return _unknown(result, "model reported unknown")
    absence_allowed = not_met_by_absence and result.status == "not_met"
    if result.policy is not None:
        policy_check = verify_policy_citation(result.policy, criterion_text)
        if not policy_check.ok:
            return _unknown(result, policy_check.reason)
    elif result.status != "missing_evidence" and not absence_allowed:
        return _unknown(result, "no policy citation")
    checks = [verify_chart_citation(bundle, c) for c in result.charts]
    failed = next((c for c in checks if not c.ok), None)
    if failed is not None:
        return _unknown(result, failed.reason)
    absence = absence_allowed and not checks
    if result.status in ("met", "met_fda_stand_in", "not_met") and not checks and not absence:
        return _unknown(result, "no chart citation")
    if result.status in ("met", "met_fda_stand_in") and not not_met_by_absence:
        uncovered = _uncovered_groups(checks, evidence_groups)
        if uncovered:
            return _unknown(result, f"no verified evidence for {', '.join(uncovered)}")
    note = "exclusion not found in the chart (absence)" if absence else "verified"
    return VerifiedResult(
        criterion_id=result.criterion_id,
        status=result.status,
        verified=True,
        structured_evidence=bool(checks) and all(c.structured for c in checks),
        policy=result.policy,
        charts=result.charts,
        reasons=result.reasons,
        verification_note=note,
    )
