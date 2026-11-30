"""Detect conflicting biomarker results in a chart (golden case G8).

Two results for the same biomarker conflict when one says the alteration was detected and the
other says it was not. The agent must not choose between them: the case goes to human review.
"""

import re
from dataclasses import dataclass

from app.ports.chart import FhirBundle

_NEGATIVE = re.compile(
    r"\bnot detected\b|\bnegative\b|\bno [a-z0-9\- ]*(mutation|fusion|rearrangement)", re.I
)
_POSITIVE = re.compile(r"\bdetected\b|\bpositive\b", re.I)


@dataclass(frozen=True)
class Conflict:
    biomarker: str
    resources: tuple[str, ...]


def _clause_polarity(clause: str) -> str | None:
    if _NEGATIVE.search(clause):
        return "negative"
    if _POSITIVE.search(clause):
        return "positive"
    return None


def _polarity(value: str) -> str | None:
    """negative / positive, or "mixed" when clauses disagree ("exon 19 deletion detected;
    T790M not detected"). A mixed value is treated as a conflict: a person should read it."""
    found = {p for c in re.split(r"[;,]", value) if (p := _clause_polarity(c))}
    if len(found) > 1:
        return "mixed"
    return found.pop() if found else None


def find_conflicts(bundle: FhirBundle, markers: set[str] | None = None) -> list[Conflict]:
    """Conflicts per biomarker. `markers` limits this to the ones a drug's criteria use, so an
    unrelated conflict doesn't hold up a clear answer. (Conflicts stated only in free-text
    notes are not detected: a known limitation.)"""
    by_marker: dict[str, list[tuple[str, str]]] = {}
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") != "Observation":
            continue
        codings = r.get("code", {}).get("coding", [])
        value = r.get("valueCodeableConcept", {}).get("text", "")
        polarity = _polarity(value) if value else None
        if not codings or polarity is None:
            continue
        if markers is not None and codings[0].get("code") not in markers:
            continue
        by_marker.setdefault(codings[0].get("code", ""), []).append(
            (f"Observation/{r.get('id')}", polarity)
        )
    conflicts = []
    for marker, results in sorted(by_marker.items()):
        if len({p for _, p in results}) > 1 or any(p == "mixed" for _, p in results):
            conflicts.append(Conflict(marker, tuple(ref for ref, _ in results)))
    return conflicts
