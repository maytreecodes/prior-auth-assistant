"""Criterion result types shared by citation checks, confidence and routing (design §7–§9)."""

from dataclasses import dataclass, replace
from typing import Literal

# "met_fda_stand_in" is set by code, never by the model: a UHC criterion that defers to the
# NCCN Compendium, judged met against the public FDA label (PRD FR-4a).
CriterionStatus = Literal["met", "met_fda_stand_in", "not_met", "missing_evidence", "unknown"]
RESOLVED: frozenset[str] = frozenset({"met", "met_fda_stand_in", "not_met"})


@dataclass(frozen=True)
class ChartCitation:
    """A FHIR resource reference, a field path inside it, and a verbatim quote of its value."""

    resource: str  # e.g. "Observation/abc-egfr"
    path: str  # e.g. "valueCodeableConcept.text" or "content[0].attachment.data"
    quote: str


@dataclass(frozen=True)
class PolicyCitation:
    quote: str
    document_id: str | None = None
    section: str | None = None
    page: int | None = None
    version: str | None = None
    as_of: str | None = None  # the cited document's retrieval date
    url: str | None = None
    chunk_ids: tuple[str, ...] = ()  # 1–3 consecutive chunks of one section (design D10)


@dataclass(frozen=True)
class CriterionResult:
    """What the model (or a rule) claims about one criterion, before verification."""

    criterion_id: str
    status: CriterionStatus
    policy: PolicyCitation | None
    charts: tuple[ChartCitation, ...]
    reasons: str
    # The model says the chart shows the criterion's `human_review_if` exception.
    exception_reported: bool = False


@dataclass(frozen=True)
class VerifiedResult:
    """A criterion result after the strict citation check (design D10)."""

    criterion_id: str
    status: CriterionStatus
    verified: bool
    structured_evidence: bool  # every chart quote comes from a coded field, not free text
    policy: PolicyCitation | None
    charts: tuple[ChartCitation, ...]
    reasons: str
    verification_note: str
    caution: str | None = None  # the reviewer's note on the criterion, shown with the result


def adjust_stand_in(v: VerifiedResult) -> VerifiedResult:
    """FR-4a: met against the FDA label → "Met (FDA-label stand-in)"; anything else → Unknown."""
    if v.status == "met":
        return replace(v, status="met_fda_stand_in")
    if v.status == "unknown":
        return v
    return replace(v, status="unknown", verification_note="FDA label stand-in doesn't support it")


# Why a criterion has no answer (Task 33). The eval imports these to tell them from a rejection.
NO_RESULT_NOTE = "the model gave no result"
PARSE_FAILURE_NOTE = "parse failure"
UNREACHABLE_NOTE = "the model couldn't be reached"
_UNREACHABLE_KINDS = frozenset({"provider_error", "provider_unavailable"})


def missing_answer_note(failed: bool, validation: str | None) -> str:
    """A failed call is "parse failure" only when the answer was unreadable (or the prompt was
    refused, as before); a timeout or provider error says so."""
    if not failed:
        return NO_RESULT_NOTE
    return UNREACHABLE_NOTE if validation in _UNREACHABLE_KINDS else PARSE_FAILURE_NOTE
