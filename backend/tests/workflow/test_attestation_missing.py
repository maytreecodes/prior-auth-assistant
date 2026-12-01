"""Task 29: a missing prescriber attestation is "Information missing", through `run_case` with a
scripted FakeLlm on the committed synthetic demo-3 patient (UHC, FOLFOX + brand Avastin), and on
a copy of that chart with a synthetic intolerance note added. No network, no API keys."""

import base64
import copy
import json
from pathlib import Path

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.llm.fake import FakeLlm
from app.domain.doc_requests import choose_recipient
from app.ports.chart import FhirBundle
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import DrugResult
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import Harness, Verdict, order, patient, verdicts

CASE = "demo-3"
CASE_ID = "case-attestation-missing"
ATTESTATION_NOTE = "no prescriber attestation found in the chart"
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
G03_SPEC = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
ONC_NOTE = ("onc-note", "content[0].attachment.data")
INTOLERANCE_NOTE = ("intolerance-note", "content[0].attachment.data")
# Synthetic note: a documented intolerance to the preferred product (Mvasi), with no outside-lab
# or referring-provider wording, so `choose_recipient` has no outside source to find.
INTOLERANCE_TEXT = (
    "Grade 3 infusion reaction during the first dose of Mvasi (bevacizumab-awwb); "
    "Mvasi stopped. Plan to continue with Avastin."
)
ONLY_GAP_SPEC = {
    **DSC,
    "PPC-intolerance": Verdict("met", [INTOLERANCE_NOTE]),
    "PPC-attestation": Verdict("not_met"),
}
NOTE = json.dumps({"subject": "Criteria not met", "body": "Reasons and alternatives."})
DOC_DRAFT = json.dumps({"subject": "Statement needed", "body": "Please add the statement."})


def _deps(h: Harness, chart: MockChart | None) -> WorkflowDeps:
    base = h.deps()
    if chart is None:
        return base
    return WorkflowDeps(**{**base.__dict__, "chart": chart, "eligibility": MockEligibility(chart)})


def _run(
    spec: dict[str, Verdict] | None,
    *,
    chart: MockChart | None = None,
    extra: dict[str, list[object]] | None = None,
    criterion_eval: list[object] | None = None,
) -> tuple[CaseRunResult, Harness]:
    replies = criterion_eval if criterion_eval is not None else [verdicts(spec or {})]
    script: dict[str, list[object]] = {"criterion_eval": replies, **(extra or {})}
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    result = run_case(_deps(h, chart), CASE_ID, EhrOrderEvent.model_validate(order(CASE)))
    return result, h


def _bundle_with_intolerance_note() -> FhirBundle:
    bundle = copy.deepcopy(MockChart().get(patient(CASE)))
    onc = next(
        e["resource"]
        for e in bundle["entry"]
        if e["resource"]["resourceType"] == "DocumentReference"
        and e["resource"]["id"].endswith("-onc-note")
    )
    note = copy.deepcopy(onc)
    note["id"] = onc["id"].removesuffix("-onc-note") + "-intolerance-note"
    note["type"] = {"text": "oncology progress note"}
    note["content"][0]["attachment"]["data"] = base64.b64encode(
        INTOLERANCE_TEXT.encode("utf-8")
    ).decode("ascii")
    note["content"][0]["attachment"]["title"] = "oncology progress note"
    bundle["entry"].append({"resource": note})
    return bundle


def _chart_with_intolerance_note(tmp_path: Path) -> MockChart:
    pid = patient(CASE)
    folder = tmp_path / "build"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.json").write_text(json.dumps(_bundle_with_intolerance_note()), "utf-8")
    return MockChart(folder)


def _bev(result: CaseRunResult) -> DrugResult:
    return next(d for d in result.drugs if d.drug_id == "bevacizumab")


def _result(result: CaseRunResult, cid: str):  # type: ignore[no-untyped-def]
    return next(r for r in _bev(result).results if r.criterion_id == cid)


def _prompts(h: Harness, prompt_id: str) -> list[str]:
    return [
        "\n".join(m.content for m in call.messages)
        for call in h.llm.calls
        if call.prompt_id == prompt_id
    ]


# ---- AC1: the rule, on G03 ----------------------------------------------------------------


def test_ac1_g03_attestation_not_met_on_absence_becomes_missing_evidence_with_the_note() -> None:
    result, _ = _run(G03_SPEC, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "missing_evidence"
    assert attest.verification_note == ATTESTATION_NOTE
    assert attest.charts == ()
    assert attest.reasons == "scripted not_met"  # the model's words are kept
    assert attest.caution  # the reviewer's note still travels with the result


def test_ac1_edge_policy_citation_without_chart_citation_becomes_missing_evidence() -> None:
    # The scripted verdict quotes the policy (the first 60 chars of the rule) but no chart item.
    result, h = _run(G03_SPEC, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.policy is not None
    assert attest.status == "missing_evidence"
    assert "[PPC-attestation]" in _prompts(h, "criterion_eval")[0]  # still asked of the model


def test_ac1_edge_no_policy_quote_and_no_chart_citation_becomes_missing_evidence() -> None:
    spec = {**G03_SPEC, "PPC-attestation": Verdict("not_met", policy_quote="")}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "missing_evidence"
    assert attest.verification_note == ATTESTATION_NOTE


def test_ac1_edge_intolerance_resting_on_absence_stays_not_met() -> None:
    result, _ = _run(G03_SPEC, extra={"care_team_note": [NOTE]})
    intolerance = _result(result, "PPC-intolerance")
    assert intolerance.status == "not_met"
    assert intolerance.verification_note != ATTESTATION_NOTE


# ---- AC2: a documented refusal stays "Not met" ---------------------------------------------


def test_ac2_attestation_not_met_citing_chart_evidence_stays_not_met() -> None:
    spec = {**G03_SPEC, "PPC-attestation": Verdict("not_met", [ONC_NOTE])}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "not_met"
    assert attest.verification_note != ATTESTATION_NOTE
    assert len(attest.charts) == 1
    assert result.status == "NOT_MET"


# ---- AC3: other answers unchanged ----------------------------------------------------------


def test_ac3_attestation_met_with_chart_evidence_stays_met() -> None:
    spec = {**G03_SPEC, "PPC-attestation": Verdict("met", [ONC_NOTE])}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "met"
    assert attest.verification_note != ATTESTATION_NOTE


def test_ac3_attestation_answered_missing_evidence_keeps_its_own_note() -> None:
    spec = {**G03_SPEC, "PPC-attestation": Verdict("missing_evidence")}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "missing_evidence"
    assert attest.verification_note != ATTESTATION_NOTE


def test_ac3_attestation_answered_unknown_stays_unknown() -> None:
    spec = {**G03_SPEC, "PPC-attestation": Verdict("unknown")}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "unknown"
    assert attest.verification_note != ATTESTATION_NOTE


def test_ac3_edge_attestation_unknown_because_its_policy_citation_failed_stays_unknown() -> None:
    bad_quote = "The insurer always covers every bevacizumab product without conditions"
    spec = {**G03_SPEC, "PPC-attestation": Verdict("not_met", policy_quote=bad_quote)}
    result, _ = _run(spec, extra={"care_team_note": [NOTE]})
    attest = _result(result, "PPC-attestation")
    assert attest.status == "unknown"
    assert attest.verified is False
    assert attest.verification_note != ATTESTATION_NOTE


def test_edge_parse_failure_leaves_the_attestation_unknown_and_the_case_for_human_review() -> None:
    result, _ = _run(None, criterion_eval=["not json", "still not json"])
    attest = _result(result, "PPC-attestation")
    assert attest.status == "unknown"
    assert attest.verification_note != ATTESTATION_NOTE
    assert _bev(result).outcome == "NEEDS_HUMAN_REVIEW"
    assert result.status == "NEEDS_HUMAN_REVIEW"


# ---- AC4: routing follows the existing rules -----------------------------------------------


def test_ac4_g03_drug_and_case_stay_not_met_because_intolerance_is_not_met() -> None:
    result, h = _run(G03_SPEC, extra={"care_team_note": [NOTE]})
    assert _bev(result).outcome == "NOT_MET"
    assert result.status == "NOT_MET"
    kinds = [d.kind for d in h.recorder.outbox]
    assert kinds == ["care_team_note"]  # NOT_MET drafts the care-team note, no document request


def test_ac4_fixture_chart_names_no_outside_source_so_recipient_defaults_to_internal_staff() -> (
    None
):
    choice = choose_recipient(_bundle_with_intolerance_note())
    assert choice.recipient == "internal_staff"


def test_ac4_attestation_as_the_only_gap_routes_drug_and_case_to_needs_docs(
    tmp_path: Path,
) -> None:
    chart = _chart_with_intolerance_note(tmp_path)
    result, _ = _run(ONLY_GAP_SPEC, chart=chart, extra={"doc_request": [DOC_DRAFT]})
    statuses = {r.criterion_id: r.status for r in _bev(result).results}
    assert statuses == {
        "DSC-crc": "met_fda_stand_in",
        "PPC-intolerance": "met",
        "PPC-attestation": "missing_evidence",
    }
    assert _bev(result).outcome == "NEEDS_DOCS"
    assert result.status == "NEEDS_DOCS"


def test_ac4_only_gap_drafts_one_document_request_to_internal_staff(tmp_path: Path) -> None:
    chart = _chart_with_intolerance_note(tmp_path)
    result, h = _run(ONLY_GAP_SPEC, chart=chart, extra={"doc_request": [DOC_DRAFT]})
    assert result.status == "NEEDS_DOCS"
    (draft,) = h.recorder.outbox
    assert draft.kind == "document_request"
    assert draft.recipient == "internal_staff"
    assert draft.drug_id == "bevacizumab"
    assert draft.status == "draft"  # sent only by a coordinator


def test_ac4_only_gap_document_request_asks_for_the_attestation(tmp_path: Path) -> None:
    chart = _chart_with_intolerance_note(tmp_path)
    _, h = _run(ONLY_GAP_SPEC, chart=chart, extra={"doc_request": [DOC_DRAFT]})
    (prompt,) = _prompts(h, "doc_request")
    assert "PPC-attestation" in prompt
    assert "PPC-intolerance" not in prompt  # met, so not asked for


def test_ac4_only_gap_template_document_request_lists_the_attestation(tmp_path: Path) -> None:
    # No scripted draft reply: the model fails and the plain template is used.
    chart = _chart_with_intolerance_note(tmp_path)
    _, h = _run(ONLY_GAP_SPEC, chart=chart, extra={"doc_request": []})
    (draft,) = h.recorder.outbox
    assert draft.generated_by == "template"
    assert draft.recipient == "internal_staff"
    assert "PPC-attestation" in draft.body
    assert "PPC-intolerance" not in draft.body


# ---- The G03 care-team note no longer lists the attestation as "not met" -------------------


def test_g03_care_team_note_prompt_lists_intolerance_but_not_the_attestation() -> None:
    _, h = _run(G03_SPEC, extra={"care_team_note": [NOTE]})
    (prompt,) = _prompts(h, "care_team_note")
    assert "PPC-intolerance" in prompt
    assert "PPC-attestation" not in prompt


def test_g03_template_care_team_note_lists_intolerance_but_not_the_attestation() -> None:
    _, h = _run(G03_SPEC, extra={"care_team_note": []})
    (draft,) = h.recorder.outbox
    assert draft.kind == "care_team_note"
    assert draft.generated_by == "template"
    assert "PPC-intolerance" in draft.body
    assert "PPC-attestation" not in draft.body
