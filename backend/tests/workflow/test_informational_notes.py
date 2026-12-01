"""Task 34 AC6: informational notes stay out of the case header.

The preferred-product note (Task 27) only informs. It stays on its drug's card (`notes`) and in
the audit transition, but it isn't listed as a reason for review in the case header
(`CaseRunResult.reasons`), even when that drug goes to human review. A blocker note on the same
drug (e.g. the parse-failure note) still is. Synthetic patients, FakeLlm only.
"""

from app.adapters.llm.fake import FakeLlm
from app.workflow.evaluate import DrugResult
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import Harness, Verdict, order, verdicts

PREFERRED_NOTE = (
    "Mvasi is the insurer's preferred product, so the preferred-product rules don't apply"
)
PARSE_NOTE = (
    "the model's answer couldn't be read, even after a retry; its criteria are marked unknown"
)


def _run(case_id: str, script: dict[str, list[object]]) -> CaseRunResult:
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    return run_case(h.deps(), f"case-{case_id}", EhrOrderEvent.model_validate(order(case_id)))


def _mvasi(result: CaseRunResult) -> DrugResult:
    return next(d for d in result.drugs if d.hcpcs == "Q5107")


def test_ac6_parse_failure_on_mvasi_lists_the_blocker_but_not_the_preferred_product_note() -> None:
    result = _run("g14-uhc-mvasi", {"criterion_eval": ["not json", "still not json"]})
    mvasi = _mvasi(result)
    # The premise: the drug is in human review and carries both notes.
    assert mvasi.outcome == "NEEDS_HUMAN_REVIEW"
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert PREFERRED_NOTE in mvasi.notes
    assert PARSE_NOTE in mvasi.notes
    # The header: the blocker, labelled with the product; never the informational note.
    assert result.reasons.count(f"Mvasi: {PARSE_NOTE}") == 1
    assert not any(PREFERRED_NOTE in reason for reason in result.reasons), result.reasons
    # The audit transition still keeps every note, the informational one included.
    end = result.transitions[-1]
    assert end.to_status == "NEEDS_HUMAN_REVIEW"
    assert PREFERRED_NOTE in end.reason
    assert PARSE_NOTE in end.reason


def test_edge_a_drug_in_review_with_only_the_preferred_product_note_puts_nothing_in_the_header() -> (
    None
):
    """DSC-crc answered Unknown: Mvasi goes to human review, and its only note is informational."""
    result = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts({"DSC-crc": Verdict("unknown")})]})
    mvasi = _mvasi(result)
    assert mvasi.outcome == "NEEDS_HUMAN_REVIEW"
    assert mvasi.notes == [PREFERRED_NOTE]
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert not any(PREFERRED_NOTE in reason for reason in result.reasons), result.reasons
    assert f"Mvasi: {PREFERRED_NOTE}" not in result.reasons
    assert PREFERRED_NOTE in result.transitions[-1].reason


def test_ac6_a_ready_mvasi_case_keeps_the_note_on_the_drug_and_out_of_the_header() -> None:
    """Unchanged behaviour (Task 23/27): a drug not in review never lists its notes."""
    met = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
    result = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(met)]})
    assert result.status == "READY_FOR_REVIEW"
    assert _mvasi(result).notes.count(PREFERRED_NOTE) == 1
    assert result.reasons == []
    assert PREFERRED_NOTE in result.transitions[-1].reason
