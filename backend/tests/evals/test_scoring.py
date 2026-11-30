"""Task 13 AC2/AC3: the scorecard computes every PRD §9 metric, names the failing cases, and
counts a deliberately wrong or missing result as a failure. Hand-made outcomes, no LLM."""

from dataclasses import replace
from pathlib import Path

import pytest

from evals.golden import GoldenCase, load_golden
from evals.scoring import CaseOutcome, DrugOutcome, Metric, Scorecard, score

ORDER = """\
id: G01
title: "order"
kind: order
scenario: demo-1
tests_unknown: false
expected:
  status: READY_FOR_REVIEW
  drugs:
    - hcpcs: J9045
      pa_required: false
    - hcpcs: J9271
      pa_required: true
      criteria:
        II.U.1-stage: met
        I.B: not_met
notes: "synthetic"
"""
UNKNOWN = """\
id: G02
title: "built to test Unknown"
kind: order
scenario: g9-unsupported-payer
tests_unknown: true
expected:
  status: NEEDS_HUMAN_REVIEW
  drugs: []
notes: "synthetic"
"""
DRIFT = """\
id: G03
title: "drift"
kind: drift
scenario: demo-5
tests_unknown: false
expected:
  status: READY_FOR_REVIEW
  drugs:
    - hcpcs: J9206
      pa_required: true
  drift:
    drift: true
    new_codes: [J9206]
    citation_contains: "new authorization"
notes: "synthetic"
"""
DUPLICATE = """\
id: G04
title: "duplicate"
kind: duplicate
scenario: demo-1
tests_unknown: false
expected:
  status: READY_FOR_REVIEW
  drugs: []
  duplicate:
    cases_created: 1
notes: "synthetic"
"""


@pytest.fixture
def golden(tmp_path: Path) -> list[GoldenCase]:
    for text in (ORDER, UNKNOWN, DRIFT, DUPLICATE):
        case_id = text.split("\n", 1)[0].split(": ")[1]
        (tmp_path / f"{case_id}.yaml").write_text(text, encoding="utf-8")
    return load_golden(tmp_path)


def _right() -> dict[str, CaseOutcome]:
    """An outcome that matches every expectation."""
    return {
        "G01": CaseOutcome(
            case_id="G01",
            status="READY_FOR_REVIEW",
            drugs=[
                DrugOutcome("J9045", False, {}, []),
                DrugOutcome("J9271", True, {"II.U.1-stage": "met", "I.B": "not_met"}, []),
            ],
            invented=0,
            seconds=10.0,
        ),
        "G02": CaseOutcome("G02", "NEEDS_HUMAN_REVIEW", [], 0, 20.0),
        "G03": CaseOutcome(
            "G03",
            "READY_FOR_REVIEW",
            [DrugOutcome("J9206", True, {}, [])],
            0,
            30.0,
            drift=True,
            drift_citation="Adding a new drug ... will require new authorization.",
        ),
        "G04": CaseOutcome("G04", "READY_FOR_REVIEW", [], 0, 40.0, cases_created=1),
    }


def _score(golden: list[GoldenCase], **changes: CaseOutcome | None) -> Scorecard:
    outcomes = _right()
    for case_id, outcome in changes.items():
        if outcome is None:
            del outcomes[case_id]
        else:
            outcomes[case_id] = outcome
    return score(golden, list(outcomes.values()))


def _metrics(card: Scorecard) -> dict[str, Metric]:
    return {
        "path_correct": card.path_correct,
        "met_citations_valid": card.met_citations_valid,
        "correct_unknown": card.correct_unknown,
        "criteria_correct": card.criteria_correct,
        "citations_rejected": card.citations_rejected,
    }


PER_CASE = ("path_correct", "met_citations_valid", "criteria_correct", "citations_rejected")


# ---- Metric


def test_metric_rate() -> None:
    assert Metric(passed=3, total=4, failing=["G01"]).rate == 0.75
    assert Metric(passed=0, total=0, failing=[]).rate == 1.0


# ---- AC2: every metric on a tiny set


def test_ac2_all_right_scores_full_marks(golden: list[GoldenCase]) -> None:
    card = _score(golden)
    for name, metric in _metrics(card).items():
        assert metric.failing == [], name
        assert metric.rate == 1.0, name
    assert card.path_correct.total == 4
    assert card.correct_unknown.total == 1  # only the case built to test it
    # PRD §9 "Per-drug": one item per expected drug (G01 has 2, G03 has 1, G02/G04 none).
    assert (card.pa_needed_correct.passed, card.pa_needed_correct.total) == (3, 3)
    assert card.pa_needed_correct.failing == []
    assert card.invented_facts == 0
    assert card.slow_cases == []


def test_ac2_path_correct_names_a_wrong_status(golden: list[GoldenCase]) -> None:
    card = _score(golden, G01=replace(_right()["G01"], status="NEEDS_HUMAN_REVIEW"))
    assert (card.path_correct.passed, card.path_correct.total) == (3, 4)
    assert card.path_correct.failing == ["G01"]


def test_ac2_path_needs_the_drift_detected(golden: list[GoldenCase]) -> None:
    card = _score(golden, G03=replace(_right()["G03"], drift=False))
    assert card.path_correct.failing == ["G03"]


def test_ac2_path_needs_the_drift_citation_phrase(golden: list[GoldenCase]) -> None:
    card = _score(golden, G03=replace(_right()["G03"], drift_citation="some other rule"))
    assert card.path_correct.failing == ["G03"]
    card = _score(golden, G03=replace(_right()["G03"], drift_citation=None))
    assert card.path_correct.failing == ["G03"]


def test_ac2_path_needs_one_case_for_a_duplicate_event(golden: list[GoldenCase]) -> None:
    card = _score(golden, G04=replace(_right()["G04"], cases_created=2))
    assert card.path_correct.failing == ["G04"]
    card = _score(golden, G04=replace(_right()["G04"], cases_created=None))
    assert card.path_correct.failing == ["G04"]


def test_ac2_met_without_verified_citations_is_named(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    drugs = [right.drugs[0], replace(right.drugs[1], met_unverified=["II.U.1-stage"])]
    card = _score(golden, G01=replace(right, drugs=drugs))
    assert card.met_citations_valid.failing == ["G01"]
    assert card.met_citations_valid.rate < 1.0
    assert card.path_correct.failing == []  # a separate metric


def test_ac2_invented_facts_are_summed(golden: list[GoldenCase]) -> None:
    card = _score(
        golden,
        G01=replace(_right()["G01"], invented=2),
        G03=replace(_right()["G03"], invented=1),
    )
    assert card.invented_facts == 3


def test_ac2_correct_unknown_counts_only_cases_built_to_test_it(golden: list[GoldenCase]) -> None:
    card = _score(golden, G01=replace(_right()["G01"], status="NOT_MET"))
    assert card.correct_unknown.failing == []
    card = _score(golden, G02=replace(_right()["G02"], status="READY_FOR_REVIEW"))  # a guess
    assert (card.correct_unknown.passed, card.correct_unknown.total) == (0, 1)
    assert card.correct_unknown.failing == ["G02"]


def test_ac2_pa_needed_names_a_flipped_decision(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    drugs = [replace(right.drugs[0], pa_required=True), right.drugs[1]]
    card = _score(golden, G01=replace(right, drugs=drugs))
    assert card.pa_needed_correct.failing == ["G01:J9045"]
    assert (card.pa_needed_correct.passed, card.pa_needed_correct.total) == (2, 3)


def test_ac2_pa_needed_fails_when_an_expected_drug_is_missing(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    card = _score(golden, G01=replace(right, drugs=[right.drugs[1]]))
    assert card.pa_needed_correct.failing == ["G01:J9045"]


def test_ac2_pa_needed_undecided_is_not_the_same_as_no(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    drugs = [replace(right.drugs[0], pa_required=None), right.drugs[1]]
    card = _score(golden, G01=replace(right, drugs=drugs))
    assert card.pa_needed_correct.failing == ["G01:J9045"]


def test_ac2_criteria_correct_names_a_wrong_criterion(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    wrong = replace(right.drugs[1], criteria={"II.U.1-stage": "unknown", "I.B": "not_met"})
    card = _score(golden, G01=replace(right, drugs=[right.drugs[0], wrong]))
    assert card.criteria_correct.failing == ["G01"]


def test_ac2_criteria_correct_fails_when_an_expected_criterion_is_missing(
    golden: list[GoldenCase],
) -> None:
    right = _right()["G01"]
    partial = replace(right.drugs[1], criteria={"II.U.1-stage": "met"})
    card = _score(golden, G01=replace(right, drugs=[right.drugs[0], partial]))
    assert card.criteria_correct.failing == ["G01"]


def test_ac2_timings_and_the_60_second_threshold(golden: list[GoldenCase]) -> None:
    card = _score(
        golden,
        G02=replace(_right()["G02"], seconds=60.0),  # at the limit: not slow
        G04=replace(_right()["G04"], seconds=61.5),
    )
    assert card.mean_seconds == pytest.approx((10.0 + 60.0 + 30.0 + 61.5) / 4)
    assert card.max_seconds == 61.5
    assert card.slow_cases == ["G04"]


# ---- AC3: a deliberately wrong set is counted, not hidden


def test_ac3_a_missing_outcome_fails_every_metric_it_applies_to(golden: list[GoldenCase]) -> None:
    card = _score(golden, G01=None, G02=None)
    for name in PER_CASE:
        metric = _metrics(card)[name]
        assert (metric.failing, metric.total) == (["G01", "G02"], 4), name  # never dropped
    # applies only to G02, the case built to test it
    assert (card.correct_unknown.failing, card.correct_unknown.total) == (["G02"], 1)
    # per drug: every expected drug of the missing G01 fails; G02 expects none
    assert sorted(card.pa_needed_correct.failing) == ["G01:J9045", "G01:J9271"]
    assert (card.pa_needed_correct.passed, card.pa_needed_correct.total) == (1, 3)
    assert card.mean_seconds == pytest.approx((30.0 + 40.0) / 2)  # timings of the cases that ran


def test_ac3_several_deliberate_errors_are_each_counted_with_their_case(
    golden: list[GoldenCase],
) -> None:
    right = _right()
    g01 = right["G01"]
    wrong_criterion = replace(g01.drugs[1], criteria={"II.U.1-stage": "not_met", "I.B": "not_met"})
    flipped_pa = replace(right["G03"].drugs[0], pa_required=False)
    card = _score(
        golden,
        G01=replace(g01, drugs=[g01.drugs[0], wrong_criterion]),
        G03=replace(right["G03"], drugs=[flipped_pa]),
        G04=None,
    )
    assert card.criteria_correct.failing == ["G01", "G04"]
    assert card.pa_needed_correct.failing == ["G03:J9206"]  # G04 expects no drugs
    assert card.path_correct.failing == ["G04"]
    assert (card.criteria_correct.passed, card.criteria_correct.total) == (2, 4)
    assert (card.pa_needed_correct.passed, card.pa_needed_correct.total) == (2, 3)


def test_ac3_an_outcome_for_an_unknown_case_does_not_hide_a_missing_one(
    golden: list[GoldenCase],
) -> None:
    outcomes = list(_right().values())
    outcomes[0] = replace(outcomes[0], case_id="G99")  # G01's slot reported under another id
    card = score(golden, outcomes)
    assert "G01" in card.path_correct.failing
    assert card.path_correct.total == 4


# ---- review round: unexpected drugs, rejected citations, stricter correct-Unknown


def test_an_unexpected_drug_fails_pa_needed_and_criteria(golden: list[GoldenCase]) -> None:
    extra = DrugOutcome("J9271", True, {"II.U.1-stage": "met"}, [])
    card = _score(golden, G02=replace(_right()["G02"], drugs=[extra]))  # G02 expects drugs: []
    assert card.pa_needed_correct.failing == ["G02:J9271"]
    assert (card.pa_needed_correct.passed, card.pa_needed_correct.total) == (3, 4)
    assert card.criteria_correct.failing == ["G02"]


def test_an_extra_criterion_within_an_expected_drug_is_left_to_invented(
    golden: list[GoldenCase],
) -> None:
    right = _right()["G01"]
    more = replace(right.drugs[1], criteria={**right.drugs[1].criteria, "II.U.1.c": "met"})
    card = _score(golden, G01=replace(right, drugs=[right.drugs[0], more]))
    assert card.criteria_correct.failing == []


def test_correct_unknown_needs_no_invented_fact(golden: list[GoldenCase]) -> None:
    card = _score(golden, G02=replace(_right()["G02"], invented=1))
    assert card.correct_unknown.failing == ["G02"]
    assert card.path_correct.failing == []  # the path itself is still right


def test_rejected_citations_are_named(golden: list[GoldenCase]) -> None:
    right = _right()["G01"]
    rejected = replace(right.drugs[1], rejected_citations=["II.U.1-stage"])
    card = _score(golden, G01=replace(right, drugs=[right.drugs[0], rejected]))
    assert card.citations_rejected.failing == ["G01"]
    assert (card.citations_rejected.passed, card.citations_rejected.total) == (3, 4)


def test_rejected_citations_default_to_none() -> None:
    assert DrugOutcome("J9045", False, {}, []).rejected_citations == []
