"""Task 8 AC8–AC11: citations name real policy chunks chosen by code, the cited document's
register row supplies the citation details, policy exceptions and cautions travel with results,
and the criterion's own section is preferred. Synthetic patients, FakeLlm only."""

import copy
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT
from app.domain.citations import citing_chunks
from app.ports.llm import ChatMessage
from app.ports.policy import PolicyChunk
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import PROMPT_ID, PROMPT_VERSION
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import (
    CRITERIA_DIR,
    CitationTarget,
    Harness,
    Verdict,
    citation_targets,
    committed_criteria,
    committed_retriever,
    order,
    patient,
    register_row,
    verdicts,
)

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
DEMO3 = {
    "DSC-crc": Verdict("met", [("dx-crc", "code.text")]),
    "PPC-intolerance": Verdict("not_met"),
    "PPC-attestation": Verdict("not_met"),
}
G7 = {
    "I.E": Verdict("met", [("dx-crc", "code.text")]),
    **{x: Verdict("not_met") for x in ("EIU-I.squamous-lung", "EIU-II", "EIU-IV")},
}
NOTE = json.dumps({"subject": "Criteria not met", "body": "Reasons and alternatives."})
PEMBRO_FILE = "aetna-cpb-0890--pembrolizumab"
UHC_BEV_FILE = "uhc-oncology-medication--bevacizumab"
AETNA_BEV_FILE = "aetna-cpb-0685--bevacizumab"
PROGRAM_SUMMARY = "aetna-clinical-program-summary"
DRIVERS_EXCEPTION = "unless testing is not feasible due to insufficient tissue"


def _targets(file_stem: str) -> dict[str, CitationTarget]:
    return citation_targets(committed_criteria()[file_stem])


def _run(case_id: str, script: dict[str, list[object]], h: Harness | None = None):  # type: ignore[no-untyped-def]
    h = h or Harness(FakeLlm(script))  # type: ignore[arg-type]
    result = run_case(h.deps(), f"case-{case_id}", EhrOrderEvent.model_validate(order(case_id)))
    return result, h


def _drug(result: CaseRunResult, drug_id: str):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == drug_id)


def _by_id(result: CaseRunResult, drug_id: str) -> dict[str, object]:
    return {r.criterion_id: r for r in _drug(result, drug_id).results}


def _expected_chunks(h: Harness, target: CitationTarget) -> tuple[str, ...]:
    return citing_chunks(
        target.text, h.retriever.document_chunks(target.document), section=target.section
    )


def _prompt(h: Harness) -> str:
    return "\n".join(m.content for m in h.llm.calls[0].messages)


def _criteria_entries(prompt: str) -> dict[str, str]:
    """The prompt's <criteria> block, split into one entry per criterion id."""
    block = prompt.split("<criteria>", 1)[1].split("</criteria>", 1)[0]
    parts = re.split(r"(?m)^- \[", block)[1:]
    return {part.split("]", 1)[0]: part for part in parts}


# ---- AC8: citations name real chunks, chosen by code


@pytest.mark.parametrize(
    ("case_id", "drug_id", "file_stem", "script"),
    [
        ("demo-1", "pembrolizumab", PEMBRO_FILE, {"criterion_eval": [verdicts(DEMO1_MET)]}),
        (
            "demo-3",
            "bevacizumab",
            UHC_BEV_FILE,
            {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]},
        ),
    ],
    ids=["demo-1", "demo-3"],
)
def test_ac8_demo_results_carry_the_chunk_ids_citing_chunks_picks(
    case_id: str, drug_id: str, file_stem: str, script: dict[str, list[object]]
) -> None:
    result, h = _run(case_id, script)
    targets = _targets(file_stem)
    cited = [r for r in _drug(result, drug_id).results if r.policy is not None]
    assert cited
    for r in cited:
        expected = _expected_chunks(h, targets[r.criterion_id])
        assert expected, f"fixture: no chunk holds {r.criterion_id}"
        assert r.policy.chunk_ids == expected, r.criterion_id


def test_ac8_demo_1_still_routes_ready_with_verified_chunk_citations() -> None:
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    assert result.status == "READY_FOR_REVIEW"
    for r in _drug(result, "pembrolizumab").results:
        assert r.verified, (r.criterion_id, r.verification_note)


def test_ac8_the_evaluate_step_lists_the_chosen_chunk_ids() -> None:
    result, h = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    targets = _targets(PEMBRO_FILE)
    expected = {
        cid
        for r in _drug(result, "pembrolizumab").results
        for cid in _expected_chunks(h, targets[r.criterion_id])
    }
    step = next(s for s in h.recorder.steps if s.node == "evaluate_criteria")
    assert expected
    assert set(step.retrieved_chunk_ids) == expected


def test_ac8_chunks_are_fetched_through_the_policy_port() -> None:
    calls: list[str] = []
    retriever = committed_retriever()
    fetch = retriever.document_chunks

    def spy(document_id: str):  # type: ignore[no-untyped-def]
        calls.append(document_id)
        return fetch(document_id)

    retriever.document_chunks = spy  # type: ignore[method-assign]
    h = Harness(FakeLlm({"criterion_eval": [verdicts(DEMO1_MET)]}), retriever=retriever)  # type: ignore[arg-type]
    result, _ = _run("demo-1", {}, h)
    assert "aetna-cpb-0890" in calls
    assert result.status == "READY_FOR_REVIEW"


def test_ac8_a_document_with_no_chunks_is_unknown_and_goes_to_review_without_crashing() -> None:
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1_MET)]}),  # type: ignore[arg-type]
        retriever=committed_retriever(without=["aetna-cpb-0890"]),
    )
    result, _ = _run("demo-1", {}, h)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    for r in _drug(result, "pembrolizumab").results:
        assert r.status == "unknown", r.criterion_id
        assert not r.verified


def test_ac8_the_models_own_section_and_page_are_never_used() -> None:
    def with_made_up_location(messages: Sequence[ChatMessage]) -> str:
        reply = json.loads(verdicts(DEMO1_MET)(messages))
        for r in reply["results"]:
            r["section"] = "A section the model made up"
            r["page"] = 99
            r["chunk_ids"] = ["aetna-cpb-0890#made-up"]
        return json.dumps(reply)

    result, h = _run("demo-1", {"criterion_eval": [with_made_up_location]})
    targets = _targets(PEMBRO_FILE)
    for r in _drug(result, "pembrolizumab").results:
        if r.policy is None:
            continue
        assert r.policy.section == targets[r.criterion_id].section
        assert r.policy.page != 99
        assert "aetna-cpb-0890#made-up" not in r.policy.chunk_ids
    assert result.status == "READY_FOR_REVIEW"


def test_ac8_the_policy_retriever_is_a_required_dependency() -> None:
    base = Harness(FakeLlm({})).deps()  # type: ignore[arg-type]
    fields = {k: v for k, v in base.__dict__.items() if k != "retriever"}
    with pytest.raises(TypeError):
        WorkflowDeps(**fields)


# ---- AC9: the cited document supplies the citation details


def test_ac9_citation_details_come_from_the_cited_documents_register_row() -> None:
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    row = register_row("aetna-cpb-0890")
    for r in _drug(result, "pembrolizumab").results:
        assert r.policy is not None, r.criterion_id
        assert r.policy.document_id == "aetna-cpb-0890"
        assert (r.policy.version, r.policy.url, r.policy.as_of) == (
            row.version,
            row.url,
            row.retrieved,
        ), r.criterion_id


def test_ac9_a_stand_in_is_cited_from_the_fda_label_with_its_register_row() -> None:
    result, h = _run("demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})
    target = _targets(UHC_BEV_FILE)["DSC-crc"]
    dsc = _by_id(result, "bevacizumab")["DSC-crc"]
    row = register_row(target.document)
    assert dsc.status == "met_fda_stand_in"  # type: ignore[attr-defined]
    assert dsc.policy.document_id == target.document  # type: ignore[attr-defined]
    assert dsc.policy.chunk_ids == _expected_chunks(h, target)  # type: ignore[attr-defined]
    assert (dsc.policy.version, dsc.policy.url, dsc.policy.as_of) == (  # type: ignore[attr-defined]
        row.version,
        row.url,
        row.retrieved,
    )


def test_ac9_ordered_mvasi_meets_aetnas_preferred_product_rules_by_code_from_the_summary() -> None:
    result, h = _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})
    targets = _targets(AETNA_BEV_FILE)
    rules = {cid: r for cid, r in _by_id(result, "bevacizumab").items() if cid.startswith("CPS-")}
    assert rules, "an ordered preferred product meets the program-summary rules by code"
    row = register_row(PROGRAM_SUMMARY)
    for cid, r in rules.items():
        assert r.status == "met", cid  # type: ignore[attr-defined]
        assert r.verified, cid  # type: ignore[attr-defined]
        policy = r.policy  # type: ignore[attr-defined]
        assert policy.document_id == PROGRAM_SUMMARY, cid
        assert policy.section == targets[cid].section
        assert policy.page == targets[cid].page
        assert policy.chunk_ids == _expected_chunks(h, targets[cid]), cid
        assert policy.chunk_ids
        assert (policy.version, policy.url, policy.as_of) == (row.version, row.url, row.retrieved)
    assert not any(cid in _prompt(h) for cid in rules)  # decided by rule, not asked
    assert result.status == "READY_FOR_REVIEW"


def _zirabev_harness(script: dict[str, list[object]]) -> tuple[Harness, EhrOrderEvent]:
    """g7's Aetna chart and order with Zirabev (Q5118, non-preferred) instead of Mvasi."""
    bundle = copy.deepcopy(MockChart().get(patient("g7-policy-silent")))
    for e in bundle["entry"]:
        r = e["resource"]
        if r["resourceType"] == "MedicationRequest":
            for coding in r["medicationCodeableConcept"]["coding"]:
                if coding["code"] == "Q5107":
                    coding["code"] = "Q5118"

    class ZirabevChart(MockChart):
        def get(self, patient_id: str) -> dict:  # type: ignore[type-arg, override]
            return bundle

    event = order("g7-policy-silent")
    event["drugs"] = [
        {**d, "hcpcs": "Q5118"} if d["hcpcs"] == "Q5107" else d  # type: ignore[index]
        for d in event["drugs"]  # type: ignore[attr-defined]
    ]
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    base = h.deps()
    chart = ZirabevChart()

    def deps() -> WorkflowDeps:
        return WorkflowDeps(
            **{**base.__dict__, "chart": chart, "eligibility": MockEligibility(chart)}
        )

    h.deps = deps  # type: ignore[method-assign]
    return h, EhrOrderEvent.model_validate(event)


def test_ac9_ordered_zirabev_is_judged_by_the_model_and_cited_from_the_summary() -> None:
    spec = {**G7, "CPS-zirabev": Verdict("not_met")}
    h, event = _zirabev_harness({"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]})
    result = run_case(h.deps(), "case-g7-zirabev", event)
    assert "CPS-zirabev" in _criteria_entries(_prompt(h))  # asked of the model
    zirabev = _by_id(result, "bevacizumab")["CPS-zirabev"]
    target = _targets(AETNA_BEV_FILE)["CPS-zirabev"]
    assert zirabev.status == "not_met"  # type: ignore[attr-defined]
    assert "decided by rule" not in zirabev.verification_note  # type: ignore[attr-defined]
    policy = zirabev.policy  # type: ignore[attr-defined]
    assert policy.document_id == PROGRAM_SUMMARY
    assert policy.chunk_ids == _expected_chunks(h, target)
    row = register_row(PROGRAM_SUMMARY)
    assert (policy.version, policy.url, policy.as_of) == (row.version, row.url, row.retrieved)
    assert result.status == "NOT_MET"


# ---- AC10: policy exceptions and cautions


def test_ac10_prompt_v3_is_a_new_file_and_the_old_one_stays() -> None:
    assert (PROMPT_ID, PROMPT_VERSION) == ("criterion_eval", 3)
    assert (REPO_ROOT / "prompts" / "criterion_eval.v3.md").is_file()
    assert (REPO_ROOT / "prompts" / "criterion_eval.v2.md").is_file()


def test_ac10_the_prompt_shows_the_exception_only_for_criteria_that_have_one() -> None:
    _, h = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    step = next(s for s in h.recorder.steps if s.node == "evaluate_criteria")
    assert step.prompt_version == 3
    entries = _criteria_entries(_prompt(h))
    assert set(entries) == set(DEMO1_MET)
    assert f'exception: "{DRIVERS_EXCEPTION}"' in entries["II.U.1-drivers"]
    for cid in ("II.U.1-stage", "II.U.1.c", "I.B"):
        assert "exception:" not in entries[cid], cid


def test_ac10_model_says_the_exception_applies_so_the_criterion_is_unknown() -> None:
    spec = {**DEMO1_MET, "II.U.1-drivers": Verdict("met", DRIVERS, exception_applies=True)}
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(spec)]})
    drivers = _by_id(result, "pembrolizumab")["II.U.1-drivers"]
    assert drivers.status == "unknown"  # type: ignore[attr-defined]
    assert DRIVERS_EXCEPTION in drivers.verification_note  # type: ignore[attr-defined]
    assert result.status == "NEEDS_HUMAN_REVIEW"


@pytest.mark.parametrize("applies", [False, None], ids=["no", "omitted"])
def test_ac10_exception_no_or_omitted_leaves_the_result_unchanged(applies: bool | None) -> None:
    spec = {**DEMO1_MET, "II.U.1-drivers": Verdict("met", DRIVERS, exception_applies=applies)}
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(spec)]})
    assert _by_id(result, "pembrolizumab")["II.U.1-drivers"].status == "met"  # type: ignore[attr-defined]
    assert result.status == "READY_FOR_REVIEW"


def test_ac10_exception_reported_for_a_criterion_without_one_is_ignored() -> None:
    spec = {**DEMO1_MET, "II.U.1-stage": Verdict("met", [STAGE], exception_applies=True)}
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(spec)]})
    assert _by_id(result, "pembrolizumab")["II.U.1-stage"].status == "met"  # type: ignore[attr-defined]
    assert result.status == "READY_FOR_REVIEW"


def _caution(file_stem: str, criterion_id: str) -> str | None:
    criteria = committed_criteria()[file_stem]
    return next(c.caution for c in criteria.all_criteria() if c.id == criterion_id)


def test_ac10_caution_is_on_the_result_judged_by_the_model() -> None:
    result, _ = _run("demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})
    results = _by_id(result, "bevacizumab")
    expected = _caution(UHC_BEV_FILE, "PPC-intolerance")
    assert expected
    assert results["PPC-intolerance"].caution == expected  # type: ignore[attr-defined]
    assert results["DSC-crc"].caution is None  # type: ignore[attr-defined]


def test_ac10_caution_is_on_a_result_decided_by_rule() -> None:
    result, _ = _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})
    avastin = _by_id(result, "bevacizumab")["CPS-avastin"]
    expected = _caution(AETNA_BEV_FILE, "CPS-avastin")
    assert expected
    assert avastin.caution == expected  # type: ignore[attr-defined]


def test_ac10_caution_is_on_an_unknown_result_too() -> None:
    spec = {k: v for k, v in DEMO3.items() if k != "PPC-intolerance"}  # the model skipped it
    result, _ = _run("demo-3", {"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]})
    skipped = _by_id(result, "bevacizumab")["PPC-intolerance"]
    assert skipped.status == "unknown"  # type: ignore[attr-defined]
    assert skipped.caution == _caution(UHC_BEV_FILE, "PPC-intolerance")  # type: ignore[attr-defined]


# ---- AC11: the criterion's own section is preferred


def test_ac11_fixture_has_the_same_ii_u_1_c_wording_in_the_qlex_section_first() -> None:
    # Real data: CPB 0890's Keytruda Qlex II.B.1.c is word for word Keytruda IV's II.U.1.c,
    # and the Qlex chunk comes first in the document, so the first match is the wrong section.
    target = _targets(PEMBRO_FILE)["II.U.1.c"]
    holders = [
        c for c in committed_retriever().document_chunks("aetna-cpb-0890") if c.text == target.text
    ]
    assert len({c.section for c in holders}) == 2
    assert holders[0].section != target.section


def test_ac11_the_run_in_the_criterions_own_section_is_cited() -> None:
    result, h = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    target = _targets(PEMBRO_FILE)["II.U.1.c"]
    combo = _by_id(result, "pembrolizumab")["II.U.1.c"]
    chunks = {c.id: c for c in h.retriever.document_chunks("aetna-cpb-0890")}
    (cited,) = combo.policy.chunk_ids  # type: ignore[attr-defined]
    assert chunks[cited].section == target.section  # Keytruda IV, not the Qlex duplicate
    assert combo.status == "met"  # type: ignore[attr-defined]


def test_ac11_every_section_label_comes_from_the_reviewed_criterion() -> None:
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    targets = _targets(PEMBRO_FILE)
    for r in _drug(result, "pembrolizumab").results:
        assert r.policy is not None
        assert r.policy.section == targets[r.criterion_id].section


# ---- Review round 2 (Task 8), finding 1: no citing chunks → Unknown, whatever the verdict

DRAFT = json.dumps({"subject": "Request", "body": "Please send the pending result."})
NO_QUOTE = {
    "II.U.1-stage": Verdict("missing_evidence", policy_quote=""),
    "II.U.1-drivers": Verdict("missing_evidence", policy_quote=""),
    "II.U.1.c": Verdict("missing_evidence", policy_quote=""),
    "I.B": Verdict("not_met", policy_quote=""),  # exclusion cleared by absence, no quote
}


def test_no_chunks_for_the_document_makes_quoteless_verdicts_unknown_too() -> None:
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(NO_QUOTE)], "doc_request": [DRAFT]}),  # type: ignore[arg-type]
        retriever=committed_retriever(without=["aetna-cpb-0890"]),
    )
    result, _ = _run("demo-1", {}, h)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    for r in _drug(result, "pembrolizumab").results:
        assert r.status == "unknown", r.criterion_id
        assert not r.verified, r.criterion_id
        assert "aetna-cpb-0890" in r.verification_note, r.criterion_id


def _without_text(text: str) -> Callable[[PolicyChunk], PolicyChunk | None]:
    return lambda c: None if c.text == text else c


@pytest.mark.parametrize(
    ("criterion_id", "verdict"),
    [
        ("II.U.1-drivers", Verdict("met", DRIVERS)),
        ("II.U.1-drivers", Verdict("missing_evidence", policy_quote="")),
        ("I.B", Verdict("not_met", policy_quote="")),
    ],
    ids=["met", "missing-evidence-no-quote", "exclusion-absence-no-quote"],
)
def test_a_criterion_whose_text_no_chunk_holds_is_unknown(
    criterion_id: str, verdict: Verdict
) -> None:
    target = _targets(PEMBRO_FILE)[criterion_id]
    retriever = committed_retriever(adjust=_without_text(target.text))
    chunks = retriever.document_chunks(target.document)
    assert chunks  # the document is ingested ...
    assert citing_chunks(target.text, chunks, section=target.section) == ()  # ... but lacks it
    spec = {**DEMO1_MET, criterion_id: verdict}
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(spec)], "doc_request": [DRAFT]}),  # type: ignore[arg-type]
        retriever=retriever,
    )
    result, _ = _run("demo-1", {}, h)
    results = _by_id(result, "pembrolizumab")
    assert results[criterion_id].status == "unknown"  # type: ignore[attr-defined]
    assert not results[criterion_id].verified  # type: ignore[attr-defined]
    for other in set(DEMO1_MET) - {criterion_id}:
        assert results[other].verified, other  # type: ignore[attr-defined]
    assert result.status == "NEEDS_HUMAN_REVIEW"


# ---- Review round 2 (Task 8), finding 3: rules decided by code pass the same citation check


def _cps_avastin_chunk_page(page: int | None) -> Callable[[PolicyChunk], PolicyChunk | None]:
    text = _targets(AETNA_BEV_FILE)["CPS-avastin"].text
    return lambda c: replace(c, page=page) if c.text == text else c


def test_a_rule_decided_by_code_whose_page_differs_from_its_chunk_is_unknown() -> None:
    assert _targets(AETNA_BEV_FILE)["CPS-avastin"].page == 2
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(G7)]}),  # type: ignore[arg-type]
        retriever=committed_retriever(adjust=_cps_avastin_chunk_page(3)),
    )
    result, _ = _run("g7-policy-silent", {}, h)
    avastin = _by_id(result, "bevacizumab")["CPS-avastin"]
    assert avastin.status == "unknown"  # type: ignore[attr-defined]
    assert "page" in avastin.verification_note  # type: ignore[attr-defined]
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_a_rule_decided_by_code_without_a_page_gets_its_first_chunks_page(tmp_path: Path) -> None:
    criteria_dir = tmp_path / "criteria"
    criteria_dir.mkdir()
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if path.stem == AETNA_BEV_FILE:
            marker = "  - id: CPS-avastin\n"
            head, tail = text.split(marker, 1)
            assert "    page: 2\n" in tail.split("  - id:", 1)[0]
            text = head + marker + tail.replace("    page: 2\n", "", 1)
        (criteria_dir / path.name).write_text(text, encoding="utf-8")
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(G7)]}),  # type: ignore[arg-type]
        retriever=committed_retriever(adjust=_cps_avastin_chunk_page(7)),
        criteria_dir=criteria_dir,
    )
    result, _ = _run("g7-policy-silent", {}, h)
    avastin = _by_id(result, "bevacizumab")["CPS-avastin"]
    assert avastin.status == "met" and avastin.verified  # type: ignore[attr-defined]
    assert avastin.policy.page == 7  # type: ignore[attr-defined]


# ---- tech-lead: structured warnings at the no-citing-chunks failure points, and the audit list


def _phi_free(event: dict[str, object]) -> None:
    bundle = MockChart().get(patient("demo-1"))
    person = bundle["entry"][0]["resource"]
    family = person["name"][0]["family"]
    text = json.dumps(event, default=str)
    assert family not in text
    assert patient("demo-1") not in text


def test_a_document_without_chunks_is_logged_once_per_drug_evaluation() -> None:
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1_MET)]}),  # type: ignore[arg-type]
        retriever=committed_retriever(without=["aetna-cpb-0890"]),
    )
    with capture_logs() as logs:
        _run("demo-1", {}, h)
    events = [e for e in logs if e["event"] == "policy_document_has_no_chunks"]
    assert len(events) == 1
    (event,) = events
    assert event["case_id"] == "case-demo-1"
    assert event["document_id"] == "aetna-cpb-0890"
    _phi_free(event)
    assert not [e for e in logs if e["event"] == "criterion_text_not_in_chunks"]


def test_a_criterion_text_missing_from_an_ingested_document_is_logged() -> None:
    target = _targets(PEMBRO_FILE)["II.U.1-drivers"]
    h = Harness(
        FakeLlm({"criterion_eval": [verdicts(DEMO1_MET)]}),  # type: ignore[arg-type]
        retriever=committed_retriever(adjust=_without_text(target.text)),
    )
    with capture_logs() as logs:
        _run("demo-1", {}, h)
    events = [e for e in logs if e["event"] == "criterion_text_not_in_chunks"]
    assert len(events) == 1
    (event,) = events
    assert (event["case_id"], event["document_id"], event["criterion_id"]) == (
        "case-demo-1",
        "aetna-cpb-0890",
        "II.U.1-drivers",
    )
    _phi_free(event)
    assert not [e for e in logs if e["event"] == "policy_document_has_no_chunks"]


def test_the_audit_step_lists_the_results_chunk_ids_in_criterion_order_once_each() -> None:
    result, h = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    results = _drug(result, "pembrolizumab").results
    assert all(r.verified for r in results)
    expected = tuple(
        dict.fromkeys(cid for r in results if r.policy is not None for cid in r.policy.chunk_ids)
    )
    step = next(s for s in h.recorder.steps if s.node == "evaluate_criteria")
    assert expected
    assert tuple(step.retrieved_chunk_ids) == expected
