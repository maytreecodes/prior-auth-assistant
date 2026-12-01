"""Task 28: an order with a code the assistant doesn't support (e.g. nivolumab, J9299) no longer
halts before the PA answers. Each supported code gets its PA decision from the plan's PA list;
each unsupported code is listed once as a drug row with an unknown PA answer; no criteria are
checked and no model call is made; the case goes to NEEDS_HUMAN_REVIEW with plain blockers.

Workflow tests with a FakeLlm that has no scripted replies, so any model call fails, and the
tests also check that it was never called. Synthetic patients only."""

import dataclasses
import shutil
from pathlib import Path
from typing import Any

from app.adapters.llm.fake import FakeLlm
from app.adapters.pa_requirements import DEFAULT_DIR as PA_LISTS_DIR
from app.adapters.pa_requirements import FilePaRequirements
from app.domain.pa_requirements import decide
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import DrugResult
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import Harness, order

CASE_ID = "case-unsupported-drug"

# AC2 and AC3: the exact notes (Claude's proposal in docs/03-tasks.md, Task 28).
UNSUPPORTED_NOTE = "this drug isn't supported yet, so no PA answer or rules check"
NOT_CHECKED_NOTE = "not checked: the order includes a drug that isn't supported"
# Task 24 AC12: the plain halt reasons that must still win.
NO_PA_LIST = "there's no list yet of which drugs need PA under this plan"
UNSUPPORTED_PLAN = "this patient's insurance plan isn't supported yet"
# The old halt reason (a raw list of codes). AC4: the header no longer shows it.
OLD_HALT_PREFIX = "unsupported drug code(s):"


def _no_model() -> FakeLlm:
    """A FakeLlm with no scripted reply: any call raises, and `calls` records it."""
    return FakeLlm({})


def _harness() -> Harness:
    return Harness(_no_model())


def _event(case_id: str = "g10-unsupported-drug", **changes: Any) -> EhrOrderEvent:
    return EhrOrderEvent.model_validate({**order(case_id), **changes})


def _drugs(*codes: str) -> list[dict[str, Any]]:
    return [{"hcpcs": c, "dose": None} for c in codes]


def _run(h: Harness, event: EhrOrderEvent, deps: WorkflowDeps | None = None) -> CaseRunResult:
    return run_case(deps or h.deps(), CASE_ID, event)


def _by_code(result: CaseRunResult) -> dict[str, DrugResult]:
    return {d.hcpcs: d for d in result.drugs}


def _assert_unsupported_row(drug: DrugResult, code: str) -> None:
    assert drug.drug_id is None
    assert drug.role == "unsupported"
    assert drug.hcpcs == code
    assert drug.product == code  # the order event carries no product name
    assert drug.pa is None
    assert drug.pa_required is False  # the property; the stored value is null (pa is None)
    assert drug.outcome == "NEEDS_HUMAN_REVIEW"
    assert drug.notes == [UNSUPPORTED_NOTE]
    assert drug.results == []
    assert drug.confidence is None
    assert drug.policy_id is None


def _expected_pa(h: Harness, plan: str, code: str, on: Any):  # type: ignore[no-untyped-def]
    """The PA decision a fully supported order gets for this code (AC1: exactly the same)."""
    return decide(h.deps().pa_lists.for_plan(plan), code, on=on)


def _step(h: Harness, node: str):  # type: ignore[no-untyped-def]
    steps = [s for s in h.recorder.steps if s.node == node]
    assert len(steps) == 1, f"expected one {node} step, got {[s.node for s in h.recorder.steps]}"
    return steps[0]


# ---- AC1: PA answers for the known drugs ---------------------------------------------------


def test_ac1_g10_known_drugs_get_their_pa_decision_from_the_plan_list() -> None:
    h = _harness()
    event = _event()
    result = _run(h, event)
    drugs = _by_code(result)
    for code in ("J9045", "J9305"):
        assert code in drugs, f"{code} has no drug row"
        expected = _expected_pa(h, "aetna-commercial", code, event.ordered_on)
        assert drugs[code].pa == expected, code
        assert drugs[code].pa is not None and drugs[code].pa.citation is not None
        assert drugs[code].pa_required is False
    assert drugs["J9045"].drug_id == "carboplatin"
    assert drugs["J9305"].drug_id == "pemetrexed"


def test_ac1_known_drugs_have_the_same_pa_answer_as_in_a_fully_supported_order() -> None:
    """The same codes ordered without J9299 (demo-1's carboplatin + pemetrexed) give the same
    decisions and citations."""
    h_mixed, h_full = _harness(), _harness()
    mixed = _run(h_mixed, _event("demo-1", drugs=_drugs("J9045", "J9305", "J9299")))
    full = _run(h_full, _event("demo-1", event_id="evt-full", drugs=_drugs("J9045", "J9305")))
    mixed_by, full_by = _by_code(mixed), _by_code(full)
    for code in ("J9045", "J9305"):
        assert mixed_by[code].pa == full_by[code].pa, code
        assert mixed_by[code].product == full_by[code].product, code
        assert mixed_by[code].role == full_by[code].role, code


# ---- AC2: each unsupported code is listed once ---------------------------------------------


def test_ac2_g10_lists_j9299_as_one_unsupported_drug_row() -> None:
    result = _run(_harness(), _event())
    rows = [d for d in result.drugs if d.hcpcs == "J9299"]
    assert len(rows) == 1
    _assert_unsupported_row(rows[0], "J9299")
    assert sorted(d.hcpcs for d in result.drugs) == ["J9045", "J9299", "J9305"]


def test_ac2_edge_malformed_code_is_listed_as_an_unsupported_row() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9045", "XYZ")))
    drugs = _by_code(result)
    _assert_unsupported_row(drugs["XYZ"], "XYZ")
    assert drugs["J9045"].pa is not None and drugs["J9045"].pa_required is False
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert not any("HCPCS" in r for r in result.reasons)  # no "not a HCPCS code" halt


def test_ac2_edge_same_unsupported_code_twice_gives_one_row() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9045", "J9299", "J9299")))
    assert [d.hcpcs for d in result.drugs].count("J9299") == 1
    assert result.reasons.count(f"J9299: {UNSUPPORTED_NOTE}") == 1


def test_ac2_edge_lowercase_and_padded_code_is_normalised_before_the_check() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs(" j9045 ", " j9299 ")))
    drugs = _by_code(result)
    assert set(drugs) == {"J9045", "J9299"}
    _assert_unsupported_row(drugs["J9299"], "J9299")
    assert drugs["J9045"].drug_id == "carboplatin"


def test_ac2_edge_padded_and_plain_copies_of_one_unsupported_code_give_one_row() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9299", " j9299 ")))
    assert [d.hcpcs for d in result.drugs] == ["J9299"]


# ---- AC3: no criteria check, no model call ---------------------------------------------------


def test_ac3_g10_makes_no_model_call_and_checks_no_criteria() -> None:
    h = _harness()
    result = _run(h, _event())
    assert h.llm.calls == []
    assert all(d.results == [] for d in result.drugs)
    assert "evaluate_criteria" not in [s.node for s in h.recorder.steps]


def test_ac3_g10_known_drugs_that_need_no_pa_are_no_pa_required() -> None:
    drugs = _by_code(_run(_harness(), _event()))
    for code in ("J9045", "J9305"):
        assert drugs[code].outcome == "NO_PA_REQUIRED", code
        assert drugs[code].notes == [], code


def test_ac3_edge_target_that_needs_pa_shows_pa_needed_with_citation_and_no_criteria() -> None:
    """J9299 + J9271 (Keytruda, PA required on the Aetna list): PA needed with its citation, no
    criteria, no model call, routed to human review with the "not checked" note."""
    h = _harness()
    event = _event("demo-1", drugs=_drugs("J9299", "J9271"))
    result = _run(h, event)
    assert h.llm.calls == []
    keytruda = _by_code(result)["J9271"]
    assert keytruda.drug_id == "pembrolizumab"
    assert keytruda.pa == _expected_pa(h, "aetna-commercial", "J9271", event.ordered_on)
    assert keytruda.pa_required is True
    assert keytruda.pa is not None and keytruda.pa.citation is not None
    assert keytruda.results == []
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert keytruda.notes == [NOT_CHECKED_NOTE]
    _assert_unsupported_row(_by_code(result)["J9299"], "J9299")
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_ac3_every_supported_drug_that_needs_pa_is_not_checked_on_a_regimen_plan() -> None:
    """UHC bundles a regimen into one request; with an unsupported code in the order, no drug is
    decided with its target: each one that needs PA gets the "not checked" note instead."""
    h = _harness()
    result = _run(
        h,
        _event("demo-3", drugs=[*order("demo-3")["drugs"], {"hcpcs": "J9299"}]),  # type: ignore[list-item]
    )
    assert h.llm.calls == []
    supported = [d for d in result.drugs if d.hcpcs != "J9299"]
    assert len(supported) == 4
    assert any(d.pa_required for d in supported), "demo-3's Avastin needs PA under UHC"
    for d in supported:
        assert d.pa is not None, d.hcpcs
        assert d.results == [], d.hcpcs
        if d.pa_required:
            assert d.outcome == "NEEDS_HUMAN_REVIEW", d.hcpcs
            assert d.notes == [NOT_CHECKED_NOTE], d.hcpcs
        else:
            assert d.outcome == "NO_PA_REQUIRED", d.hcpcs
    assert result.status == "NEEDS_HUMAN_REVIEW"


# ---- AC4: case status and plain blockers -----------------------------------------------------


def test_ac4_g10_is_needs_human_review_naming_the_unsupported_drug_in_plain_words() -> None:
    result = _run(_harness(), _event())
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [f"J9299: {UNSUPPORTED_NOTE}"]
    assert result.transitions[-1].to_status.value == "NEEDS_HUMAN_REVIEW"


def test_ac4_header_has_no_raw_list_of_codes() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9045", "J9299", "XYZ")))
    assert not any(r.startswith(OLD_HALT_PREFIX) for r in result.reasons)
    assert sorted(result.reasons) == sorted(
        [f"J9299: {UNSUPPORTED_NOTE}", f"XYZ: {UNSUPPORTED_NOTE}"]
    )


def test_ac4_target_needing_pa_adds_its_not_checked_blocker() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9299", "J9271")))
    assert sorted(result.reasons) == sorted(
        [f"J9299: {UNSUPPORTED_NOTE}", f"Keytruda: {NOT_CHECKED_NOTE}"]
    )


def test_ac4_audit_transition_keeps_every_note() -> None:
    result = _run(_harness(), _event("demo-1", drugs=_drugs("J9299", "J9271")))
    reason = result.transitions[-1].reason
    assert UNSUPPORTED_NOTE in reason
    assert NOT_CHECKED_NOTE in reason


# ---- AC5: audit steps ------------------------------------------------------------------------


def test_ac5_split_regimen_step_still_records_the_unsupported_codes() -> None:
    h = _harness()
    _run(h, _event())
    step = _step(h, "split_regimen")
    assert step.inputs["unsupported"] == ["J9299"]
    assert step.inputs["codes"] == ["J9045", "J9305", "J9299"]


def test_ac5_pa_requirements_step_records_the_known_drugs_decisions() -> None:
    h = _harness()
    _run(h, _event())
    decisions = _step(h, "pa_requirements").inputs["decisions"]
    assert decisions["J9045"] is False
    assert decisions["J9305"] is False
    assert decisions.get("J9299") is None  # never decided


def test_ac5_pa_requirements_step_records_a_pa_needed_decision_for_a_known_target() -> None:
    h = _harness()
    _run(h, _event("demo-1", drugs=_drugs("J9299", "J9271")))
    step = _step(h, "pa_requirements")
    assert step.inputs["decisions"] == {"J9271": True}
    assert step.inputs.get("outcome") != "unsupported"


# ---- AC6: no drafts --------------------------------------------------------------------------


def test_ac6_g10_creates_no_drafts() -> None:
    h = _harness()
    _run(h, _event())
    assert h.recorder.outbox == []
    assert not any(s.node.startswith("draft") for s in h.recorder.steps)


def test_ac6_target_needing_pa_with_an_unsupported_code_creates_no_drafts() -> None:
    h = _harness()
    _run(h, _event("demo-1", drugs=_drugs("J9299", "J9271")))
    assert h.recorder.outbox == []
    assert h.llm.calls == []


# ---- edge cases ------------------------------------------------------------------------------


def test_edge_every_code_unsupported_gives_only_unsupported_rows_and_no_pa_list_error() -> None:
    h = _harness()
    result = _run(h, _event("demo-1", drugs=_drugs("J9299", "XYZ")))
    assert sorted(d.hcpcs for d in result.drugs) == ["J9299", "XYZ"]
    for d in result.drugs:
        _assert_unsupported_row(d, d.hcpcs)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert sorted(result.reasons) == sorted(
        [f"J9299: {UNSUPPORTED_NOTE}", f"XYZ: {UNSUPPORTED_NOTE}"]
    )
    assert not any(s.inputs.get("outcome") == "unsupported" for s in h.recorder.steps)
    assert h.llm.calls == []
    assert h.recorder.outbox == []


def _pa_lists_without(tmp_path: Path, plan_id: str) -> FilePaRequirements:
    directory = tmp_path / "pa-requirements"
    shutil.copytree(PA_LISTS_DIR, directory)
    (directory / f"{plan_id}.yaml").unlink()
    return FilePaRequirements(directory)


def test_edge_unsupported_code_on_a_plan_with_no_pa_list_the_plan_halt_wins(
    tmp_path: Path,
) -> None:
    h = _harness()
    deps = dataclasses.replace(h.deps(), pa_lists=_pa_lists_without(tmp_path, "aetna-commercial"))
    result = _run(h, _event(), deps)
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [NO_PA_LIST]
    assert result.drugs == []
    assert h.llm.calls == []


def test_edge_unsupported_code_on_an_unsupported_plan_the_insurance_halt_wins() -> None:
    h = _harness()
    result = _run(h, _event("g9-unsupported-payer", drugs=_drugs("J9045", "J9299")))
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert result.reasons == [UNSUPPORTED_PLAN]
    assert result.drugs == []
    assert h.llm.calls == []


def test_edge_same_event_twice_gives_the_same_answer() -> None:
    h = _harness()
    deps = h.deps()
    first, second = _run(h, _event(), deps), _run(h, _event(), deps)
    assert (first.status, first.reasons) == (second.status, second.reasons)
    assert [(d.hcpcs, d.outcome, d.pa_required) for d in first.drugs] == [
        (d.hcpcs, d.outcome, d.pa_required) for d in second.drugs
    ]
    assert len(second.drugs) == 3
    assert h.recorder.outbox == []
