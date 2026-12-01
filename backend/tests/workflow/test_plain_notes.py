"""Task 24 AC11: drug notes and halt reasons say what happened in plain words, with no plan ID,
criteria file name, policy document ID or patient ID in them. The raw error goes to a structured
log line that carries the case ID and no patient details.

Halt reasons for an unsupported insurer/plan or drug code are unchanged (Task 23 tests cover them).
Stored notes of old cases are not migrated; these tests cover new runs only.
"""

import dataclasses
import shutil
from collections.abc import MutableMapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from app.adapters.criteria.file_store import FileCriteriaStore
from app.adapters.llm.fake import FakeLlm
from app.domain.criteria import CriteriaError
from app.ports.chart import UnsupportedCoverage
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import (
    CRITERIA_DIR,
    Harness,
    Verdict,
    order,
    patient,
    unsigned_criteria_dir,
    verdicts,
)
from tests.workflow.test_workflow import DEMO1_MET, DROPPED_NOTE, STAGE

CASE_ID = "case-plain-notes"
PEMBRO_FILE = "aetna-cpb-0890--pembrolizumab.yaml"

NO_POLICY = "no policy for this plan covers Keytruda"
NO_RULES = "no reviewed rules are on file for Keytruda"
INTEGRITY = "Keytruda's rules file failed its integrity check"
UNREVIEWED = "Keytruda's rules haven't been reviewed by a person yet"
NO_CHART = "the patient's chart couldn't be found"
DROPPED = DROPPED_NOTE

# Internal identifiers that must never appear in a note or a case reason.
INTERNAL = ("aetna-commercial", "aetna-cpb-0890", "pembrolizumab", ".yaml", "--", patient("demo-1"))


def _run(deps: WorkflowDeps, case_id: str = "demo-1", **event: Any) -> CaseRunResult:
    return run_case(deps, CASE_ID, EhrOrderEvent.model_validate({**order(case_id), **event}))


def _deps(
    script: dict[str, list[object]] | None = None,
    *,
    demo: bool = True,
    criteria_dir: Path = CRITERIA_DIR,
) -> WorkflowDeps:
    llm = FakeLlm(script or {"criterion_eval": [verdicts(DEMO1_MET)]})  # type: ignore[arg-type]
    return Harness(llm, demo=demo, criteria_dir=criteria_dir).deps()


def _keytruda(result: CaseRunResult):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == "pembrolizumab")


def _assert_no_internal_ids(texts: list[str]) -> None:
    for text in texts:
        for internal in INTERNAL:
            assert internal not in text, f"{internal!r} in {text!r}"


def _criteria_dir_without(tmp_path: Path, name: str) -> Path:
    directory = tmp_path / "criteria"
    shutil.copytree(CRITERIA_DIR, directory)
    (directory / name).unlink()
    return directory


def _raw_error(store: FileCriteriaStore) -> str:
    with pytest.raises(CriteriaError) as exc:
        store.load("aetna-cpb-0890", "pembrolizumab")
    return str(exc.value)


def _logged(logs: Sequence[MutableMapping[str, Any]], raw: str) -> bool:
    """A log line for this case carries the raw error text."""
    return any(e.get("case_id") == CASE_ID and any(raw in str(v) for v in e.values()) for e in logs)


def _no_patient_in_logs(logs: Sequence[MutableMapping[str, Any]], patient_id: str) -> None:
    for entry in logs:
        assert all(patient_id not in str(v) for v in entry.values()), entry


# ---- no policy covers the drug for this plan ----------------------------------------------


def test_ac11_no_covering_policy_note_names_the_product_not_the_plan_or_drug_id() -> None:
    base = _deps()
    coverage = tuple(
        c
        for c in base.catalog.coverage
        if not (c.plan == "aetna-commercial" and c.drug == "pembrolizumab")
    )
    deps = dataclasses.replace(base, catalog=base.catalog.model_copy(update={"coverage": coverage}))
    result = _run(deps)
    keytruda = _keytruda(result)
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [NO_POLICY]
    assert result.reasons == [f"Keytruda: {NO_POLICY}"]
    _assert_no_internal_ids(keytruda.notes + result.reasons)


# ---- criteria file problems ---------------------------------------------------------------


def test_ac11_missing_criteria_file_note_says_no_reviewed_rules_are_on_file(tmp_path: Path) -> None:
    criteria = _criteria_dir_without(tmp_path, PEMBRO_FILE)
    raw = _raw_error(FileCriteriaStore(criteria, demo_allow_unreviewed=True))
    with capture_logs() as logs:
        result = _run(_deps(criteria_dir=criteria))
    keytruda = _keytruda(result)
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [NO_RULES]
    _assert_no_internal_ids(keytruda.notes + result.reasons)
    assert _logged(logs, raw), "the raw error goes to a log line with the case ID"
    _no_patient_in_logs(logs, patient("demo-1"))


def test_ac11_criteria_file_not_matching_the_approved_version_fails_its_integrity_check() -> None:
    store = FileCriteriaStore(CRITERIA_DIR, demo_allow_unreviewed=True, approved_hashes={})
    raw = _raw_error(store)
    deps = dataclasses.replace(_deps(), criteria=store)
    with capture_logs() as logs:
        result = _run(deps)
    keytruda = _keytruda(result)
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [INTEGRITY]
    _assert_no_internal_ids(keytruda.notes + result.reasons)
    assert _logged(logs, raw)
    _no_patient_in_logs(logs, patient("demo-1"))


def test_ac11_malformed_criteria_file_fails_its_integrity_check(tmp_path: Path) -> None:
    criteria = tmp_path / "criteria"
    shutil.copytree(CRITERIA_DIR, criteria)
    (criteria / PEMBRO_FILE).write_text("policy_id: [unclosed\n", encoding="utf-8")
    raw = _raw_error(FileCriteriaStore(criteria, demo_allow_unreviewed=True))
    with capture_logs() as logs:
        result = _run(_deps(criteria_dir=criteria))
    keytruda = _keytruda(result)
    assert keytruda.notes == [INTEGRITY]
    _assert_no_internal_ids(keytruda.notes + result.reasons)
    assert _logged(logs, raw)


def test_ac11_unreviewed_criteria_note_says_not_reviewed_by_a_person_yet(tmp_path: Path) -> None:
    criteria = unsigned_criteria_dir(tmp_path / "criteria")
    raw = _raw_error(FileCriteriaStore(criteria, demo_allow_unreviewed=False))
    with capture_logs() as logs:
        result = _run(_deps(demo=False, criteria_dir=criteria))
    keytruda = _keytruda(result)
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [UNREVIEWED]
    assert result.reasons == [f"Keytruda: {UNREVIEWED}"]
    _assert_no_internal_ids(keytruda.notes + result.reasons)
    assert "Maitri" not in " ".join(keytruda.notes)
    assert _logged(logs, raw)
    _no_patient_in_logs(logs, patient("demo-1"))


def test_edge_same_unreviewed_event_twice_gives_one_plain_note_each_run(tmp_path: Path) -> None:
    criteria = unsigned_criteria_dir(tmp_path / "criteria")
    script = {"criterion_eval": [verdicts(DEMO1_MET), verdicts(DEMO1_MET)]}
    h = Harness(FakeLlm(script), demo=False, criteria_dir=criteria)
    event = EhrOrderEvent.model_validate(order("demo-1"))
    first = run_case(h.deps(), CASE_ID, event)
    second = run_case(h.deps(), CASE_ID, event)
    assert _keytruda(first).notes == _keytruda(second).notes == [UNREVIEWED]
    assert second.reasons == [f"Keytruda: {UNREVIEWED}"]


# ---- patient not found --------------------------------------------------------------------


def test_ac11_patient_not_found_reason_has_no_patient_id() -> None:
    missing = "00000000-0000-4000-8000-000000000000"
    with capture_logs() as logs:
        result = _run(_deps(), patient_id=missing)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [NO_CHART]
    assert missing not in result.transitions[-1].reason
    _assert_no_internal_ids(result.reasons)
    assert all(missing not in r for r in result.reasons)
    assert any(e.get("case_id") == CASE_ID for e in logs), "a log line records it for this case"
    _no_patient_in_logs(logs, missing)


class _NoCoverage:
    """An eligibility port that can't read the patient's coverage."""

    def check(self, patient_id: str) -> object:
        raise UnsupportedCoverage("0 active Coverage resources")


def test_review_unreadable_coverage_reason_has_no_patient_id() -> None:
    """Reviewer finding (main-session test): the halt reason reaches the header and the audit."""
    patient_id = patient("demo-1")
    deps = dataclasses.replace(_deps(), eligibility=_NoCoverage())
    with capture_logs() as logs:
        result = _run(deps)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == ["the patient's insurance coverage couldn't be read"]
    assert patient_id not in result.transitions[-1].reason
    assert any(
        e.get("case_id") == CASE_ID and e.get("reason") == "0 active Coverage resources"
        for e in logs
    )
    _no_patient_in_logs(logs, patient_id)


# ---- a dropped extra result ----------------------------------------------------------------


def test_ac11_dropped_extra_result_note_is_plain_and_the_id_goes_to_the_log() -> None:
    spec = {**DEMO1_MET, "II.Z-invented": Verdict("met", [STAGE])}
    with capture_logs() as logs:
        result = _run(_deps({"criterion_eval": [verdicts(spec)]}))
    keytruda = _keytruda(result)
    assert "II.Z-invented" not in {r.criterion_id for r in keytruda.results}
    assert DROPPED in keytruda.notes
    assert not any("II.Z-invented" in n for n in keytruda.notes)
    assert any(
        e["event"] == "invented_criterion_dropped" and e["criterion_id"] == "II.Z-invented"
        for e in logs
    )
    assert result.status == "READY_FOR_REVIEW"


# ---- unchanged: unsupported insurer/plan and drug code halt reasons -----------------------


def test_ac11_unsupported_insurer_halt_reason_is_unchanged() -> None:
    result = _run(_deps({}), "g9-unsupported-payer")
    assert result.reasons == ["unsupported insurer/plan: cigna / cigna-commercial"]


def test_ac11_unsupported_drug_halt_reason_is_unchanged() -> None:
    result = _run(_deps({}), "g10-unsupported-drug")
    assert len(result.reasons) == 1
    assert result.reasons[0].startswith("unsupported drug code(s):")
