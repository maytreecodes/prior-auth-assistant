"""The eval runner's pieces, offline: FakeLlm and the committed-criteria retriever, no DB, no
live provider (Task 13 AC2/AC3; the live run itself is AC4 and never runs in CI)."""

import json
from collections.abc import Sequence

import pytest

from app.adapters.llm.factory import BuiltChain
from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from app.ports.llm import ChatMessage
from evals.golden import GoldenCase, load_golden
from evals.run import check_chain, results_payload, run_all, run_one, select_cases
from evals.scoring import CaseOutcome, score
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import Harness, Verdict, verdicts

GOLDEN = load_golden(REPO_ROOT / "evals" / "golden")
BY_ID = {c.id: c for c in GOLDEN}
G01 = BY_ID["G01"]


def _run_g01(reply: object) -> CaseOutcome:
    deps = Harness(FakeLlm({"criterion_eval": [reply]})).deps()  # type: ignore[arg-type, list-item]
    return run_one(G01, deps)


def _drug(outcome: CaseOutcome, hcpcs: str):  # type: ignore[no-untyped-def]
    return next(d for d in outcome.drugs if d.hcpcs == hcpcs)


# ---- run_one on an order case


def test_run_one_scores_a_right_answer_as_the_golden_outcome() -> None:
    outcome = _run_g01(verdicts(DEMO1))
    assert outcome.case_id == "G01"
    assert outcome.status == "READY_FOR_REVIEW"
    expected = {d.hcpcs: d for d in G01.expected.drugs}
    assert {d.hcpcs for d in outcome.drugs} == set(expected)
    for d in outcome.drugs:
        assert d.pa_required is expected[d.hcpcs].pa_required, d.hcpcs
    keytruda = _drug(outcome, "J9271")
    assert keytruda.criteria == dict(expected["J9271"].criteria)
    assert keytruda.met_unverified == []
    assert keytruda.rejected_citations == []
    assert outcome.invented == 0
    assert outcome.seconds >= 0
    card = score([G01], [outcome])
    assert card.path_correct.failing == [] and card.criteria_correct.failing == []
    assert card.pa_needed_correct.failing == []


def test_run_one_counts_an_invented_criterion() -> None:
    spec = {
        **DEMO1,
        "II.Z-invented-line-of-therapy": Verdict("met", DEMO1["II.U.1-stage"].evidence),
    }
    outcome = _run_g01(verdicts(spec))
    assert outcome.invented == 1
    assert "II.Z-invented-line-of-therapy" not in _drug(outcome, "J9271").criteria


def test_run_one_names_a_criterion_whose_chart_quote_was_fabricated() -> None:
    def fabricated(messages: Sequence[ChatMessage]) -> str:
        reply = json.loads(verdicts(DEMO1)(messages))
        for r in reply["results"]:
            if r["criterion_id"] == "II.U.1-stage":
                r["chart_evidence"][0]["quote"] = "Stage IB (localized), no metastases"
        return json.dumps(reply)

    outcome = _run_g01(fabricated)
    keytruda = _drug(outcome, "J9271")
    assert "II.U.1-stage" in keytruda.rejected_citations
    assert keytruda.criteria["II.U.1-stage"] != "met"  # never kept as a Met
    assert score([G01], [outcome]).citations_rejected.failing == ["G01"]


# ---- run_all: one case raising never stops the others


def test_run_all_records_a_raising_case_and_runs_the_rest() -> None:
    cases = [BY_ID["G01"], BY_ID["G02"], BY_ID["G03"]]
    ran: list[str] = []

    def stub(case: GoldenCase) -> CaseOutcome:
        ran.append(case.id)
        if case.id == "G02":
            raise ValueError("provider timed out")
        return CaseOutcome(case.id, case.expected.status.value, [], 0, 1.0)

    outcomes, errors = run_all(cases, stub)
    assert ran == ["G01", "G02", "G03"]
    assert [o.case_id for o in outcomes] == ["G01", "G03"]
    assert errors == {"G02": "ValueError: provider timed out"}
    card = score(cases, outcomes)
    assert "G02" in card.path_correct.failing  # the missing outcome is a failure, not a skip


def test_run_all_with_no_errors_returns_an_empty_error_map() -> None:
    cases = [BY_ID["G01"]]
    outcomes, errors = run_all(cases, lambda c: CaseOutcome(c.id, "READY_FOR_REVIEW", [], 0, 1.0))
    assert [o.case_id for o in outcomes] == ["G01"] and errors == {}


# ---- setup checks


def test_check_chain_refuses_a_chain_with_no_provider() -> None:
    with pytest.raises(SystemExit) as exc:
        check_chain(BuiltChain([], backoff_seconds=0))
    assert "provider" in str(exc.value).lower()


def test_select_cases_names_an_unknown_id() -> None:
    with pytest.raises(SystemExit) as exc:
        select_cases(GOLDEN, ["G01", "G99"])
    assert "G99" in str(exc.value)


def test_select_cases_keeps_the_asked_cases_or_all() -> None:
    assert [c.id for c in select_cases(GOLDEN, ["G03", "G01"])] == ["G01", "G03"]
    assert [c.id for c in select_cases(GOLDEN, None)] == [c.id for c in GOLDEN]


# ---- the results file


def test_results_payload_records_what_was_run() -> None:
    outcomes = [CaseOutcome("G01", "READY_FOR_REVIEW", [], 0, 1.0)]
    cases = [BY_ID["G01"], BY_ID["G02"]]
    card = score(cases, outcomes)
    errors = {"G02": "ValueError: provider timed out"}
    payload = results_payload(
        "nim", cases, card, outcomes, errors, ["model-a", "model-b"], 3, "abc1234"
    )
    assert payload["provider"] == "nim"
    assert payload["models"] == ["model-a", "model-b"]
    assert payload["prompt_version"] == 3
    assert payload["commit"] == "abc1234"
    assert payload["errors"] == errors
    text = json.dumps(payload)  # JSON-serialisable for evals/results/
    assert "G01" in text and "G02" in text
