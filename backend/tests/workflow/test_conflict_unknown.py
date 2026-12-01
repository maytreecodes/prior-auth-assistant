"""Task 26: conflicting biomarker results force Unknown, through `evaluate_target_drug` with a
scripted FakeLlm on the committed synthetic patients (and copies of them with one changed
biomarker result)."""

import copy
import json
from collections.abc import Callable, MutableMapping, Sequence
from pathlib import Path
from typing import Any

from structlog.testing import capture_logs

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.llm.fake import FakeLlm
from app.domain.confidence import ConfidenceInputs, score_confidence
from app.ports.chart import FhirBundle
from app.workflow.deps import WorkflowDeps
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import Harness, Verdict, order, patient, verdicts
from tests.workflow.test_workflow import DEMO1_MET, DRIVERS, STAGE

CASE_ID = "case-conflict-unknown"
EGFR_NOTE = "conflicting EGFR results in the chart"
PLAIN_EGFR = "the chart has results for EGFR that disagree"
G8 = "g8-conflicting-egfr"
G8_SPEC = {
    **DEMO1_MET,
    "II.U.1-drivers": Verdict("met", [("egfr-tissue", "valueCodeableConcept.text"), *DRIVERS[1:]]),
}
DEMO2_SPEC = {
    "II.H": Verdict("missing_evidence", [("lab-pending", "content[0].attachment.data")]),
    "I.B": Verdict("not_met"),
}
DRAFT = json.dumps({"subject": "Request", "body": "Please send the pending result."})


def _deps(h: Harness, chart: MockChart | None = None) -> WorkflowDeps:
    base = h.deps()
    if chart is None:
        return base
    return WorkflowDeps(**{**base.__dict__, "chart": chart, "eligibility": MockEligibility(chart)})


def _run(
    case_id: str,
    spec: dict[str, Verdict],
    *,
    chart: MockChart | None = None,
    extra: dict[str, list[object]] | None = None,
) -> tuple[CaseRunResult, Harness]:
    script: dict[str, list[object]] = {"criterion_eval": [verdicts(spec)], **(extra or {})}
    h = Harness(FakeLlm(script))  # type: ignore[arg-type]
    result = run_case(_deps(h, chart), CASE_ID, EhrOrderEvent.model_validate(order(case_id)))
    return result, h


def _changed_chart(tmp_path: Path, case_id: str, change: Callable[[FhirBundle], None]) -> MockChart:
    """A chart folder holding one synthetic patient's bundle, changed by `change`."""
    pid = patient(case_id)
    bundle = copy.deepcopy(MockChart().get(pid))
    change(bundle)
    folder = tmp_path / "build"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.json").write_text(json.dumps(bundle), encoding="utf-8")
    return MockChart(folder)


def _observation(bundle: FhirBundle, suffix: str) -> dict[str, Any]:
    return next(
        e["resource"]
        for e in bundle["entry"]
        if e["resource"]["resourceType"] == "Observation" and e["resource"]["id"].endswith(suffix)
    )


def _add_biomarker(
    bundle: FhirBundle, template: dict[str, Any], suffix: str, marker: str, value: str
) -> None:
    obs = copy.deepcopy(template)
    pid = bundle["entry"][0]["resource"]["id"]
    obs["id"] = f"{pid}-{suffix}"
    obs["code"]["coding"][0]["code"] = marker
    obs["code"]["text"] = f"{marker} biomarker test"
    obs["valueCodeableConcept"]["text"] = value
    bundle["entry"].append({"resource": obs})


def _template() -> dict[str, Any]:
    """An Observation from a committed synthetic chart, to build new biomarker results from."""
    return copy.deepcopy(_observation(MockChart().get(patient(G8)), "-alk"))


def _keytruda(result: CaseRunResult):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == "pembrolizumab")


def _results(drug) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {r.criterion_id: r for r in drug.results}


def _g8_refs() -> tuple[str, str]:
    pid = patient(G8)
    return f"Observation/{pid}-egfr-tissue", f"Observation/{pid}-egfr-liquid"


# ---- AC1 / AC2 on G08: the model says "met" for the drivers rule ----------------------------


def test_ac1_ac2_g8_drivers_met_by_the_model_becomes_unknown_with_the_conflict_note() -> None:
    result, _ = _run(G8, G8_SPEC)
    drivers = _results(_keytruda(result))["II.U.1-drivers"]
    assert drivers.status == "unknown"
    assert drivers.verified is False
    assert drivers.verification_note == EGFR_NOTE


def test_ac2_g8_drivers_keeps_the_models_reasons_and_citations() -> None:
    result, _ = _run(G8, G8_SPEC)
    drivers = _results(_keytruda(result))["II.U.1-drivers"]
    assert drivers.reasons == "scripted met"
    tissue, _liquid = _g8_refs()
    assert tissue in {c.resource for c in drivers.charts}
    assert drivers.policy is not None


def test_ac3_g8_rules_that_neither_name_nor_cite_egfr_keep_their_status() -> None:
    result, _ = _run(G8, G8_SPEC)
    statuses = {cid: r.status for cid, r in _results(_keytruda(result)).items()}
    assert statuses == {
        "II.U.1-stage": "met",
        "II.U.1-drivers": "unknown",
        "II.U.1.c": "met",
        "I.B": "not_met",
    }


def test_ac1_g8_rule_citing_the_conflicting_observation_becomes_unknown() -> None:
    spec = {
        **G8_SPEC,
        "II.U.1-stage": Verdict("met", [STAGE, ("egfr-liquid", "valueCodeableConcept.text")]),
    }
    result, _ = _run(G8, spec)
    stage = _results(_keytruda(result))["II.U.1-stage"]
    assert (stage.status, stage.verified) == ("unknown", False)
    assert stage.verification_note == EGFR_NOTE


def test_ac2_edge_g8_drivers_not_met_or_missing_evidence_is_still_unknown() -> None:
    for status in ("not_met", "missing_evidence"):
        spec = {**G8_SPEC, "II.U.1-drivers": Verdict(status, G8_SPEC["II.U.1-drivers"].evidence)}
        result, _ = _run(G8, spec)
        drivers = _results(_keytruda(result))["II.U.1-drivers"]
        assert (drivers.status, drivers.verification_note) == ("unknown", EGFR_NOTE), status


def test_ac2_edge_g8_drivers_already_unknown_takes_the_conflict_note() -> None:
    result, _ = _run(G8, {**G8_SPEC, "II.U.1-drivers": Verdict("unknown")})
    drivers = _results(_keytruda(result))["II.U.1-drivers"]
    assert (drivers.status, drivers.verification_note) == ("unknown", EGFR_NOTE)


# ---- AC4: routing and confidence -----------------------------------------------------------


def test_ac4_g8_still_needs_human_review() -> None:
    result, _ = _run(G8, G8_SPEC)
    assert _keytruda(result).outcome == "NEEDS_HUMAN_REVIEW"
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_ac4_confidence_is_scored_on_the_results_after_the_change() -> None:
    result, h = _run(G8, G8_SPEC)
    keytruda = _keytruda(result)
    main = [r for r in keytruda.results if keytruda.kinds[r.criterion_id] != "exclusion"]
    expected = score_confidence(
        ConfidenceInputs(results=main, conflicting_evidence=True, model_self_rating="high"),
        h.deps().settings.confidence,
    )
    assert keytruda.confidence == expected
    assert "1 criterion result(s) not resolved" in keytruda.confidence.reasons


# ---- AC5: plain words, no Observation IDs on screen ----------------------------------------


def test_ac5_drug_note_is_plain_and_names_the_biomarker() -> None:
    result, _ = _run(G8, G8_SPEC)
    keytruda = _keytruda(result)
    assert PLAIN_EGFR in keytruda.notes
    assert not any(n.startswith("conflicting EGFR results:") for n in keytruda.notes)


def test_ac5_edge_drug_card_and_case_header_show_no_observation_ids() -> None:
    result, _ = _run(G8, G8_SPEC)
    keytruda = _keytruda(result)
    assert f"Keytruda: {PLAIN_EGFR}" in result.reasons
    for text in [*keytruda.notes, *result.reasons]:
        assert "Observation/" not in text, text
        assert patient(G8) not in text, text


def test_ac5_observation_references_stay_in_the_audit_trail() -> None:
    result, h = _run(G8, G8_SPEC)
    audit = repr(h.recorder.steps) + "\n".join(t.reason or "" for t in result.transitions)
    tissue, liquid = _g8_refs()
    assert tissue in audit
    assert liquid in audit  # the model never cited this one: only the conflict record names it


def _conflict_logs(logs: Sequence[MutableMapping[str, Any]]) -> list[MutableMapping[str, Any]]:
    return [e for e in logs if e.get("event") == "conflicting_results"]


def test_ac5_conflicting_results_warning_logs_case_id_and_marker_without_resource_ids() -> None:
    with capture_logs() as logs:
        _run(G8, G8_SPEC)
    (entry,) = _conflict_logs(logs)
    assert entry["log_level"] == "warning"
    assert entry["case_id"] == CASE_ID
    assert "EGFR" in entry.values()
    for value in entry.values():
        assert "Observation/" not in str(value)
        assert patient(G8) not in str(value)


def test_ac5_no_conflict_no_warning_line() -> None:
    with capture_logs() as logs:
        _run("demo-1", DEMO1_MET)
    assert _conflict_logs(logs) == []


# ---- AC3 / edge cases on changed copies of synthetic charts --------------------------------


def test_edge_no_conflict_demo1_results_unchanged() -> None:
    result, _ = _run("demo-1", DEMO1_MET)
    keytruda = _keytruda(result)
    assert {cid: r.status for cid, r in _results(keytruda).items()} == {
        "II.U.1-stage": "met",
        "II.U.1-drivers": "met",
        "II.U.1.c": "met",
        "I.B": "not_met",
    }
    assert keytruda.outcome == "READY_FOR_REVIEW"
    assert not any("disagree" in n for n in keytruda.notes)


def test_edge_mixed_single_result_counts_as_a_conflict(tmp_path: Path) -> None:
    def mixed(bundle: FhirBundle) -> None:
        _observation(bundle, "-egfr")["valueCodeableConcept"]["text"] = (
            "EGFR exon 19 deletion detected; T790M not detected"
        )

    chart = _changed_chart(tmp_path, "demo-1", mixed)
    result, _ = _run("demo-1", DEMO1_MET, chart=chart)
    keytruda = _keytruda(result)
    drivers = _results(keytruda)["II.U.1-drivers"]
    assert (drivers.status, drivers.verified) == ("unknown", False)
    assert drivers.verification_note == EGFR_NOTE
    assert _results(keytruda)["II.U.1-stage"].status == "met"
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert PLAIN_EGFR in keytruda.notes


def test_ac1_edge_group_rule_where_only_mmr_conflicts_is_unknown(tmp_path: Path) -> None:
    # II.H needs "biomarker:MSI|biomarker:MMR|biomarker:POLE"; only MMR results disagree.
    template = _template()

    def mmr_conflict(bundle: FhirBundle) -> None:
        _add_biomarker(bundle, template, "mmr-ihc", "MMR", "MMR protein loss detected (MLH1/PMS2)")
        _add_biomarker(
            bundle, template, "mmr-ngs", "MMR", "mismatch repair deficiency not detected"
        )

    chart = _changed_chart(tmp_path, "demo-2", mmr_conflict)
    result, _ = _run("demo-2", DEMO2_SPEC, chart=chart, extra={"doc_request": [DRAFT]})
    keytruda = _keytruda(result)
    rule = _results(keytruda)["II.H"]
    assert (rule.status, rule.verified) == ("unknown", False)
    assert rule.verification_note == "conflicting MMR results in the chart"
    assert _results(keytruda)["I.B"].status == "not_met"
    assert keytruda.outcome == "NEEDS_HUMAN_REVIEW"
    assert "the chart has results for MMR that disagree" in keytruda.notes


def test_ac3_conflict_in_a_biomarker_no_rule_uses_changes_nothing(tmp_path: Path) -> None:
    template = _template()

    def egfr_conflict(bundle: FhirBundle) -> None:
        _add_biomarker(bundle, template, "egfr-a", "EGFR", "EGFR mutation not detected")
        _add_biomarker(bundle, template, "egfr-b", "EGFR", "EGFR exon 19 deletion detected")

    chart = _changed_chart(tmp_path, "demo-2", egfr_conflict)
    result, _ = _run("demo-2", DEMO2_SPEC, chart=chart, extra={"doc_request": [DRAFT]})
    keytruda = _keytruda(result)
    assert {cid: r.status for cid, r in _results(keytruda).items()} == {
        "II.H": "missing_evidence",
        "I.B": "not_met",
    }
    assert keytruda.outcome == "NEEDS_DOCS"
    assert not any("disagree" in n or "conflicting" in n for n in keytruda.notes)


def test_edge_saved_results_are_the_forced_unknown() -> None:
    # What the workflow hands to persistence (CaseRunResult.drugs) carries the forced Unknown;
    # the DB round trip is covered in tests/integration/test_conflict_unknown_db.py.
    result, h = _run(G8, G8_SPEC)
    drivers = _results(_keytruda(result))["II.U.1-drivers"]
    assert drivers.status == "unknown"
    model_step = next(s for s in h.recorder.steps if s.node == "evaluate_criteria")
    claimed = {r["criterion_id"]: r["status"] for r in model_step.output["results"]}
    assert claimed["II.U.1-drivers"] == "met"  # the model's own claim stays in its audit step
