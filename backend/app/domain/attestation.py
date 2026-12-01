"""A missing prescriber attestation is "Information missing", not "Doesn't meet" (Task 29).

An attestation is a signed statement by the prescribing doctor (UHC `PPC-attestation`). When the
chart has none, the useful next step is to ask the prescriber for it, so a "not met" that rests
only on absence becomes "missing evidence". A "not met" that cites the chart (a documented
refusal to attest) is left alone. It assumes no exclusion needs an attestation (true today: only
the product rule `PPC-attestation` does); an exclusion's "not met" means it doesn't apply.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from app.domain.results import VerifiedResult

ATTESTATION_NOTE = "no prescriber attestation found in the chart"
_ATTESTATION_ONLY = ["prescriber_attestation"]


def attestation_missing(
    results: Sequence[VerifiedResult], evidence_needed: Mapping[str, Sequence[str]]
) -> list[VerifiedResult]:
    """A new list, same order. Only a `not_met` with no chart citations, whose criterion needs
    exactly `[prescriber_attestation]`, changes: status and note; everything else is kept."""
    return [
        replace(r, status="missing_evidence", verification_note=ATTESTATION_NOTE)
        if _rests_on_missing_attestation(r, evidence_needed.get(r.criterion_id, ()))
        else r
        for r in results
    ]


def _rests_on_missing_attestation(result: VerifiedResult, needed: Sequence[str]) -> bool:
    return result.status == "not_met" and not result.charts and list(needed) == _ATTESTATION_ONLY
