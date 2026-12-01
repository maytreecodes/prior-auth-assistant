"""Task 28 AC7: G10 (Aetna NSCLC with nivolumab J9299 + carboplatin + pemetrexed) passes its
golden expectation with FakeLlm: J9045 and J9305 not needed, J9299 not decided (null), and the
case in NEEDS_HUMAN_REVIEW. No model call is made. Offline: no DB, no live provider."""

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from evals.golden import load_golden
from evals.run import run_one
from evals.scoring import score
from tests.workflow.conftest import Harness

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}


def test_ac7_g10_expectation_is_as_the_task_states() -> None:
    g10 = GOLDEN["G10"]
    assert g10.expected.status == "NEEDS_HUMAN_REVIEW"
    assert {d.hcpcs: d.pa_required for d in g10.expected.drugs} == {
        "J9045": False,
        "J9305": False,
        "J9299": None,
    }
    assert all(not d.criteria for d in g10.expected.drugs)
    assert g10.tests_unknown


def test_ac7_g10_passes_its_golden_expectation_with_fakellm() -> None:
    llm = FakeLlm({})  # any model call would fail
    outcome = run_one(GOLDEN["G10"], Harness(llm).deps())
    card = score([GOLDEN["G10"]], [outcome])
    assert outcome.status == "NEEDS_HUMAN_REVIEW"
    assert {d.hcpcs: d.pa_required for d in outcome.drugs} == {
        "J9045": False,
        "J9305": False,
        "J9299": None,
    }
    assert card.path_correct.failing == []
    assert card.pa_needed_correct.failing == []
    assert card.criteria_correct.failing == []
    assert card.correct_unknown.failing == []
    assert outcome.invented == 0
    assert llm.calls == []
