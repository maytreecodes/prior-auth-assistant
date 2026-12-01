"""The PRD §9 scorecard (Task 13 AC2, AC3). Pure functions over golden cases and outcomes.

Metrics are per golden case, except "PA needed", which is per drug (PRD §9). A case with no
outcome fails every metric it applies to, so a crash or a skipped case can never look like a pass.
`correct_unknown` covers only the cases built to test a correct Unknown / Not found.

"Met with valid citations" can only fail if a Met slips through unverified: the workflow already
turns a Met whose citation fails into Unknown. So `citations_rejected` is what shows the model
quoting something that isn't in the policy or the chart (an invented fact).
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from evals.golden import GoldenCase

SLOW_SECONDS = 60.0  # PRD §9: "under ~60 s" per case
MET = frozenset({"met", "met_fda_stand_in"})


@dataclass(frozen=True)
class DrugOutcome:
    hcpcs: str
    pa_required: bool | None
    criteria: dict[str, str]
    met_unverified: list[str]  # criteria counted as met whose citations didn't verify
    # criteria the model answered with a quote that failed the check (made up or misquoted)
    rejected_citations: list[str] = field(default_factory=list)
    # Task 32: why each Unknown is Unknown: {criterion_id: {"note": ..., "model_reasons": ...}}.
    # Saved for explaining a run afterwards; no metric reads it.
    unknown_reasons: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class CaseOutcome:
    case_id: str
    status: str
    drugs: list[DrugOutcome]
    invented: int  # criterion ids the model made up (dropped and logged)
    seconds: float
    drift: bool | None = None
    drift_citation: str | None = None
    cases_created: int | None = None


@dataclass(frozen=True)
class Metric:
    passed: int
    total: int
    failing: list[str] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return 1.0 if self.total == 0 else self.passed / self.total


@dataclass(frozen=True)
class Scorecard:
    path_correct: Metric
    met_citations_valid: Metric
    citations_rejected: Metric
    invented_facts: int
    correct_unknown: Metric
    pa_needed_correct: Metric
    criteria_correct: Metric
    mean_seconds: float
    max_seconds: float
    slow_cases: list[str]


def _path_ok(case: GoldenCase, out: CaseOutcome) -> bool:
    exp = case.expected
    if out.status != exp.status.value:
        return False
    if exp.drift is not None:
        citation = out.drift_citation or ""
        if out.drift is not exp.drift.drift or exp.drift.citation_contains not in citation:
            return False
    return exp.duplicate is None or out.cases_created == exp.duplicate.cases_created


def _drugs_by_code(out: CaseOutcome) -> dict[str, DrugOutcome]:
    return {d.hcpcs: d for d in out.drugs}


def _unexpected_drugs(case: GoldenCase, out: CaseOutcome) -> list[str]:
    expected = {d.hcpcs for d in case.expected.drugs}
    return [d.hcpcs for d in out.drugs if d.hcpcs not in expected]


def _pa_needed(cases: list[GoldenCase], outcomes: dict[str, CaseOutcome]) -> Metric:
    """Per drug: each expected drug's decision, plus every drug that shouldn't be there."""
    items: list[tuple[str, bool]] = []
    for case in cases:
        out = outcomes.get(case.id)
        got = _drugs_by_code(out) if out else {}
        for d in case.expected.drugs:
            ok = d.hcpcs in got and got[d.hcpcs].pa_required is d.pa_required
            items.append((f"{case.id}:{d.hcpcs}", ok))
        if out:
            items += [(f"{case.id}:{code}", False) for code in _unexpected_drugs(case, out)]
    failing = [name for name, ok in items if not ok]
    return Metric(len(items) - len(failing), len(items), failing)


def _criteria_ok(case: GoldenCase, out: CaseOutcome) -> bool:
    if _unexpected_drugs(case, out):
        return False
    got = _drugs_by_code(out)
    for d in case.expected.drugs:
        actual = got[d.hcpcs].criteria if d.hcpcs in got else {}
        if any(actual.get(cid) != status for cid, status in d.criteria.items()):
            return False
    return True


def _citations_ok(case: GoldenCase, out: CaseOutcome) -> bool:
    return not any(d.met_unverified for d in out.drugs)


def _nothing_rejected(case: GoldenCase, out: CaseOutcome) -> bool:
    return not any(d.rejected_citations for d in out.drugs)


def _unknown_ok(case: GoldenCase, out: CaseOutcome) -> bool:
    """A correct Unknown: the right path and statuses, with nothing invented or misquoted."""
    return (
        _path_ok(case, out)
        and _criteria_ok(case, out)
        and out.invented == 0
        and _nothing_rejected(case, out)
    )


def _metric(
    cases: list[GoldenCase],
    outcomes: dict[str, CaseOutcome],
    check: Callable[[GoldenCase, CaseOutcome], bool],
) -> Metric:
    failing = [c.id for c in cases if c.id not in outcomes or not check(c, outcomes[c.id])]
    return Metric(len(cases) - len(failing), len(cases), failing)


def score(cases: list[GoldenCase], outcomes: list[CaseOutcome]) -> Scorecard:
    by_id = {o.case_id: o for o in outcomes}
    ran = [by_id[c.id] for c in cases if c.id in by_id]
    seconds = [o.seconds for o in ran]
    return Scorecard(
        path_correct=_metric(cases, by_id, _path_ok),
        met_citations_valid=_metric(cases, by_id, _citations_ok),
        citations_rejected=_metric(cases, by_id, _nothing_rejected),
        invented_facts=sum(o.invented for o in ran),
        correct_unknown=_metric([c for c in cases if c.tests_unknown], by_id, _unknown_ok),
        pa_needed_correct=_pa_needed(cases, by_id),
        criteria_correct=_metric(cases, by_id, _criteria_ok),
        mean_seconds=sum(seconds) / len(seconds) if seconds else 0.0,
        max_seconds=max(seconds, default=0.0),
        slow_cases=[o.case_id for o in ran if o.seconds > SLOW_SECONDS],
    )
