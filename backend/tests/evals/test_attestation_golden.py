"""Task 29 AC5: G03 expects `PPC-attestation: missing_evidence` (written before the code) and
passes it with FakeLlm answering `not_met` on absence, as prompt v3 tells the model to. The new
result is not counted as a rejected citation. Offline: no DB, no live provider."""

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from evals.golden import load_golden
from evals.run import run_one
from evals.scoring import CaseOutcome, score
from tests.workflow.conftest import Harness, Verdict, verdicts

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
G03_SPEC = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'


def _expected() -> dict[str, str]:
    return dict(next(d for d in GOLDEN["G03"].expected.drugs if d.hcpcs == "J9035").criteria)


def _run() -> CaseOutcome:
    script = {"criterion_eval": [verdicts(G03_SPEC)], "care_team_note": [NOTE]}
    deps = Harness(FakeLlm(script)).deps()  # type: ignore[arg-type]
    return run_one(GOLDEN["G03"], deps)


def _avastin(outcome: CaseOutcome):  # type: ignore[no-untyped-def]
    return next(d for d in outcome.drugs if d.hcpcs == "J9035")


def test_ac5_g03_expects_missing_evidence_for_the_attestation() -> None:
    assert _expected() == {
        "DSC-crc": "met_fda_stand_in",
        "PPC-intolerance": "not_met",
        "PPC-attestation": "missing_evidence",
    }
    assert GOLDEN["G03"].expected.status == "NOT_MET"


def test_ac5_g03_passes_its_updated_expectation_with_fake_llm() -> None:
    outcome = _run()
    card = score([GOLDEN["G03"]], [outcome])
    assert card.path_correct.failing == []
    assert card.criteria_correct.failing == []
    assert card.pa_needed_correct.failing == []
    assert card.met_citations_valid.failing == []
    assert card.citations_rejected.failing == []
    assert outcome.status == "NOT_MET"
    assert _avastin(outcome).criteria == _expected()


def test_ac5_attestation_result_is_not_counted_as_a_rejected_citation() -> None:
    # Only an Unknown can be a rejected citation (`evals.run._rejected`); the attestation note goes
    # on a missing-evidence result, so NOT_A_REJECTION needs no new entry.
    outcome = _run()
    assert _avastin(outcome).criteria["PPC-attestation"] == "missing_evidence"
    assert _avastin(outcome).rejected_citations == []
