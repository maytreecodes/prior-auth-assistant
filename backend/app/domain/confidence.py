"""Rule-based confidence (design §9, PRD FR-6). The model's own rating can only ever lower it.

Level:
- High: every criterion resolved with verified citations to structured FHIR fields.
- Medium: relies on free-text notes, an FDA-label stand-in, or a citation of absence.
- Low: a parse retry was needed, the chart has conflicting evidence, or the model rated itself low.

Score (0–1): each criterion is weighted by how well it is resolved (structured 1.0, free-text
note 0.8, FDA-label stand-in 0.85, unresolved 0), averaged, minus penalties for the Low
conditions and for a citation of absence. Thresholds from config cap the level, so a low score
can never be reported as High.
"""

from dataclasses import dataclass, field
from typing import Literal

from app.config import Thresholds
from app.domain.results import RESOLVED, VerifiedResult

Level = Literal["high", "medium", "low"]
_RANK: dict[Level, int] = {"low": 0, "medium": 1, "high": 2}

WEIGHT_STRUCTURED = 1.0
WEIGHT_FREE_TEXT = 0.8
WEIGHT_STAND_IN = 0.85
PENALTY_ABSENCE = 0.15
PENALTY_RETRY = 0.25
PENALTY_CONFLICT = 0.50
PENALTY_SELF_LOW = 0.30


@dataclass(frozen=True)
class ConfidenceInputs:
    results: list[VerifiedResult] = field(default_factory=list)
    parse_retry: bool = False
    conflicting_evidence: bool = False
    model_self_rating: Level | None = None
    pa_absence: bool = False  # the PA answer rests on a citation of absence (e.g. Medicare)


@dataclass(frozen=True)
class Confidence:
    level: Level
    score: float
    reasons: list[str]


def _lower(a: Level, b: Level) -> Level:
    return a if _RANK[a] <= _RANK[b] else b


def _weight(r: VerifiedResult) -> float:
    if r.status not in RESOLVED or not r.verified:
        return 0.0
    if r.status == "met_fda_stand_in":
        return WEIGHT_STAND_IN
    return WEIGHT_STRUCTURED if r.structured_evidence else WEIGHT_FREE_TEXT


def score_confidence(inputs: ConfidenceInputs, thresholds: Thresholds) -> Confidence:
    results = inputs.results
    reasons: list[str] = []
    level: Level = "high"
    score = sum(_weight(r) for r in results) / len(results) if results else 1.0

    resolved = [r for r in results if r.status in RESOLVED and r.verified]
    free_text = [
        r for r in resolved if r.status != "met_fda_stand_in" and not r.structured_evidence
    ]
    if free_text:
        level = _lower(level, "medium")
        reasons.append(f"{len(free_text)} result(s) rely on free-text notes")
    if any(r.status == "met_fda_stand_in" for r in results):
        level = _lower(level, "medium")
        reasons.append("uses the FDA-label stand-in for NCCN (needs the coordinator's check)")
    unresolved = [r for r in results if r not in resolved]
    if unresolved:
        level = _lower(level, "medium")
        reasons.append(f"{len(unresolved)} criterion result(s) not resolved")
    if inputs.pa_absence:
        level = _lower(level, "medium")
        score -= PENALTY_ABSENCE
        reasons.append("the PA answer is a citation of absence (no program lists the drug)")
    if inputs.parse_retry:
        level = "low"
        score -= PENALTY_RETRY
        reasons.append("the model's output needed a retry to parse")
    if inputs.conflicting_evidence:
        level = "low"
        score -= PENALTY_CONFLICT
        reasons.append("the chart has conflicting evidence")
    if inputs.model_self_rating is not None:
        if inputs.model_self_rating == "low":
            score -= PENALTY_SELF_LOW
            reasons.append("the model rated its own answer low")
        level = _lower(level, inputs.model_self_rating)

    score = max(0.0, min(1.0, score))
    if score < thresholds.medium:
        level = "low"
    elif score < thresholds.high:
        level = _lower(level, "medium")
    if not reasons:
        reasons.append("all criteria verified against structured chart data")
    return Confidence(level=level, score=round(score, 3), reasons=reasons)
