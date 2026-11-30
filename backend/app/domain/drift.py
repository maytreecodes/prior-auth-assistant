"""Authorization drift (PRD FR-14, design §7): does a regimen change still fit the approval?

Deterministic, no LLM. A change drifts when it adds a code that needs PA under the plan's list and
that the approval doesn't cover — a new drug (UHC: "Adding a new injectable chemotherapy drug…
will require new authorization") or a different product code (Aetna: J9271 → J9277). Stopping a
drug doesn't drift (Proposal). The same regimen, in any order, doesn't drift.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from app.domain.pa_requirements import (
    InvalidCode,
    PaCitation,
    PaRequirementList,
    decide,
    normalise_code,
)


@dataclass(frozen=True)
class DriftResult:
    drift: bool
    added: tuple[str, ...]
    removed: tuple[str, ...]
    reason: str
    citation: PaCitation | None


def _codes(codes: Sequence[str]) -> list[str]:
    try:
        return [normalise_code(c) for c in codes]
    except InvalidCode as exc:
        raise ValueError(str(exc)) from None


def compare_regimens(
    approved: Sequence[str],
    new: Sequence[str],
    pa_list: PaRequirementList,
    on: date | None = None,
) -> DriftResult:
    on = on or datetime.now(UTC).date()
    old, now = set(_codes(approved)), set(_codes(new))
    added, removed = tuple(sorted(now - old)), tuple(sorted(old - now))
    needs_pa = [c for c in added if decide(pa_list, c, on=on).required]
    if not needs_pa:
        reason = "no new code that needs PA" + (
            f"; stopped {', '.join(removed)}" if removed else ""
        )
        return DriftResult(False, added, removed, reason, None)
    rule = pa_list.drift_rule
    if rule is not None:
        citation = PaCitation(pa_list.document, rule.section, rule.page, rule.quote)
    else:
        citation = decide(pa_list, needs_pa[0], on=on).citation
    reason = f"{', '.join(needs_pa)} needs PA and is not covered by the existing approval" + (
        f" (replaces {', '.join(removed)})" if removed else ""
    )
    return DriftResult(True, added, removed, reason, citation)
