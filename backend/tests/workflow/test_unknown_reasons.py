"""Task 32 AC2/AC3: the workflow keeps the model's reasons on every Unknown it creates from a
model verdict, and leaves them empty only when there was no verdict at all. FakeLlm and the
committed synthetic patients only."""

import json
from collections.abc import Callable, Sequence
from typing import Any

from app.adapters.llm.fake import FakeLlm
from app.domain.results import VerifiedResult
from app.ports.llm import ChatMessage, ProviderError
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import Harness, Verdict, committed_retriever, order, verdicts
from tests.workflow.test_workflow_citations import DEMO1_MET, DEMO3, DRIVERS, DRIVERS_EXCEPTION

NOTE = json.dumps({"subject": "Criteria not met", "body": "Reasons and alternatives."})
CHUNK_NOTE = "criterion text not found in the chunks of aetna-cpb-0890"

Reply = str | ProviderError | Callable[[Sequence[ChatMessage]], str]


def _run(case_id: str, replies: Sequence[Reply], harness: Harness | None = None) -> CaseRunResult:
    h = harness or Harness(
        FakeLlm({"criterion_eval": list(replies), "care_team_note": [NOTE]})  # type: ignore[arg-type]
    )
    return run_case(h.deps(), f"case-t32-{case_id}", EhrOrderEvent.model_validate(order(case_id)))


def _results(result: CaseRunResult, drug_id: str) -> dict[str, VerifiedResult]:
    drug = next(d for d in result.drugs if d.drug_id == drug_id)
    return {r.criterion_id: r for r in drug.results}


def _no_chunks_harness(replies: Sequence[Reply]) -> Harness:
    return Harness(
        FakeLlm({"criterion_eval": list(replies)}),  # type: ignore[arg-type]
        retriever=committed_retriever(without=["aetna-cpb-0890"]),
    )


# ---- AC2: "criterion text not found in the chunks" keeps the model's reasons


def test_ac2_text_not_in_chunks_with_a_verdict_keeps_the_models_reasons() -> None:
    result = _run("demo-1", [], _no_chunks_harness([verdicts(DEMO1_MET)]))
    results = _results(result, "pembrolizumab")
    assert set(results) == set(DEMO1_MET)
    for cid, verdict in DEMO1_MET.items():
        r = results[cid]
        assert r.status == "unknown", cid
        assert r.verified is False, cid
        assert r.verification_note == CHUNK_NOTE, cid
        assert r.reasons == f"scripted {verdict.status}", cid
    assert result.status == "NEEDS_HUMAN_REVIEW"  # still fails safe


def test_ac2_text_not_in_chunks_with_no_verdict_for_it_has_empty_reasons() -> None:
    spec = {cid: v for cid, v in DEMO1_MET.items() if cid != "II.U.1-stage"}
    results = _results(_run("demo-1", [], _no_chunks_harness([verdicts(spec)])), "pembrolizumab")
    stage = results["II.U.1-stage"]
    assert stage.status == "unknown"
    assert stage.verification_note == CHUNK_NOTE
    assert stage.reasons == ""
    assert results["II.U.1-drivers"].reasons == "scripted met"


def test_ac2_text_not_in_chunks_after_a_parse_failure_has_empty_reasons() -> None:
    harness = _no_chunks_harness(["not json", "still not json"])
    results = _results(_run("demo-1", [], harness), "pembrolizumab")
    for cid, r in results.items():
        assert r.status == "unknown", cid
        assert r.verification_note == CHUNK_NOTE, cid
        assert r.reasons == "", cid


# ---- AC2: the other Unknowns made from a verdict keep the reasons


def test_ac2_fda_stand_in_adjustment_keeps_the_models_reasons() -> None:
    spec = {**DEMO3, "DSC-crc": Verdict("not_met", [("dx-crc", "code.text")])}
    dsc = _results(_run("demo-3", [verdicts(spec)]), "bevacizumab")["DSC-crc"]
    assert dsc.status == "unknown"
    assert dsc.verification_note == "FDA label stand-in doesn't support it"
    assert dsc.reasons == "scripted not_met"


def test_ac2_conflict_override_keeps_the_models_reasons() -> None:
    spec = {
        **DEMO1_MET,
        "II.U.1-drivers": Verdict(
            "met", [("egfr-tissue", "valueCodeableConcept.text"), *DRIVERS[1:]]
        ),
    }
    drivers = _results(_run("g8-conflicting-egfr", [verdicts(spec)]), "pembrolizumab")[
        "II.U.1-drivers"
    ]
    assert drivers.status == "unknown"
    assert drivers.verification_note == "conflicting EGFR results in the chart"
    assert drivers.reasons == "scripted met"


def test_ac2_policy_exception_keeps_the_models_reasons() -> None:
    spec = {**DEMO1_MET, "II.U.1-drivers": Verdict("met", DRIVERS, exception_applies=True)}
    drivers = _results(_run("demo-1", [verdicts(spec)]), "pembrolizumab")["II.U.1-drivers"]
    assert drivers.status == "unknown"
    assert drivers.verification_note == f'policy exception may apply: "{DRIVERS_EXCEPTION}"'
    assert drivers.reasons == "scripted met"


def test_edge_model_unknown_answer_keeps_note_and_reasons() -> None:
    spec = {**DEMO1_MET, "II.U.1-stage": Verdict("unknown")}
    stage = _results(_run("demo-1", [verdicts(spec)]), "pembrolizumab")["II.U.1-stage"]
    assert stage.status == "unknown"
    assert stage.verification_note == "model reported unknown"
    assert stage.reasons == "scripted unknown"


def test_edge_failed_citation_keeps_the_failure_note_and_reasons() -> None:
    def fabricated(messages: Sequence[ChatMessage]) -> str:
        data: dict[str, Any] = json.loads(verdicts(DEMO1_MET)(messages))
        for r in data["results"]:
            if r["criterion_id"] == "II.U.1-stage":
                r["chart_evidence"][0]["quote"] = "Stage IB (localized), no metastases"
        return json.dumps(data)

    stage = _results(_run("demo-1", [fabricated]), "pembrolizumab")["II.U.1-stage"]
    assert stage.status == "unknown"
    assert stage.verification_note.startswith("quote not found")
    assert stage.reasons == "scripted met"


# ---- AC3: no verdict at all → empty reasons and the existing note


def test_ac3_parse_failure_has_the_parse_note_and_empty_reasons() -> None:
    results = _results(_run("demo-1", ["not json", "still not json"]), "pembrolizumab")
    assert set(results) == set(DEMO1_MET)
    for cid, r in results.items():
        assert (r.status, r.verification_note, r.reasons) == ("unknown", "parse failure", ""), cid


def test_ac3_provider_failure_has_the_existing_note_and_empty_reasons() -> None:
    down = ProviderError("fake", "timed out", retryable=False, status=None)
    results = _results(_run("demo-1", [down, down]), "pembrolizumab")
    for cid, r in results.items():
        # The provider-failure wording changes in Task 33, not here.
        assert (r.status, r.verification_note, r.reasons) == ("unknown", "parse failure", ""), cid


def test_ac3_model_gave_no_result_has_that_note_and_empty_reasons() -> None:
    spec = {cid: v for cid, v in DEMO1_MET.items() if cid != "II.U.1-stage"}
    stage = _results(_run("demo-1", [verdicts(spec)]), "pembrolizumab")["II.U.1-stage"]
    assert (stage.status, stage.verification_note, stage.reasons) == (
        "unknown",
        "the model gave no result",
        "",
    )
