"""Per-drug outcome and case routing (design §8).

Per drug, in this order:
1. PA not required → NO_PA_REQUIRED.
2. Fail-safe signals → NEEDS_HUMAN_REVIEW: a parse failure, conflicting chart evidence, an
   unsupported payer/drug, or nothing evaluated. (Proposal: checked before "Not met", so an
   untrustworthy result is never presented as a confident denial — golden G8/G9/G10.)
3. Any criterion Not met, or any exclusion that applies → NOT_MET.
4. Any Missing evidence → NEEDS_DOCS.
5. Any Unknown, an exclusion we couldn't resolve, or Low confidence → NEEDS_HUMAN_REVIEW.
6. Otherwise READY_FOR_REVIEW ("Met (FDA-label stand-in)" counts as met; the NCCN checkbox is
   enforced at handoff).
The case takes the most cautious drug outcome:
NEEDS_HUMAN_REVIEW > NOT_MET > NEEDS_DOCS > READY_FOR_REVIEW > NO_PA_REQUIRED.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.domain.confidence import Level
from app.domain.results import VerifiedResult

Outcome = Literal[
    "NO_PA_REQUIRED", "READY_FOR_REVIEW", "NEEDS_DOCS", "NOT_MET", "NEEDS_HUMAN_REVIEW"
]
PRIORITY: tuple[Outcome, ...] = (
    "NEEDS_HUMAN_REVIEW",
    "NOT_MET",
    "NEEDS_DOCS",
    "READY_FOR_REVIEW",
    "NO_PA_REQUIRED",
)


@dataclass(frozen=True)
class DrugInputs:
    pa_required: bool
    criteria: list[VerifiedResult] = field(default_factory=list)
    # An exclusion result "met" means the exclusion applies to this patient.
    exclusions: list[VerifiedResult] = field(default_factory=list)
    parse_failure: bool = False
    conflicting_evidence: bool = False
    unsupported: bool = False


def drug_outcome(drug: DrugInputs, confidence: Level) -> Outcome:
    if not drug.pa_required:
        return "NO_PA_REQUIRED"
    if drug.parse_failure or drug.conflicting_evidence or drug.unsupported or not drug.criteria:
        return "NEEDS_HUMAN_REVIEW"
    statuses = [r.status for r in drug.criteria]
    exclusions = [r.status for r in drug.exclusions]
    if "not_met" in statuses or "met" in exclusions:
        return "NOT_MET"
    if "missing_evidence" in statuses:
        return "NEEDS_DOCS"
    if "unknown" in statuses or any(s in ("unknown", "missing_evidence") for s in exclusions):
        return "NEEDS_HUMAN_REVIEW"
    if confidence == "low":
        return "NEEDS_HUMAN_REVIEW"
    return "READY_FOR_REVIEW"


def route_case(outcomes: Sequence[Outcome]) -> Outcome:
    if not outcomes:
        return "NEEDS_HUMAN_REVIEW"
    return min(outcomes, key=PRIORITY.index)


BUNDLED_NOTE = "part of the regimen request; decided with the target drug"
NO_CRITERIA_NOTE = "PA is required but no reviewed criteria exist for this drug"


def non_target_outcome(bundled_target: bool) -> tuple[Outcome | None, str]:
    """A drug that needs PA but isn't a target drug has no reviewed criteria of its own: in a
    regimen request it is decided with the target drug; otherwise a person reviews it."""
    if bundled_target:
        return None, BUNDLED_NOTE
    return "NEEDS_HUMAN_REVIEW", NO_CRITERIA_NOTE


# Task 28: an order with a code the catalog doesn't support gets PA answers only.
UNSUPPORTED_NOTE = "this drug isn't supported yet, so no PA answer or rules check"
NOT_CHECKED_NOTE = "not checked: the order includes a drug that isn't supported"


def unsupported_order_outcome(pa_required: bool) -> tuple[Outcome, str | None]:
    """A supported drug in an order with an unsupported code: no criteria are checked, so the
    PA answer decides (confidence never comes into it)."""
    outcome = drug_outcome(DrugInputs(pa_required=pa_required, unsupported=True), "low")
    return outcome, NOT_CHECKED_NOTE if outcome == "NEEDS_HUMAN_REVIEW" else None
