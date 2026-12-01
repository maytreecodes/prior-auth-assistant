"""Task 33 AC2: a criterion left Unknown because the model couldn't be reached (a timeout or other
provider failure) is not counted as a rejected citation by the eval. Offline: FakeLlm, no DB."""

import pytest

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from app.ports.llm import ProviderError, ProviderUnavailable
from evals.golden import load_golden
from evals.run import NOT_A_REJECTION, run_one
from evals.scoring import score
from tests.workflow.conftest import Harness

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
UNREACHABLE = "the model couldn't be reached"


def test_ac2_unreachable_note_is_listed_as_not_a_rejection() -> None:
    assert UNREACHABLE.startswith(NOT_A_REJECTION)


def test_ac2_parse_failure_is_still_not_a_rejection() -> None:
    assert "parse failure".startswith(NOT_A_REJECTION)


@pytest.mark.parametrize(
    "failure",
    [
        ProviderError("nim", "timeout after 60s", retryable=True, status=None),
        ProviderUnavailable([ProviderError("nim", "HTTP 503", retryable=True, status=503)]),
    ],
    ids=["timeout", "provider-unavailable"],
)
def test_ac2_g01_with_the_model_unreachable_counts_no_rejected_citation(
    failure: ProviderError,
) -> None:
    deps = Harness(FakeLlm({"criterion_eval": [failure]})).deps()
    outcome = run_one(GOLDEN["G01"], deps)
    keytruda = next(d for d in outcome.drugs if d.hcpcs == "J9271")
    assert keytruda.criteria and set(keytruda.criteria.values()) == {"unknown"}
    assert keytruda.rejected_citations == []
    assert score([GOLDEN["G01"]], [outcome]).citations_rejected.failing == []
