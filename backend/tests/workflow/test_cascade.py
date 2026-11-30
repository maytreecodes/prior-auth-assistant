"""Task 19 AC1, AC3–AC6: the speed cascade in criterion evaluation. A fast pass answers every
criterion of a drug in one call; code picks the risky answers and each is re-checked alone on the
normal (thinking-on) chain, verified by the same code, and replaces the fast answer.

Synthetic patients only. The fast backend is a scripted FakeLlm; the normal chain is `CarefulLlm`,
a scripted fake that answers each re-check for the one criterion in its prompt."""

import json
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any

import pytest

from app.adapters.llm.fake import FakeLlm
from app.ports.llm import ChatMessage, ChatReply, ProviderError
from app.ports.policy import PolicyChunk
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from app.workflow.recorder import StepRecord
from tests.workflow.conftest import (
    Harness,
    Verdict,
    citation_targets,
    committed_criteria,
    committed_retriever,
    order,
    verdicts,
)

PROMPT = "criterion_eval"
DRAFT = json.dumps({"subject": "Request", "body": "Please send the pending result."})
NOTE = json.dumps({"subject": "Criteria not met", "body": "Reasons and alternatives."})
DRAFTS = {"care_team_note": [NOTE] * 3, "doc_request": [DRAFT] * 3}

STAGE = ("dx-nsclc", "stage[0].summary.text")
HISTOLOGY = ("dx-nsclc", "extension[0].valueCodeableConcept.text")
DRIVERS = [(m, "valueCodeableConcept.text") for m in ("egfr", "alk", "ros1", "ret")]
PEMETREXED = ("mr-pemetrexed", "medicationCodeableConcept.text")
DEMO1_MET = {
    "II.U.1-stage": Verdict("met", [STAGE]),
    "II.U.1-drivers": Verdict("met", DRIVERS),
    "II.U.1.c": Verdict("met", [HISTOLOGY, PEMETREXED]),
    "I.B": Verdict("not_met"),
}
PEMBRO_ORDER = ["II.U.1-stage", "II.U.1-drivers", "II.U.1.c", "I.B"]  # criteria, then exclusions
ALL_UNKNOWN = {cid: Verdict("unknown", policy_quote="") for cid in PEMBRO_ORDER}
G12 = "g12-prior-pd1-progression"
G12_EXCLUSION_APPLIES = Verdict("met", [("prior-nivolumab", "note[0].text")])
G02 = "demo-2"  # golden G02's scenario
G02_FAST = {
    "II.H": Verdict("not_met", [("path-report", "content[0].attachment.data")]),
    "I.B": Verdict("not_met"),
}
G02_PENDING = Verdict("missing_evidence", [("lab-pending", "content[0].attachment.data")])
PEMBRO_FILE = "aetna-cpb-0890--pembrolizumab"
AETNA_BEV_FILE = "aetna-cpb-0685--bevacizumab"


def _criteria_entries(prompt: str) -> dict[str, str]:
    """The prompt's <criteria> block, split into one entry per criterion id."""
    block = prompt.split("<criteria>", 1)[1].split("</criteria>", 1)[0]
    parts = re.split(r"(?m)^- \[", block)[1:]
    return {part.split("]", 1)[0]: part for part in parts}


Answer = Verdict | str | ProviderError | Callable[[Sequence[ChatMessage]], str]


class CarefulLlm:
    """The normal chain, scripted per criterion: each `criterion_eval` call is answered from the
    queue of the single criterion its prompt holds. Thread-safe; records concurrency. Drafting
    prompts go to a plain FakeLlm."""

    name = "careful"
    model = "careful-model"

    def __init__(
        self,
        answers: Mapping[str, Sequence[Answer]] | None = None,
        *,
        self_confidence: Mapping[str, str] | None = None,
        delays: Mapping[str, float] | None = None,
        barrier: threading.Barrier | None = None,
    ) -> None:
        self._answers = {k: list(v) for k, v in (answers or {}).items()}
        self._ratings = dict(self_confidence or {})
        self._delays = dict(delays or {})
        self._barrier = barrier
        self._drafts = FakeLlm(DRAFTS)
        self._lock = threading.Lock()
        self.calls: list[tuple[str, ...]] = []  # the criterion ids in each criterion_eval prompt
        self.prompts: list[str] = []
        self.in_flight = 0
        self.max_in_flight = 0

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        if prompt_id != PROMPT:
            return self._drafts.chat(messages, json_mode=json_mode, prompt_id=prompt_id)
        prompt = "\n".join(m.content for m in messages)
        ids = tuple(_criteria_entries(prompt))
        with self._lock:
            self.calls.append(ids)
            self.prompts.append(prompt)
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            queue = self._answers.get(ids[0]) if len(ids) == 1 else None
            item = queue.pop(0) if queue else None
        try:
            if self._barrier is not None:
                try:
                    self._barrier.wait()
                except threading.BrokenBarrierError:
                    raise ProviderError(
                        self.name, "re-checks did not run in parallel", retryable=False, status=None
                    ) from None
            time.sleep(self._delays.get(ids[0], 0.0) if ids else 0.0)
            if item is None:
                raise ProviderError(
                    self.name, f"no careful answer scripted for {ids}", retryable=False, status=None
                )
            if isinstance(item, ProviderError):
                raise item
            if isinstance(item, Verdict):
                text = verdicts({ids[0]: item}, self._ratings.get(ids[0], "high"))(messages)
            elif callable(item):
                text = item(messages)
            else:
                text = item
            return ChatReply(text=text, provider=self.name, model=self.model, latency_ms=0)
        finally:
            with self._lock:
                self.in_flight -= 1


def _fast(*replies: object) -> FakeLlm:
    fast = FakeLlm({PROMPT: list(replies)})  # type: ignore[dict-item]
    fast.name = "fast"
    return fast


def _with_cascade(
    deps: WorkflowDeps, fast: FakeLlm | None, max_parallel: int | None = None
) -> WorkflowDeps:
    settings = deps.settings
    if max_parallel is not None:
        cascade = settings.llm.cascade.model_copy(update={"max_parallel": max_parallel})
        llm = settings.llm.model_copy(update={"cascade": cascade})
        settings = settings.model_copy(update={"llm": llm})
    return replace(deps, settings=settings, fast_llm_backend=fast)


def _run(
    case_id: str,
    fast: FakeLlm | None,
    careful: CarefulLlm,
    *,
    max_parallel: int | None = None,
    **harness: Any,
) -> tuple[CaseRunResult, Harness]:
    h = Harness(careful, **harness)  # type: ignore[arg-type]
    deps = _with_cascade(h.deps(), fast, max_parallel)
    result = run_case(deps, f"case-{case_id}", EhrOrderEvent.model_validate(order(case_id)))
    return result, h


def _drug(result: CaseRunResult, drug_id: str):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == drug_id)


def _results(result: CaseRunResult, drug_id: str = "pembrolizumab") -> dict[str, Any]:
    return {r.criterion_id: r for r in _drug(result, drug_id).results}


def _eval_steps(h: Harness) -> list[StepRecord]:
    return [s for s in h.recorder.steps if s.node == "evaluate_criteria"]


def _pass(h: Harness, name: str) -> list[StepRecord]:
    return [s for s in _eval_steps(h) if s.inputs.get("pass") == name]


def _fast_prompt(fast: FakeLlm) -> str:
    return "\n".join(m.content for m in fast.calls[0].messages)


# ---- AC1: off by default, unchanged when off


def test_ac1_deps_default_to_no_fast_backend() -> None:
    assert Harness(FakeLlm({})).deps().fast_llm_backend is None  # type: ignore[arg-type]


def test_ac1_cascade_off_makes_one_call_on_the_normal_chain_with_no_pass_field() -> None:
    llm = FakeLlm({PROMPT: [verdicts(DEMO1_MET)]})
    h = Harness(llm)
    result = run_case(h.deps(), "case-demo-1", EhrOrderEvent.model_validate(order("demo-1")))
    assert result.status == "READY_FOR_REVIEW"
    assert [c.prompt_id for c in llm.calls] == [PROMPT]
    (step,) = _eval_steps(h)
    assert "pass" not in step.inputs
    assert set(step.inputs) == {"drug", "hcpcs", "criteria"}


def test_ac1_cascade_off_keeps_the_g12_fast_style_answer_without_a_recheck() -> None:
    # With no fast backend there is no cascade, even though rule A would fit this answer.
    careful = CarefulLlm({"I.B": [G12_EXCLUSION_APPLIES]})
    llm = FakeLlm({PROMPT: [verdicts(DEMO1_MET)]})
    h = Harness(llm)
    result = run_case(h.deps(), f"case-{G12}", EhrOrderEvent.model_validate(order(G12)))
    assert result.status == "READY_FOR_REVIEW"  # the known wrong answer of a single fast pass
    assert careful.calls == []
    assert len(llm.calls) == 1


def test_ac1_enabled_in_settings_but_no_fast_backend_is_still_off() -> None:
    llm = FakeLlm({PROMPT: [verdicts(DEMO1_MET)]})
    h = Harness(llm)
    base = h.deps()
    cascade = base.settings.llm.cascade.model_copy(update={"enabled": True})
    settings = base.settings.model_copy(
        update={"llm": base.settings.llm.model_copy(update={"cascade": cascade})}
    )
    deps = replace(base, settings=settings)
    result = run_case(deps, "case-demo-1", EhrOrderEvent.model_validate(order("demo-1")))
    assert result.status == "READY_FOR_REVIEW"
    assert len(llm.calls) == 1
    assert all("pass" not in s.inputs for s in _eval_steps(h))


# ---- AC3: the fast pass


def test_ac3_fast_pass_sends_every_criterion_in_one_call_on_the_fast_backend() -> None:
    fast = _fast(verdicts(DEMO1_MET))
    careful = CarefulLlm()
    result, h = _run("demo-1", fast, careful)
    assert [c.prompt_id for c in fast.calls] == [PROMPT]
    assert list(_criteria_entries(_fast_prompt(fast))) == PEMBRO_ORDER
    (step,) = _pass(h, "fast")
    assert step.inputs["pass"] == "fast"
    assert step.inputs["criteria"] == PEMBRO_ORDER
    assert step.inputs["drug"] == "pembrolizumab"
    assert step.provider == "fast"
    assert (step.prompt_id, step.prompt_version) == (PROMPT, 3)  # no new prompt
    assert result.status == "READY_FOR_REVIEW"


def test_ac3_fast_parse_failure_step_is_still_marked_fast() -> None:
    fast = _fast("not json", "still not json")
    careful = CarefulLlm({cid: [v] for cid, v in DEMO1_MET.items()})
    _, h = _run("demo-1", fast, careful)
    (step,) = _pass(h, "fast")
    assert step.validation == "parse_failure"


# ---- AC4 in the workflow: what is and isn't re-checked


def test_ac4_nothing_risky_makes_no_careful_calls() -> None:
    # demo-1 has no MedicationStatement, so the cleared exclusion I.B is not rule A.
    fast = _fast(verdicts(DEMO1_MET))
    careful = CarefulLlm()
    result, h = _run("demo-1", fast, careful)
    assert careful.calls == []
    assert _pass(h, "careful") == []
    assert len(_eval_steps(h)) == 1
    assert {cid: r.status for cid, r in _results(result).items()} == {
        "II.U.1-stage": "met",
        "II.U.1-drivers": "met",
        "II.U.1.c": "met",
        "I.B": "not_met",
    }
    assert result.status == "READY_FOR_REVIEW"


def _fabricated_stage(messages: Sequence[ChatMessage]) -> str:
    reply = json.loads(verdicts(DEMO1_MET)(messages))
    for r in reply["results"]:
        if r["criterion_id"] == "II.U.1-stage":
            r["chart_evidence"][0]["quote"] = "Stage IB (localized), no metastases"
    return json.dumps(reply)


@pytest.mark.parametrize(
    "fast_reply",
    [
        verdicts({**DEMO1_MET, "II.U.1-stage": Verdict("unknown", policy_quote="")}),
        _fabricated_stage,
        verdicts({k: v for k, v in DEMO1_MET.items() if k != "II.U.1-stage"}),
    ],
    ids=["model-unknown", "failed-citation", "no-result"],
)
def test_ac4_rule_c_rechecks_an_unknown_whatever_its_cause(fast_reply: object) -> None:
    fast = _fast(fast_reply)
    careful = CarefulLlm({"II.U.1-stage": [DEMO1_MET["II.U.1-stage"]]})
    result, h = _run("demo-1", fast, careful)
    assert careful.calls == [("II.U.1-stage",)]
    (step,) = _pass(h, "careful")
    assert (step.inputs["rule"], step.inputs["criteria"]) == ("C", ["II.U.1-stage"])
    assert _results(result)["II.U.1-stage"].status == "met"
    assert result.status == "READY_FOR_REVIEW"


def test_ac4_rule_c_rechecks_every_criterion_after_a_fast_parse_failure() -> None:
    fast = _fast("not json", "still not json")
    careful = CarefulLlm({cid: [v] for cid, v in DEMO1_MET.items()})
    result, h = _run("demo-1", fast, careful)
    assert sorted(careful.calls) == sorted((cid,) for cid in PEMBRO_ORDER)
    assert [s.inputs["criteria"] for s in _pass(h, "careful")] == [[c] for c in PEMBRO_ORDER]
    assert {s.inputs["rule"] for s in _pass(h, "careful")} == {"C"}
    assert result.status == "READY_FOR_REVIEW"


def test_ac4_rule_c_low_self_rating_rechecks_all_but_verified_mets() -> None:
    fast = _fast(verdicts(DEMO1_MET, self_confidence="low"))
    careful = CarefulLlm({"I.B": [Verdict("not_met")]})
    _, h = _run("demo-1", fast, careful)
    assert careful.calls == [("I.B",)]
    (step,) = _pass(h, "careful")
    assert (step.inputs["rule"], step.inputs["criteria"]) == ("C", ["I.B"])


def test_ac4_never_an_unknown_caused_by_a_policy_exception() -> None:
    spec = {**DEMO1_MET, "II.U.1-drivers": Verdict("met", DRIVERS, exception_applies=True)}
    careful = CarefulLlm({"II.U.1-drivers": [DEMO1_MET["II.U.1-drivers"]]})
    result, _ = _run("demo-1", _fast(verdicts(spec)), careful)
    assert careful.calls == []
    drivers = _results(result)["II.U.1-drivers"]
    assert drivers.status == "unknown"
    assert "policy exception" in drivers.verification_note
    assert result.status == "NEEDS_HUMAN_REVIEW"


def _without_text(text: str) -> Callable[[PolicyChunk], PolicyChunk | None]:
    return lambda c: None if c.text == text else c


def test_ac4_never_a_criterion_whose_text_is_not_in_the_policy_chunks() -> None:
    target = citation_targets(committed_criteria()[PEMBRO_FILE])["II.U.1-drivers"]
    careful = CarefulLlm({"II.U.1-drivers": [DEMO1_MET["II.U.1-drivers"]]})
    result, _ = _run(
        "demo-1",
        _fast(verdicts(DEMO1_MET)),
        careful,
        retriever=committed_retriever(adjust=_without_text(target.text)),
    )
    assert careful.calls == []
    assert _results(result)["II.U.1-drivers"].status == "unknown"


def _cps_avastin_page(page: int) -> Callable[[PolicyChunk], PolicyChunk | None]:
    text = citation_targets(committed_criteria()[AETNA_BEV_FILE])["CPS-avastin"].text
    return lambda c: replace(c, page=page) if c.text == text else c


G7 = {
    "I.E": Verdict("met", [("dx-crc", "code.text")]),
    **{x: Verdict("not_met") for x in ("EIU-I.squamous-lung", "EIU-II", "EIU-IV")},
}


def test_ac4_never_a_preferred_product_result_decided_by_rule_even_when_unknown() -> None:
    careful = CarefulLlm()
    result, _ = _run(
        "g7-policy-silent",
        _fast(verdicts(G7, self_confidence="low")),  # low: every eligible answer is re-checked
        careful,
        retriever=committed_retriever(adjust=_cps_avastin_page(3)),
    )
    rules = {c: r for c, r in _results(result, "bevacizumab").items() if c.startswith("CPS-")}
    assert rules["CPS-avastin"].status == "unknown"  # decided by rule, then failed its check
    asked = {cid for call in careful.calls for cid in call}
    assert not any(cid.startswith("CPS-") for cid in asked)


# ---- AC5: the careful pass


def test_ac5_g12_shaped_exclusion_rechecked_to_met_makes_the_drug_not_met() -> None:
    fast = _fast(verdicts(DEMO1_MET))
    careful = CarefulLlm({"I.B": [G12_EXCLUSION_APPLIES]})
    result, h = _run(G12, fast, careful)
    assert careful.calls == [("I.B",)]
    ib = _results(result)["I.B"]
    assert ib.status == "met" and ib.verified  # the exclusion applies
    assert _drug(result, "pembrolizumab").outcome == "NOT_MET"
    assert result.status == "NOT_MET"
    (step,) = _pass(h, "careful")
    assert step.inputs["pass"] == "careful"
    assert step.inputs["rule"] == "A"
    assert step.inputs["criteria"] == ["I.B"]
    assert step.inputs["drug"] == "pembrolizumab"
    assert step.provider == "careful"
    assert (step.prompt_id, step.prompt_version) == (PROMPT, 3)


def test_ac5_g02_shaped_not_met_rechecked_to_missing_evidence_needs_docs() -> None:
    fast = _fast(verdicts(G02_FAST))
    careful = CarefulLlm({"II.H": [G02_PENDING]})
    result, h = _run(G02, fast, careful)
    assert careful.calls == [("II.H",)]  # I.B: demo-2 has no MedicationStatement
    assert _results(result)["II.H"].status == "missing_evidence"
    assert result.status == "NEEDS_DOCS"
    (step,) = _pass(h, "careful")
    assert (step.inputs["rule"], step.inputs["criteria"]) == ("B", ["II.H"])
    (draft,) = h.recorder.outbox
    assert (draft.kind, draft.recipient) == ("document_request", "outside_lab")


def test_ac5_the_careful_prompt_holds_only_the_one_criterion_and_the_same_chart() -> None:
    fast = _fast(verdicts(DEMO1_MET))
    careful = CarefulLlm({"I.B": [G12_EXCLUSION_APPLIES]})
    _run(G12, fast, careful)
    (prompt,) = careful.prompts
    fast_prompt = _fast_prompt(fast)
    entries = _criteria_entries(prompt)
    assert list(entries) == ["I.B"]
    assert entries["I.B"] == _criteria_entries(fast_prompt)["I.B"]  # same wording and evidence
    chart = fast_prompt.rsplit("<chart>", 1)[1].split("</chart>", 1)[
        0
    ]  # the data block, not the instructions
    assert chart and chart in prompt
    for other in ("II.U.1-stage", "II.U.1-drivers", "II.U.1.c"):
        assert f"[{other}]" not in prompt


def test_ac5_the_careful_answer_goes_through_the_same_citation_check() -> None:
    def fabricated(messages: Sequence[ChatMessage]) -> str:
        reply = json.loads(verdicts({"I.B": G12_EXCLUSION_APPLIES})(messages))
        reply["results"][0]["chart_evidence"][0]["quote"] = "Completed nivolumab with a response."
        return json.dumps(reply)

    careful = CarefulLlm({"I.B": [fabricated]})
    result, _ = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    ib = _results(result)["I.B"]
    assert ib.status == "unknown" and not ib.verified  # not the fast "not_met" either
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_ac5_a_rechecked_fda_label_stand_in_is_still_adjusted() -> None:
    demo3_fast = {
        "DSC-crc": Verdict("unknown", policy_quote=""),
        "PPC-intolerance": Verdict("not_met"),
        "PPC-attestation": Verdict("not_met"),
    }
    careful = CarefulLlm({"DSC-crc": [Verdict("met", [("dx-crc", "code.text")])]})
    result, _ = _run("demo-3", _fast(verdicts(demo3_fast)), careful)
    assert careful.calls == [("DSC-crc",)]
    assert _results(result, "bevacizumab")["DSC-crc"].status == "met_fda_stand_in"  # FR-4a


def _three_unknown() -> FakeLlm:
    spec = {
        **{cid: Verdict("unknown", policy_quote="") for cid in PEMBRO_ORDER[:3]},
        "I.B": Verdict("not_met"),
    }
    return _fast(verdicts(spec))


THREE = PEMBRO_ORDER[:3]


def test_ac5_audit_steps_are_in_criterion_order_when_calls_finish_out_of_order() -> None:
    careful = CarefulLlm(
        {cid: [DEMO1_MET[cid]] for cid in THREE},
        delays={"II.U.1-stage": 0.4, "II.U.1-drivers": 0.2, "II.U.1.c": 0.0},
    )
    result, h = _run("demo-1", _three_unknown(), careful)
    steps = _eval_steps(h)
    assert [s.inputs.get("pass") for s in steps] == ["fast", "careful", "careful", "careful"]
    assert [s.inputs["criteria"] for s in steps[1:]] == [[c] for c in THREE]
    assert {cid: r.status for cid, r in _results(result).items()} == {
        "II.U.1-stage": "met",
        "II.U.1-drivers": "met",
        "II.U.1.c": "met",
        "I.B": "not_met",
    }
    assert [r.criterion_id for r in _drug(result, "pembrolizumab").results] == PEMBRO_ORDER
    assert result.status == "READY_FOR_REVIEW"


def test_ac5_rechecks_run_in_parallel_up_to_max_parallel() -> None:
    # Each re-check waits for the other two: only a parallel careful pass can finish.
    careful = CarefulLlm(
        {cid: [DEMO1_MET[cid]] for cid in THREE}, barrier=threading.Barrier(3, timeout=5)
    )
    result, _ = _run("demo-1", _three_unknown(), careful, max_parallel=4)
    assert careful.max_in_flight == 3
    assert result.status == "READY_FOR_REVIEW"


def test_ac5_never_more_than_max_parallel_at_a_time() -> None:
    careful = CarefulLlm({cid: [DEMO1_MET[cid]] for cid in THREE}, delays=dict.fromkeys(THREE, 0.1))
    result, _ = _run("demo-1", _three_unknown(), careful, max_parallel=2)
    assert careful.max_in_flight <= 2
    assert result.status == "READY_FOR_REVIEW"


def test_ac5_max_parallel_one_still_works_one_at_a_time() -> None:
    careful = CarefulLlm(
        {cid: [DEMO1_MET[cid]] for cid in THREE}, delays=dict.fromkeys(THREE, 0.05)
    )
    result, h = _run("demo-1", _three_unknown(), careful, max_parallel=1)
    assert careful.max_in_flight == 1
    assert sorted(careful.calls) == sorted((c,) for c in THREE)
    assert [s.inputs["criteria"] for s in _pass(h, "careful")] == [[c] for c in THREE]
    assert result.status == "READY_FOR_REVIEW"


# ---- AC6: fail safe


@pytest.mark.parametrize(
    "failure",
    [
        [ProviderError("careful", "HTTP 503", retryable=True, status=503)],
        ["not json", "still not json"],
    ],
    ids=["provider-error", "parse-failure-after-retry"],
)
def test_ac6_a_failed_recheck_is_unknown_never_the_fast_answer(failure: list[Answer]) -> None:
    careful = CarefulLlm({"I.B": failure})
    result, h = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    ib = _results(result)["I.B"]
    assert ib.status == "unknown"  # the fast answer was "not_met"
    assert not ib.verified
    assert ib.verification_note.startswith("careful re-check failed")
    assert result.status == "NEEDS_HUMAN_REVIEW"
    (step,) = _pass(h, "careful")
    assert (step.inputs["rule"], step.inputs["criteria"]) == ("A", ["I.B"])
    assert step.validation not in ("ok", "ok_after_retry")


def test_ac6_a_careful_answer_for_a_different_id_is_unknown_and_the_extra_id_is_dropped() -> None:
    other = verdicts({"II.U.1-stage": Verdict("not_met", [STAGE])})
    careful = CarefulLlm({"I.B": [other]})
    result, _ = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    results = _results(result)
    assert results["I.B"].status == "unknown"
    assert results["I.B"].verification_note.startswith("careful re-check gave no result")
    assert results["II.U.1-stage"].status == "met"  # the stray answer never replaces it
    assert [r.criterion_id for r in _drug(result, "pembrolizumab").results] == PEMBRO_ORDER
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_ac6_fast_parse_failure_repaired_by_every_recheck_is_not_a_parse_failure() -> None:
    careful = CarefulLlm({cid: [v] for cid, v in DEMO1_MET.items()})
    result, _ = _run("demo-1", _fast("not json", "still not json"), careful)
    assert all(r.verified for r in _drug(result, "pembrolizumab").results)
    assert result.status == "READY_FOR_REVIEW"


def test_ac6_fast_parse_failure_with_one_failed_recheck_needs_human_review() -> None:
    answers: dict[str, list[Answer]] = {cid: [v] for cid, v in DEMO1_MET.items()}
    answers["II.U.1.c"] = [ProviderError("careful", "timeout", retryable=True, status=None)]
    careful = CarefulLlm(answers)
    result, _ = _run("demo-1", _fast("not json", "still not json"), careful)
    results = _results(result)
    assert results["II.U.1.c"].status == "unknown"
    assert results["II.U.1.c"].verification_note.startswith("careful re-check failed")
    for cid in ("II.U.1-stage", "II.U.1-drivers"):
        assert results[cid].status == "met"
    assert result.status == "NEEDS_HUMAN_REVIEW"


def _confidence(result: CaseRunResult):  # type: ignore[no-untyped-def]
    conf = _drug(result, "pembrolizumab").confidence
    assert conf is not None
    return conf


def test_ac6_a_fast_retry_does_not_count_when_none_of_its_answers_is_kept() -> None:
    careful = CarefulLlm({cid: [v] for cid, v in DEMO1_MET.items()})
    result, _ = _run("demo-1", _fast("not json", verdicts(ALL_UNKNOWN)), careful)
    conf = _confidence(result)
    assert conf.level != "low"
    assert not any("retry" in r for r in conf.reasons)
    assert result.status == "READY_FOR_REVIEW"


def test_ac6_a_low_fast_self_rating_does_not_count_when_none_of_its_answers_is_kept() -> None:
    careful = CarefulLlm({cid: [v] for cid, v in DEMO1_MET.items()})
    result, _ = _run("demo-1", _fast(verdicts(ALL_UNKNOWN, self_confidence="low")), careful)
    conf = _confidence(result)
    assert conf.level != "low"
    assert not any("rated its own answer low" in r for r in conf.reasons)
    assert result.status == "READY_FOR_REVIEW"


def test_ac6_a_low_fast_self_rating_counts_when_fast_answers_are_kept() -> None:
    careful = CarefulLlm({"I.B": [Verdict("not_met")]})
    result, _ = _run("demo-1", _fast(verdicts(DEMO1_MET, self_confidence="low")), careful)
    conf = _confidence(result)
    assert conf.level == "low"
    assert any("rated its own answer low" in r for r in conf.reasons)


def test_ac6_a_kept_careful_answer_that_needed_a_retry_lowers_confidence() -> None:
    careful = CarefulLlm({"I.B": ["not json", Verdict("not_met")]})
    result, h = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    assert _results(result)["I.B"].status == "not_met"  # careful agreed, after one retry
    conf = _confidence(result)
    assert conf.level == "low"
    assert any("retry" in r for r in conf.reasons)
    (step,) = _pass(h, "careful")
    assert step.validation == "ok_after_retry"


def test_ac6_a_kept_careful_answer_rated_low_lowers_confidence() -> None:
    careful = CarefulLlm({"I.B": [Verdict("not_met")]}, self_confidence={"I.B": "low"})
    result, _ = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    conf = _confidence(result)
    assert conf.level == "low"
    assert any("rated its own answer low" in r for r in conf.reasons)


def test_ac6_kept_answers_all_high_and_first_time_keep_confidence_up() -> None:
    careful = CarefulLlm({"I.B": [Verdict("not_met")]})
    result, _ = _run(G12, _fast(verdicts(DEMO1_MET)), careful)
    conf = _confidence(result)
    assert conf.level != "low"
    assert result.status == "READY_FOR_REVIEW"  # careful confirmed the exclusion is cleared
