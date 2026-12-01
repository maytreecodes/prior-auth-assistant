"""Authorization drift (PRD FR-14, design §7): does a regimen change still fit the approval?

Deterministic, no LLM. A change drifts when it adds a code that needs PA under the plan's list and
that the approval doesn't cover — a new drug (UHC: "Adding a new injectable chemotherapy drug…
will require new authorization") or a different product code (Aetna: J9271 → J9277). Stopping a
drug doesn't drift (Proposal). The same regimen, in any order, doesn't drift.

A new code for the same medicine (Keytruda → Keytruda Qlex, Avastin → Mvasi) is a *product code
change*: still drift, but cited with the PA-list rule for the new code. The plan's "new drug"
rule is cited only when a different medicine is added (round 2, Proposal).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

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
    product_changes: tuple[tuple[str, str], ...] = ()  # (old code, new code), same molecule
    new_drugs: tuple[str, ...] = ()  # added codes that need PA and aren't a product swap


def _codes(codes: Sequence[str]) -> list[str]:
    try:
        return [normalise_code(c) for c in codes]
    except InvalidCode as exc:
        raise ValueError(str(exc)) from None


def _product_changes(
    needs_pa: Sequence[str], removed: Sequence[str], molecule_of: Mapping[str, str]
) -> tuple[tuple[str, str], ...]:
    """Each added code paired with the removed code of the same molecule, if there is one."""
    pairs = []
    for new in needs_pa:
        old = next(
            (r for r in removed if new in molecule_of and molecule_of.get(r) == molecule_of[new]),
            None,
        )
        if old is not None:
            pairs.append((old, new))
    return tuple(pairs)


def compare_regimens(
    approved: Sequence[str],
    new: Sequence[str],
    pa_list: PaRequirementList,
    on: date | None = None,
    *,
    molecule_of: Mapping[str, str] | None = None,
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
    changes = _product_changes(needs_pa, removed, molecule_of or {})
    changed_new = {n for _, n in changes}
    replaced = {o for o, _ in changes}
    new_drugs = [c for c in needs_pa if c not in changed_new]
    stopped = [r for r in removed if r not in replaced]
    parts = []
    if new_drugs:
        parts.append(f"{', '.join(new_drugs)} needs PA and is not covered by the existing approval")
    if changes:
        swaps = ", ".join(f"{n} replaces {o}" for o, n in changes)
        parts.append(f"product code changed: {swaps}; not covered by the existing approval")
    if stopped:
        parts.append(f"stopped {', '.join(stopped)}")
    rule = pa_list.drift_rule
    if new_drugs and rule is not None:
        citation = PaCitation(pa_list.document, rule.section, rule.page, rule.quote)
    else:
        citation = decide(pa_list, (new_drugs or [n for _, n in changes])[0], on=on).citation
    return DriftResult(True, added, removed, "; ".join(parts), citation, changes, tuple(new_drugs))


DriftReasonCode = Literal[
    "new_drug", "product_code_change", "plan_changed", "stopped_only", "covered"
]


def drift_reason_code(result: DriftResult, plan_changed: bool) -> DriftReasonCode:
    """A short code for the `drift_checked` log line (Task 33). A new drug wins over a product
    code change when one order has both."""
    if plan_changed:
        return "plan_changed"
    if result.drift:
        return "new_drug" if result.new_drugs else "product_code_change"
    return "stopped_only" if result.removed and not result.added else "covered"


def plan_drift(
    approved_plan: str, current_plan: str | None, new_codes: Sequence[str]
) -> DriftResult | None:
    """An approval belongs to a plan: a changed plan is drift for the whole new order. None when
    the plan is the same (then the regimens are compared)."""
    if current_plan == approved_plan:
        return None
    return DriftResult(
        True,
        tuple(sorted(set(new_codes))),
        (),
        f"the patient's plan changed from {approved_plan} to {current_plan} since the approval",
        None,
    )
