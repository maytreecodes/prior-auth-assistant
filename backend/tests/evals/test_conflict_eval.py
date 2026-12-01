"""Task 26 AC7/AC8: the conflict note is not a rejected citation, and G08 passes its golden
expectation with FakeLlm answering "met" for the drivers rule (G01 unchanged). Offline: no DB,
no live provider."""

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from evals.golden import load_golden
from evals.run import NOT_A_REJECTION, run_one
from evals.scoring import CaseOutcome, score
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import Harness, Verdict, verdicts
from tests.workflow.test_workflow import DRIVERS

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
G08_MET_DRIVERS = {
    **DEMO1,
    "II.U.1-drivers": Verdict("met", [("egfr-tissue", "valueCodeableConcept.text"), *DRIVERS[1:]]),
}


def _run(case_id: str, spec: dict[str, Verdict]) -> CaseOutcome:
    deps = Harness(FakeLlm({"criterion_eval": [verdicts(spec)]})).deps()  # type: ignore[arg-type, list-item]
    return run_one(GOLDEN[case_id], deps)


def _keytruda(outcome: CaseOutcome):  # type: ignore[no-untyped-def]
    return next(d for d in outcome.drugs if d.hcpcs == "J9271")


def test_ac7_conflict_note_is_listed_as_not_a_rejection() -> None:
    assert "conflicting EGFR results in the chart".startswith(NOT_A_REJECTION)
    assert "conflicting MMR results in the chart".startswith(NOT_A_REJECTION)


def test_ac7_g08_forced_unknown_is_not_counted_as_a_rejected_citation() -> None:
    outcome = _run("G08", G08_MET_DRIVERS)
    keytruda = _keytruda(outcome)
    assert keytruda.criteria["II.U.1-drivers"] == "unknown"
    assert keytruda.rejected_citations == []
    assert score([GOLDEN["G08"]], [outcome]).citations_rejected.failing == []


def test_ac8_g08_passes_its_golden_expectation_with_met_for_drivers() -> None:
    case = GOLDEN["G08"]
    assert (
        dict(next(d for d in case.expected.drugs if d.hcpcs == "J9271").criteria)["II.U.1-drivers"]
        == "unknown"
    )  # the expectation stays (AC8)
    outcome = _run("G08", G08_MET_DRIVERS)
    card = score([case], [outcome])
    assert card.path_correct.failing == []
    assert card.criteria_correct.failing == []
    assert card.correct_unknown.failing == []
    assert card.pa_needed_correct.failing == []


def test_ac8_g01_without_the_conflict_is_unchanged() -> None:
    case = GOLDEN["G01"]
    outcome = _run("G01", DEMO1)
    assert outcome.status == "READY_FOR_REVIEW"
    assert _keytruda(outcome).criteria == dict(
        next(d for d in case.expected.drugs if d.hcpcs == "J9271").criteria
    )
    card = score([case], [outcome])
    assert card.path_correct.failing == [] and card.criteria_correct.failing == []
    assert card.citations_rejected.failing == []
