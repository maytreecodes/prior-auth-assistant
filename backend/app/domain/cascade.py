"""Speed cascade risk rules (Task 19). After the fast pass, code (not AI) picks the answers that are
easy to get wrong with the model's thinking off; only those are re-checked with thinking on.

- Rule A: an exclusion cleared ("not_met") that is about prior therapy, when the chart holds a
  prior-therapy record (MedicationStatement). Golden G12: the fast pass missed the progression.
- Rule B: a criterion "not_met" while the chart has no result for a biomarker test it needs, which
  usually means the result is still pending (missing evidence). Golden G02.
- Rule C: the fast answer is Unknown, or the fast pass rated itself low (then every answer).

Never re-checked: a verified met, a criterion whose text isn't in the policy chunks, and an
Unknown caused by a policy exception. Rule-decided results never reach this function.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.citations import biomarker_code
from app.domain.packet import MET
from app.domain.results import CriterionStatus
from app.ports.chart import FhirBundle

Rule = Literal["A", "B", "C"]
Kind = Literal["criterion", "exclusion", "product"]
SelfRating = Literal["high", "medium", "low"]

_BIOMARKER = "biomarker:"


@dataclass(frozen=True)
class RiskInput:
    criterion_id: str
    kind: Kind
    status: CriterionStatus  # the fast answer's status after verification
    evidence_groups: tuple[tuple[str, ...], ...]
    in_policy_chunks: bool = True
    exception_reported: bool = False


def _resources(bundle: FhirBundle, kind: str) -> list[dict[str, object]]:
    return [
        e.get("resource", {})
        for e in bundle.get("entry", [])
        if e.get("resource", {}).get("resourceType") == kind
    ]


def _observed_markers(bundle: FhirBundle) -> set[str]:
    return {code for obs in _resources(bundle, "Observation") if (code := biomarker_code(obs))}


def _rule_a(item: RiskInput, has_prior_therapy: bool) -> bool:
    mentions_prior = any("prior_therapy" in group for group in item.evidence_groups)
    return (
        item.kind == "exclusion"
        and item.status == "not_met"
        and mentions_prior
        and has_prior_therapy
    )


def _rule_b(item: RiskInput, observed: set[str]) -> bool:
    if item.kind != "criterion" or item.status != "not_met":
        return False
    for group in item.evidence_groups:
        markers = {t.removeprefix(_BIOMARKER) for t in group if t.startswith(_BIOMARKER)}
        if markers and not markers & observed:
            return True
    return False


def risky(
    inputs: Sequence[RiskInput], bundle: FhirBundle, *, fast_self_rating: SelfRating | None
) -> dict[str, Rule]:
    """criterion id → the rule that makes it risky, in input order, for the ones to re-check."""
    has_prior_therapy = bool(_resources(bundle, "MedicationStatement"))
    observed = _observed_markers(bundle)
    out: dict[str, Rule] = {}
    for item in inputs:
        if item.status in MET or not item.in_policy_chunks or item.exception_reported:
            continue
        if _rule_a(item, has_prior_therapy):
            out[item.criterion_id] = "A"
        elif _rule_b(item, observed):
            out[item.criterion_id] = "B"
        elif item.status == "unknown" or fast_self_rating == "low":
            out[item.criterion_id] = "C"
    return out
