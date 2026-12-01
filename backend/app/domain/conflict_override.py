"""Conflicting biomarker results force Unknown on the rules they touch (Task 26, golden case G8).

The model may mark a rule "met" from whichever of two disagreeing results suits it. The agent must
not choose between them, so a rule that depends on a conflicting biomarker is Unknown.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from app.domain.conflicts import Conflict
from app.domain.results import VerifiedResult


def conflict_note(biomarkers: Sequence[str]) -> str:
    return f"conflicting {' and '.join(biomarkers)} results in the chart"


def force_unknown_on_conflicts(
    results: Sequence[VerifiedResult],
    markers: Mapping[str, Collection[str]],
    conflicts: Sequence[Conflict],
) -> list[VerifiedResult]:
    """Each criterion or exclusion result touched by a conflict becomes Unknown.

    `markers` maps each criterion and exclusion id to the biomarkers its `evidence_needed` names;
    a result whose id isn't a key (a product rule) is never changed. A result is touched when it
    names a conflicting biomarker or cites one of the conflicting Observations. The model's
    reasons and citations are kept, so a person can see what it claimed.
    """
    out = []
    for result in results:
        touched = _touching(result, markers, conflicts)
        if touched:
            result = replace(
                result,
                status="unknown",
                verified=False,
                verification_note=conflict_note(touched),
            )
        out.append(result)
    return out


def _touching(
    result: VerifiedResult,
    markers: Mapping[str, Collection[str]],
    conflicts: Sequence[Conflict],
) -> list[str]:
    if result.criterion_id not in markers:
        return []
    named = markers[result.criterion_id]
    cited = {c.resource for c in result.charts}
    return [
        c.biomarker for c in conflicts if c.biomarker in named or cited.intersection(c.resources)
    ]
