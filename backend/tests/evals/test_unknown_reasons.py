"""Task 32: the eval results file keeps why each criterion was Unknown and what the model said
(`DrugOutcome.unknown_reasons`). Offline: FakeLlm and the committed-criteria retriever, no DB,
no live provider. Synthetic golden cases only."""

import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, fields
from typing import Any

from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from app.ports.llm import ChatMessage, ProviderError
from evals.golden import load_golden
from evals.run import NOT_A_REJECTION, results_payload, run_one
from evals.scoring import CaseOutcome, DrugOutcome, Scorecard, score
from tests.integration.test_case_flow import DEMO1
from tests.workflow.conftest import Harness, Verdict, committed_retriever, verdicts
from tests.workflow.test_workflow import DRIVERS
from tests.workflow.test_workflow_citations import DEMO3

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
G01, G03, G08 = GOLDEN["G01"], GOLDEN["G03"], GOLDEN["G08"]
KEYTRUDA, BEV = "J9271", "J9035"
DRIVERS_EXCEPTION = "unless testing is not feasible due to insufficient tissue"
CAP = 2000  # the existing LlmVerdict.reasons limit (AC5)

Reply = str | ProviderError | Callable[[Sequence[ChatMessage]], str]


def _run(case_id: str, replies: Sequence[Reply], harness: Harness | None = None) -> CaseOutcome:
    h = harness or Harness(FakeLlm({"criterion_eval": list(replies)}))
    return run_one(GOLDEN[case_id], h.deps())


def _drug(outcome: CaseOutcome, hcpcs: str) -> DrugOutcome:
    return next(d for d in outcome.drugs if d.hcpcs == hcpcs)


def _unknowns(drug: DrugOutcome) -> set[str]:
    return {cid for cid, status in drug.criteria.items() if status == "unknown"}


def _edit(spec: dict[str, Verdict], change: Callable[[dict[str, Any]], None]) -> Reply:
    """A scripted reply built from `spec`, then changed by `change` (the parsed reply)."""

    def reply(messages: Sequence[ChatMessage]) -> str:
        data = json.loads(verdicts(spec)(messages))
        change(data)
        return json.dumps(data)

    return reply


def _set_reasons(cid: str, reasons: str) -> Callable[[dict[str, Any]], None]:
    def change(data: dict[str, Any]) -> None:
        for r in data["results"]:
            if r["criterion_id"] == cid:
                r["reasons"] = reasons

    return change


# ---- AC1: the field and its shape


def test_ac1_drug_outcome_has_an_unknown_reasons_field() -> None:
    assert "unknown_reasons" in {f.name for f in fields(DrugOutcome)}


def test_ac1_no_unknown_gives_an_empty_map_on_every_drug() -> None:
    outcome = _run("G01", [verdicts(DEMO1)])
    assert outcome.drugs
    for drug in outcome.drugs:
        assert _unknowns(drug) == set(), drug.hcpcs
        assert drug.unknown_reasons == {}, drug.hcpcs


def test_ac1_one_entry_per_unknown_criterion_and_none_for_the_others() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    keytruda = _drug(_run("G01", [verdicts(spec)]), KEYTRUDA)
    assert _unknowns(keytruda) == {"II.U.1-stage"}
    assert set(keytruda.unknown_reasons) == {"II.U.1-stage"}
    assert set(keytruda.unknown_reasons["II.U.1-stage"]) == {"note", "model_reasons"}


def test_ac1_model_unknown_answer_keeps_its_note_and_reasons() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    keytruda = _drug(_run("G01", [verdicts(spec)]), KEYTRUDA)
    assert keytruda.unknown_reasons["II.U.1-stage"] == {
        "note": "model reported unknown",
        "model_reasons": "scripted unknown",
    }


def test_ac1_a_failed_citation_keeps_the_failure_note_and_the_models_reasons() -> None:
    def fabricate(data: dict[str, Any]) -> None:
        for r in data["results"]:
            if r["criterion_id"] == "II.U.1-stage":
                r["chart_evidence"][0]["quote"] = "Stage IB (localized), no metastases"

    keytruda = _drug(_run("G01", [_edit(DEMO1, fabricate)]), KEYTRUDA)
    entry = keytruda.unknown_reasons["II.U.1-stage"]
    assert entry["note"].startswith("quote not found")
    assert not entry["note"].startswith(NOT_A_REJECTION)
    assert entry["model_reasons"] == "scripted met"
    assert "II.U.1-stage" in keytruda.rejected_citations  # unchanged behaviour


def test_ac1_ac2_criterion_text_not_in_any_chunk_keeps_the_chunk_note_and_reasons() -> None:
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1)]}),  # type: ignore[arg-type, list-item]
        retriever=committed_retriever(without=["aetna-cpb-0890"]),
    )
    keytruda = _drug(_run("G01", [], h), KEYTRUDA)
    assert _unknowns(keytruda) == set(DEMO1)
    assert set(keytruda.unknown_reasons) == set(DEMO1)
    for cid, verdict in DEMO1.items():
        entry = keytruda.unknown_reasons[cid]
        assert entry["note"].startswith("criterion text not found in the chunks"), cid
        assert entry["model_reasons"] == f"scripted {verdict.status}", cid


def test_ac1_ac2_policy_exception_keeps_the_models_reasons() -> None:
    spec = {**DEMO1, "II.U.1-drivers": Verdict("met", DRIVERS, exception_applies=True)}
    keytruda = _drug(_run("G01", [verdicts(spec)]), KEYTRUDA)
    entry = keytruda.unknown_reasons["II.U.1-drivers"]
    assert entry["note"].startswith("policy exception may apply")
    assert DRIVERS_EXCEPTION in entry["note"]
    assert entry["model_reasons"] == "scripted met"


def test_ac1_ac2_fda_stand_in_adjustment_keeps_the_models_reasons() -> None:
    spec = {**DEMO3, "DSC-crc": Verdict("not_met", [("dx-crc", "code.text")])}
    bev = _drug(_run("G03", [verdicts(spec)]), BEV)
    assert bev.criteria["DSC-crc"] == "unknown"
    assert bev.unknown_reasons["DSC-crc"] == {
        "note": "FDA label stand-in doesn't support it",
        "model_reasons": "scripted not_met",
    }


def test_ac1_ac2_conflict_override_keeps_the_models_reasons() -> None:
    spec = {
        **DEMO1,
        "II.U.1-drivers": Verdict(
            "met", [("egfr-tissue", "valueCodeableConcept.text"), *DRIVERS[1:]]
        ),
    }
    keytruda = _drug(_run("G08", [verdicts(spec)]), KEYTRUDA)
    assert keytruda.unknown_reasons["II.U.1-drivers"] == {
        "note": "conflicting EGFR results in the chart",
        "model_reasons": "scripted met",
    }


# ---- AC3: no verdict at all


def test_ac3_parse_failure_gives_the_parse_note_and_empty_model_reasons() -> None:
    keytruda = _drug(_run("G01", ["not json", "still not json"]), KEYTRUDA)
    assert _unknowns(keytruda) == set(DEMO1)
    assert keytruda.unknown_reasons == {
        cid: {"note": "parse failure", "model_reasons": ""} for cid in DEMO1
    }


def test_ac3_provider_failure_gives_the_existing_note_and_empty_model_reasons() -> None:
    down = ProviderError("fake", "timed out", retryable=False, status=None)
    keytruda = _drug(_run("G01", [down, down]), KEYTRUDA)
    assert set(keytruda.unknown_reasons) == set(DEMO1)
    for cid in DEMO1:
        assert keytruda.unknown_reasons[cid] == {
            "note": "the model couldn't be reached",
            "model_reasons": "",
        }  # Task 33 wording


def test_ac3_model_gave_no_result_gives_that_note_and_empty_model_reasons() -> None:
    spec = {cid: v for cid, v in DEMO1.items() if cid != "II.U.1-stage"}
    keytruda = _drug(_run("G01", [verdicts(spec)]), KEYTRUDA)
    assert keytruda.unknown_reasons == {
        "II.U.1-stage": {"note": "the model gave no result", "model_reasons": ""}
    }


# ---- AC4: the scorecard is unchanged


def test_ac4_scorecard_fields_are_unchanged() -> None:
    assert [f.name for f in fields(Scorecard)] == [
        "path_correct",
        "met_citations_valid",
        "citations_rejected",
        "invented_facts",
        "correct_unknown",
        "pa_needed_correct",
        "criteria_correct",
        "mean_seconds",
        "max_seconds",
        "slow_cases",
    ]


def test_ac4_unknown_reasons_do_not_change_any_metric() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    outcome = _run("G01", [verdicts(spec)])
    assert _drug(outcome, KEYTRUDA).unknown_reasons  # there is something to ignore
    stripped = CaseOutcome(
        **{
            **asdict(outcome),
            "drugs": [
                DrugOutcome(
                    hcpcs=d.hcpcs,
                    pa_required=d.pa_required,
                    criteria=d.criteria,
                    met_unverified=d.met_unverified,
                    rejected_citations=d.rejected_citations,
                )
                for d in outcome.drugs
            ],
        }
    )
    assert score([G01], [outcome]) == score([G01], [stripped])


def test_ac4_g01_right_answer_still_passes_every_metric() -> None:
    card = score([G01], [_run("G01", [verdicts(DEMO1)])])
    assert card.path_correct.failing == []
    assert card.criteria_correct.failing == []
    assert card.citations_rejected.failing == []
    assert card.pa_needed_correct.failing == []
    assert card.met_citations_valid.failing == []


# ---- AC5: the existing 2000-character cap on the model's reasons


def test_ac5_reasons_at_the_cap_are_kept_whole() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    long = "r" * CAP
    keytruda = _drug(_run("G01", [_edit(spec, _set_reasons("II.U.1-stage", long))]), KEYTRUDA)
    assert keytruda.unknown_reasons["II.U.1-stage"]["model_reasons"] == long


def test_ac5_reasons_over_the_cap_are_never_saved() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    over = _edit(spec, _set_reasons("II.U.1-stage", "r" * (CAP + 1)))
    keytruda = _drug(_run("G01", [over, over]), KEYTRUDA)
    for entry in keytruda.unknown_reasons.values():
        assert len(entry["model_reasons"]) <= CAP
    assert keytruda.unknown_reasons["II.U.1-stage"] == {
        "note": "parse failure",
        "model_reasons": "",
    }


# ---- the results file


def test_results_payload_writes_unknown_reasons_on_each_drug_outcome() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    outcome = _run("G01", [verdicts(spec)])
    card = score([G01], [outcome])
    payload = results_payload("nim", [G01], card, [outcome], {}, ["fake-model"], "v3", None)
    loaded = json.loads(json.dumps(payload))
    drugs = {d["hcpcs"]: d for d in loaded["outcomes"][0]["drugs"]}
    assert drugs[KEYTRUDA]["unknown_reasons"] == {
        "II.U.1-stage": {"note": "model reported unknown", "model_reasons": "scripted unknown"}
    }
    for hcpcs, d in drugs.items():
        if hcpcs != KEYTRUDA:
            assert d["unknown_reasons"] == {}, hcpcs


def test_results_json_still_has_the_fields_that_existed() -> None:
    outcome = _run("G01", [verdicts(DEMO1)])
    card = score([G01], [outcome])
    payload = results_payload("nim", [G01], card, [outcome], {}, ["fake-model"], "v3", "abc1234")
    loaded = json.loads(json.dumps(payload))
    for key in ("provider", "models", "prompt_version", "commit", "cases", "errors"):
        assert key in loaded, key
    assert set(loaded["scorecard"]) == {f.name for f in fields(Scorecard)}
    case = loaded["outcomes"][0]
    assert case["case_id"] == "G01" and case["status"] == "READY_FOR_REVIEW"
    for d in case["drugs"]:
        for key in ("hcpcs", "pa_required", "criteria", "met_unverified", "rejected_citations"):
            assert key in d, key
    keytruda = next(d for d in case["drugs"] if d["hcpcs"] == KEYTRUDA)
    assert keytruda["criteria"] == dict(_drug(outcome, KEYTRUDA).criteria)


def test_results_json_round_trips_into_drug_outcome() -> None:
    spec = {**DEMO1, "II.U.1-stage": Verdict("unknown")}
    outcome = _run("G01", [verdicts(spec)])
    card = score([G01], [outcome])
    payload = results_payload("nim", [G01], card, [outcome], {}, ["fake-model"], "v3", None)
    loaded = json.loads(json.dumps(payload))
    rebuilt = [DrugOutcome(**d) for d in loaded["outcomes"][0]["drugs"]]
    assert rebuilt == outcome.drugs


def test_an_older_results_drug_entry_without_unknown_reasons_still_loads() -> None:
    old = {
        "hcpcs": KEYTRUDA,
        "pa_required": True,
        "criteria": {"II.U.1-stage": "met"},
        "met_unverified": [],
        "rejected_citations": [],
    }
    drug = DrugOutcome(**old)
    assert drug.criteria == {"II.U.1-stage": "met"}
    assert drug.unknown_reasons == {}
