"""Task 35 AC3/AC5/AC6: when a case cites a criteria file's own policy document and the registry's
version of that document differs from the file's `policy_version`, the drug gets a warning note,
the case carries on as normal, and an audit step and a `policy_version_changed` WARNING log line
record it. FDA labels and program summaries cited from the file are never compared.
FakeLlm, the committed synthetic patients and the committed criteria files only."""

import json
from collections.abc import Mapping, MutableMapping, Sequence
from typing import Any

from structlog.testing import capture_logs

from app.adapters.llm.fake import FakeLlm
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from app.workflow.recorder import StepRecord
from tests.workflow.conftest import (
    Harness,
    Verdict,
    committed_retriever,
    order,
    patient,
    reviewed_versions,
    verdicts,
)
from tests.workflow.test_workflow_citations import (
    DEMO1_MET,
    DEMO3,
    G7,
    _zirabev_harness,
)

CASE_ID = "case-t35-version"
AETNA_0890 = "aetna-cpb-0890"
UHC_POLICY = "uhc-oncology-medication"
REVIEWED_0890 = "Effective 11/07/2014; last review 10/27/2026; next review 07/22/2027"
NEW_0890 = "Effective 11/07/2014; last review 03/01/2027; next review 12/01/2027"
REVIEWED_UHC = "2026D0030AR, effective 09/01/2026"
NEW_UHC = "2027D0030AR, effective 01/01/2027"
CHANGED = "the policy has changed since its rules were reviewed"
NOTE = json.dumps({"subject": "Criteria not met", "body": "Reasons and alternatives."})
DEMO1_SCRIPT: dict[str, list[object]] = {"criterion_eval": [verdicts(DEMO1_MET)]}
DEMO3_SCRIPT: dict[str, list[object]] = {
    "criterion_eval": [verdicts(DEMO3)],
    "care_team_note": [NOTE],
}

Logs = Sequence[MutableMapping[str, Any]]


def _note(old: str, new: str) -> str:
    return f"{CHANGED} (reviewed: {old}; now: {new})"


def _run(
    case_id: str,
    script: Mapping[str, list[object]],
    versions: Mapping[str, str | None] | None = None,
) -> tuple[CaseRunResult, Harness, Logs]:
    h = Harness(
        FakeLlm(dict(script)),  # type: ignore[arg-type]
        retriever=committed_retriever(versions=versions),
    )
    with capture_logs() as logs:
        result = run_case(h.deps(), CASE_ID, EhrOrderEvent.model_validate(order(case_id)))
    return result, h, logs


def _drug(result: CaseRunResult, drug_id: str):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == drug_id)


def _changed_notes(result: CaseRunResult) -> list[str]:
    return [n for d in result.drugs for n in d.notes if CHANGED in n]


def _changed_logs(logs: Logs) -> list[MutableMapping[str, Any]]:
    return [e for e in logs if e.get("event") == "policy_version_changed"]


def _version_steps(h: Harness) -> list[StepRecord]:
    return [s for s in h.recorder.steps if s.node == "policy_version_check"]


def _blob(step: StepRecord) -> str:
    return json.dumps({"inputs": step.inputs, "output": step.output}, default=str)


def test_fixture_reviewed_versions_are_the_committed_ones() -> None:
    # Guards the constants below against a silent change to the committed criteria files.
    assert reviewed_versions()[AETNA_0890] == REVIEWED_0890
    assert reviewed_versions()[UHC_POLICY] == REVIEWED_UHC


# ---- AC3: a changed version warns, and the case carries on as normal -------------------------


def test_ac3_changed_policy_version_adds_the_note_to_the_drug() -> None:
    result, _, _ = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: NEW_0890})
    keytruda = _drug(result, "pembrolizumab")
    assert keytruda.notes.count(_note(REVIEWED_0890, NEW_0890)) == 1
    assert _changed_notes(result) == [_note(REVIEWED_0890, NEW_0890)]  # only on that drug


def test_ac3_changed_policy_version_case_continues_as_normal() -> None:
    baseline, _, _ = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    changed, _, _ = _run(
        "demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]}, {AETNA_0890: NEW_0890}
    )
    assert baseline.status == "READY_FOR_REVIEW"
    assert changed.status == baseline.status
    assert [t.to_status for t in changed.transitions] == [t.to_status for t in baseline.transitions]
    before, after = _drug(baseline, "pembrolizumab"), _drug(changed, "pembrolizumab")
    assert after.outcome == before.outcome == "READY_FOR_REVIEW"
    assert {r.criterion_id: r.status for r in after.results} == {
        r.criterion_id: r.status for r in before.results
    }
    assert [n for n in after.notes if CHANGED not in n] == before.notes
    assert (changed.confidence_level, changed.confidence_score) == (
        baseline.confidence_level,
        baseline.confidence_score,
    )


def test_ac3_changed_policy_version_is_recorded_as_an_audit_step() -> None:
    _, h, _ = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: NEW_0890})
    steps = [s for s in _version_steps(h) if REVIEWED_0890 in _blob(s) and NEW_0890 in _blob(s)]
    assert len(steps) == 1, [s.node for s in h.recorder.steps]
    (step,) = steps
    assert AETNA_0890 in _blob(step)
    assert patient("demo-1") not in _blob(step)


def test_ac3_changed_policy_version_logs_one_warning_with_the_case_id() -> None:
    _, _, logs = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: NEW_0890})
    (entry,) = _changed_logs(logs)
    assert entry["log_level"] == "warning"
    assert entry["case_id"] == CASE_ID
    assert AETNA_0890 in entry.values()
    for e in logs:  # no patient details in any log line
        assert all(patient("demo-1") not in str(v) for v in e.values()), e


def test_ac3_edge_versions_equal_gives_no_note_and_no_warning() -> None:
    result, _, logs = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: REVIEWED_0890})
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []
    assert result.status == "READY_FOR_REVIEW"


def test_ac3_default_test_register_gives_no_note() -> None:
    # The test register's own-policy versions differ from the files only in whitespace.
    result, _, logs = _run("demo-1", DEMO1_SCRIPT)
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []


def test_ac3_ac6_edge_whitespace_only_difference_is_treated_as_equal() -> None:
    spaced = "  Effective 11/07/2014;\n last review   10/27/2026;\tnext review 07/22/2027 "
    result, _, logs = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: spaced})
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []


def test_ac3_ac6_case_difference_is_a_change() -> None:
    upper = REVIEWED_0890.upper()
    result, _, _ = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: upper})
    assert _changed_notes(result) == [_note(REVIEWED_0890, upper)]


def test_ac3_edge_no_registry_version_gives_no_note_and_one_log_line() -> None:
    result, _, logs = _run("demo-1", DEMO1_SCRIPT, {AETNA_0890: None})
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []
    version_logs = [
        e
        for e in logs
        if e.get("case_id") == CASE_ID and str(e.get("event", "")).startswith("policy_version")
    ]
    assert len(version_logs) == 1, version_logs
    assert AETNA_0890 in version_logs[0].values()
    assert result.status == "READY_FOR_REVIEW"  # carries on as normal


def test_ac3_note_on_a_not_met_case_keeps_the_not_met_outcome() -> None:
    result, h, logs = _run("demo-3", DEMO3_SCRIPT, {UHC_POLICY: NEW_UHC})
    assert result.status == "NOT_MET"
    bev = _drug(result, "bevacizumab")
    assert bev.notes.count(_note(REVIEWED_UHC, NEW_UHC)) == 1
    assert len(_changed_logs(logs)) == 1
    (note,) = h.recorder.outbox  # the care-team note is still drafted
    assert note.kind == "care_team_note"


# ---- AC5: only the criteria file's own policy is compared -----------------------------------


def test_ac5_fda_label_version_is_not_compared_to_policy_version() -> None:
    # demo-3 cites the FDA label as the NCCN stand-in; its register version is unlike the UHC
    # file's policy_version, while the UHC policy's own version is unchanged.
    fda = {"fda-label-bevacizumab": "SPL version 40, effective 2027-01-01"}
    result, h, logs = _run("demo-3", DEMO3_SCRIPT, {**fda, UHC_POLICY: REVIEWED_UHC})
    dsc = next(r for r in _drug(result, "bevacizumab").results if r.criterion_id == "DSC-crc")
    assert dsc.policy is not None and dsc.policy.document_id == "fda-label-bevacizumab"
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []
    assert not any(
        "fda-label-bevacizumab" in _blob(s) and "SPL version 40" in _blob(s)
        for s in _version_steps(h)
    )


def test_ac5_with_both_changed_only_the_own_policy_is_named_in_the_note() -> None:
    fda = {"fda-label-bevacizumab": "SPL version 40, effective 2027-01-01"}
    result, _, logs = _run("demo-3", DEMO3_SCRIPT, {**fda, UHC_POLICY: NEW_UHC})
    assert _changed_notes(result) == [_note(REVIEWED_UHC, NEW_UHC)]
    assert len(_changed_logs(logs)) == 1
    assert "SPL version 40" not in " ".join(_drug(result, "bevacizumab").notes)


def test_ac5_program_summary_version_is_not_compared_to_policy_version() -> None:
    spec = {**G7, "CPS-zirabev": Verdict("not_met")}
    h, event = _zirabev_harness({"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]})
    # The harness's register: aetna-cpb-0685 matches its file (whitespace only); the program
    # summary's version ("register version of …") is unlike any policy_version.
    with capture_logs() as logs:
        result = run_case(h.deps(), CASE_ID, event)
    zirabev = next(
        r for r in _drug(result, "bevacizumab").results if r.criterion_id == "CPS-zirabev"
    )
    assert zirabev.policy is not None
    assert zirabev.policy.document_id == "aetna-clinical-program-summary"
    assert _changed_notes(result) == []
    assert _changed_logs(logs) == []
