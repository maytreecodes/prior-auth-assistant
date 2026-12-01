"""Task 24 AC11: drug notes and halt reasons say what happened in plain words, with no plan ID,
criteria file name, policy document ID or patient ID in them. The raw error goes to a structured
log line that carries the case ID and no patient details.

Task 24 AC12 (added 2026-12-01): the halt reasons for an unsupported insurer/plan and for a plan
with no PA list carry no payer or plan ID; those IDs go to a log line with the case ID. The
unsupported drug code reason keeps its HCPCS codes.
Task 24 AC14 (added 2026-12-01): the drug notes no longer name the drug; the header adds
"<product>: " once.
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
from app.adapters.pa_requirements import DEFAULT_DIR as PA_LISTS_DIR
from app.adapters.pa_requirements import FilePaRequirements
from app.domain.criteria import (
    AmbiguousIndication,
    CriteriaError,
    IncompleteReview,
    NoMatchingIndication,
)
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

# Task 24 AC14: the notes no longer name the drug (the drug card and the header label do).
NO_POLICY = "no policy for this plan covers this drug"
NO_RULES = "no reviewed rules are on file"
INTEGRITY = "the rules file failed its integrity check"
UNREVIEWED = "the rules haven't been reviewed by a person yet"
INCOMPLETE = "the rules review is incomplete: it needs both a reviewer and a date"
NO_MATCH = "none of the uses the policy covers matches this patient"
AMBIGUOUS = "more than one use the policy covers could match; a person must choose"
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


def test_ac11_ac14_no_covering_policy_note_has_no_plan_or_drug_id_and_no_product() -> None:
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


# ---- AC12: plain halt reasons for the patient's insurance ---------------------------------

UNSUPPORTED_PLAN = "this patient's insurance plan isn't supported yet"
NO_PA_LIST = "there's no list yet of which drugs need PA under this plan"


def _logged_ids(logs: Sequence[MutableMapping[str, Any]], *ids: str) -> bool:
    """One log line for this case carries every given ID as a field value."""
    return any(e.get("case_id") == CASE_ID and all(i in e.values() for i in ids) for e in logs)


def _assert_no_insurance_ids(result: CaseRunResult, *ids: str) -> None:
    for text in [*result.reasons, result.transitions[-1].reason]:
        for internal in ids:
            assert internal not in text, f"{internal!r} in {text!r}"


def test_ac12_unsupported_insurer_halt_reason_is_plain() -> None:
    result = _run(_deps({}), "g9-unsupported-payer")
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [UNSUPPORTED_PLAN]
    assert result.transitions[-1].reason == UNSUPPORTED_PLAN


def test_edge_ac12_unsupported_insurer_reason_has_no_ids_and_the_log_line_carries_them() -> None:
    with capture_logs() as logs:
        result = _run(_deps({}), "g9-unsupported-payer")
    _assert_no_insurance_ids(result, "cigna", "cigna-commercial")
    assert _logged_ids(logs, "cigna", "cigna-commercial"), "payer and plan IDs logged for the case"
    _no_patient_in_logs(logs, patient("g9-unsupported-payer"))


def _pa_lists_without(tmp_path: Path, plan_id: str) -> FilePaRequirements:
    directory = tmp_path / "pa-requirements"
    shutil.copytree(PA_LISTS_DIR, directory)
    (directory / f"{plan_id}.yaml").unlink()
    return FilePaRequirements(directory)


def test_ac12_plan_with_no_pa_list_halt_reason_is_plain(tmp_path: Path) -> None:
    deps = dataclasses.replace(_deps({}), pa_lists=_pa_lists_without(tmp_path, "aetna-commercial"))
    result = _run(deps)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [NO_PA_LIST]
    assert result.transitions[-1].reason == NO_PA_LIST


def test_edge_ac12_no_pa_list_reason_has_no_ids_and_the_log_line_carries_them(
    tmp_path: Path,
) -> None:
    deps = dataclasses.replace(_deps({}), pa_lists=_pa_lists_without(tmp_path, "aetna-commercial"))
    with capture_logs() as logs:
        result = _run(deps)
    _assert_no_insurance_ids(result, "aetna", "aetna-commercial")
    assert _logged_ids(logs, "aetna", "aetna-commercial"), "payer and plan IDs logged for the case"
    _no_patient_in_logs(logs, patient("demo-1"))


def test_review_pa_list_refused_by_the_sync_says_so_and_logs_why() -> None:
    """Reviewer finding (main-session test): a list that exists but failed the registry sync
    isn't "no list yet"; the log line keeps the cause."""
    deps = dataclasses.replace(
        _deps({}), pa_lists=FilePaRequirements(PA_LISTS_DIR, active_plans=())
    )
    with capture_logs() as logs:
        result = _run(deps)
    assert result.reasons == ["this plan's PA list hasn't passed its checks yet"]
    _assert_no_insurance_ids(result, "aetna", "aetna-commercial")
    assert any(e.get("case_id") == CASE_ID and e.get("error") == "PaListNotActive" for e in logs)
    _no_patient_in_logs(logs, patient("demo-1"))


def test_edge_ac12_same_unsupported_insurer_event_twice_gives_the_same_plain_reason() -> None:
    deps = _deps({})
    first, second = _run(deps, "g9-unsupported-payer"), _run(deps, "g9-unsupported-payer")
    assert first.reasons == second.reasons == [UNSUPPORTED_PLAN]


def test_ac12_unsupported_drug_halt_reason_keeps_its_hcpcs_codes() -> None:
    result = _run(_deps({}), "g10-unsupported-drug")
    assert len(result.reasons) == 1
    # Task 28: the reason is the unsupported drug's labelled note; it still names the code.
    assert result.reasons == [
        "J9299: this drug isn't supported yet, so no PA answer or rules check"
    ]


# ---- AC14: notes don't repeat the drug name -----------------------------------------------


class _RaisingCriteria:
    """A criteria store whose rules for every drug can't be used, for the given reason."""

    def __init__(self, error: CriteriaError) -> None:
        self._error = error

    def load(self, document_id: str, drug_id: str) -> object:
        raise self._error


@pytest.mark.parametrize(
    ("error", "note"),
    [
        (IncompleteReview("aetna-cpb-0890: needs both reviewed_by and reviewed_on"), INCOMPLETE),
        (NoMatchingIndication("aetna-cpb-0890: no indication matches this case"), NO_MATCH),
        (AmbiguousIndication("aetna-cpb-0890: two indications match"), AMBIGUOUS),
    ],
    ids=["incomplete-review", "no-matching-indication", "ambiguous-indication"],
)
def test_ac14_other_criteria_notes_do_not_name_the_drug(error: CriteriaError, note: str) -> None:
    deps = dataclasses.replace(_deps(), criteria=_RaisingCriteria(error))
    with capture_logs() as logs:
        result = _run(deps)
    keytruda = _keytruda(result)
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [note]
    assert result.reasons == [f"Keytruda: {note}"]
    _assert_no_internal_ids(keytruda.notes + result.reasons)
    assert _logged(logs, str(error))


def test_ac14_header_line_reads_product_then_the_plain_note(tmp_path: Path) -> None:
    criteria = unsigned_criteria_dir(tmp_path / "criteria")
    result = _run(_deps(demo=False, criteria_dir=criteria))
    assert result.reasons == ["Keytruda: the rules haven't been reviewed by a person yet"]


def _header_cases(tmp_path: Path) -> list[CaseRunResult]:
    base = _deps()
    coverage = tuple(
        c
        for c in base.catalog.coverage
        if not (c.plan == "aetna-commercial" and c.drug == "pembrolizumab")
    )
    no_policy = dataclasses.replace(
        base, catalog=base.catalog.model_copy(update={"coverage": coverage})
    )
    integrity = dataclasses.replace(
        _deps(),
        criteria=FileCriteriaStore(CRITERIA_DIR, demo_allow_unreviewed=True, approved_hashes={}),
    )
    return [
        _run(no_policy),
        _run(_deps(criteria_dir=_criteria_dir_without(tmp_path / "a", PEMBRO_FILE))),
        _run(integrity),
        _run(_deps(demo=False, criteria_dir=unsigned_criteria_dir(tmp_path / "b" / "criteria"))),
        *(
            _run(dataclasses.replace(_deps(), criteria=_RaisingCriteria(e)))
            for e in (IncompleteReview("x"), NoMatchingIndication("x"), AmbiguousIndication("x"))
        ),
    ]


def test_edge_ac14_no_header_reason_contains_the_product_twice(tmp_path: Path) -> None:
    results = _header_cases(tmp_path)
    reasons = [r for result in results for r in result.reasons]
    assert len(reasons) == 7, reasons
    for reason in reasons:
        assert reason.startswith("Keytruda: "), reason
        assert reason.count("Keytruda") == 1, reason
    for result in results:
        for note in _keytruda(result).notes:
            assert "Keytruda" not in note, note


def test_edge_ac14_backbone_and_target_notes_on_one_case_each_name_their_drug_once(
    tmp_path: Path,
) -> None:
    criteria = unsigned_criteria_dir(tmp_path / "criteria")
    result = _run(_deps(demo=False, criteria_dir=criteria), "g15-branded-backbone")
    assert result.reasons, "g15 with unreviewed rules blocks on both drugs"
    for reason in result.reasons:
        product, _, note = reason.partition(": ")
        assert product in {"Pemfexy", "Keytruda"}, reason
        assert product not in note, reason


def test_ac11_unsupported_drug_halt_reason_is_unchanged() -> None:
    result = _run(_deps({}), "g10-unsupported-drug")
    assert len(result.reasons) == 1
    assert result.reasons == [
        "J9299: this drug isn't supported yet, so no PA answer or rules check"
    ]  # Task 28 wording
