"""Task 27 AC5: the golden expectations for a preferred-product order list no product rules, and
G05, G07 and G14 pass them with FakeLlm. G03 (Avastin, non-preferred) keeps its product rules.

The scorer only checks the criteria a golden case lists, so these tests also compare each case's
criteria exactly: a "met" product rule left on a Mvasi order would still fail here. Offline: no DB,
no live provider."""

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from evals.golden import GoldenCase, load_golden
from evals.run import run_one
from evals.scoring import CaseOutcome, score
from tests.workflow.conftest import Harness, Verdict, verdicts

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
G7 = {
    "I.E": Verdict("met", [("dx-crc", "code.text")]),
    **{x: Verdict("not_met") for x in ("EIU-I.squamous-lung", "EIU-II", "EIU-IV")},
}
DEMO3 = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'


def _expected(case: GoldenCase, hcpcs: str) -> dict[str, str]:
    return dict(next(d for d in case.expected.drugs if d.hcpcs == hcpcs).criteria)


def _run(case_id: str, script: dict[str, list[object]]) -> CaseOutcome:
    deps = Harness(FakeLlm(script)).deps()  # type: ignore[arg-type]
    return run_one(GOLDEN[case_id], deps)


def _actual(outcome: CaseOutcome, hcpcs: str) -> dict[str, str]:
    return next(d for d in outcome.drugs if d.hcpcs == hcpcs).criteria


def _passes(case_id: str, outcome: CaseOutcome) -> None:
    card = score([GOLDEN[case_id]], [outcome])
    assert card.path_correct.failing == []
    assert card.criteria_correct.failing == []
    assert card.pa_needed_correct.failing == []
    assert card.met_citations_valid.failing == []
    assert card.citations_rejected.failing == []
    assert outcome.invented == 0


# ---- the expectation files


def test_ac5_g05_and_g14_expect_no_ppc_rules_on_mvasi() -> None:
    for case_id in ("G05", "G14"):
        expected = _expected(GOLDEN[case_id], "Q5107")
        assert expected == {"DSC-crc": "met_fda_stand_in"}, case_id
        assert not any(cid.startswith("PPC-") for cid in expected), case_id


def test_ac5_g07_expects_no_cps_rules_on_mvasi() -> None:
    expected = _expected(GOLDEN["G07"], "Q5107")
    assert not any(cid.startswith("CPS-") for cid in expected)
    assert expected == {
        "I.E": "met",
        "EIU-I.squamous-lung": "not_met",
        "EIU-II": "not_met",
        "EIU-IV": "not_met",
    }


def test_ac5_g03_avastin_keeps_its_product_rules() -> None:
    expected = _expected(GOLDEN["G03"], "J9035")
    assert expected["PPC-intolerance"] == "not_met"
    assert expected["PPC-attestation"] == "missing_evidence"  # Task 29
    assert expected["DSC-crc"] == "met_fda_stand_in"


def test_ac5_each_updated_case_notes_say_why_and_no_longer_say_met_by_code() -> None:
    for case_id in ("G05", "G07", "G14"):
        notes = GOLDEN[case_id].notes
        assert "met by code" not in notes, case_id
        assert "preferred" in notes, case_id
        assert "Task 27" in notes, case_id  # where the changed expectation comes from


# ---- G05, G07, G14 pass their updated expectations with FakeLlm


def test_ac5_g14_passes_its_updated_expectation_exactly() -> None:
    outcome = _run("G14", {"criterion_eval": [verdicts(DSC)]})
    _passes("G14", outcome)
    assert _actual(outcome, "Q5107") == _expected(GOLDEN["G14"], "Q5107")


def test_ac5_g07_passes_its_updated_expectation_exactly() -> None:
    outcome = _run("G07", {"criterion_eval": [verdicts(G7)]})
    _passes("G07", outcome)
    assert GOLDEN["G07"].tests_unknown
    assert score([GOLDEN["G07"]], [outcome]).correct_unknown.failing == []
    assert _actual(outcome, "Q5107") == _expected(GOLDEN["G07"], "Q5107")


def test_ac5_g05_passes_its_updated_expectation_exactly() -> None:
    outcome = _run("G05", {"criterion_eval": [verdicts(DSC)]})
    _passes("G05", outcome)
    assert outcome.drift is True
    assert _actual(outcome, "Q5107") == _expected(GOLDEN["G05"], "Q5107")


def test_ac5_g03_still_passes_with_both_product_rules_evaluated() -> None:
    outcome = _run("G03", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})
    _passes("G03", outcome)
    assert _actual(outcome, "J9035") == _expected(GOLDEN["G03"], "J9035")
