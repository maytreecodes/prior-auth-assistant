"""Task 19 AC4: the speed cascade's risk rules, a pure function. Code, not AI, decides which fast
answers are re-checked with thinking on. Synthetic FHIR bundles only."""

from typing import Any

import pytest

from app.adapters.chart.mock import MockChart
from app.domain.cascade import RiskInput, risky
from tests.workflow.conftest import patient

PRIOR_EXCLUSION = (("prior_therapy",), ("disease_progression",))  # aetna I.B
MSI_GROUP = (("diagnosis",), ("regimen",), ("biomarker:MSI", "biomarker:MMR", "biomarker:POLE"))
DRIVER_GROUPS = (
    ("biomarker:EGFR",),
    ("biomarker:ALK",),
    ("biomarker:RET",),
    ("biomarker:ROS1",),
)
PLAIN = (("diagnosis",), ("stage",))


def _bundle(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [{"resource": r} for r in resources],
    }


MED_STATEMENT = {
    "resourceType": "MedicationStatement",
    "id": "syn-ms-1",
    "status": "completed",
    "medicationCodeableConcept": {"text": "synthetic prior drug"},
}
CONDITION = {"resourceType": "Condition", "id": "syn-dx-1", "code": {"text": "synthetic diagnosis"}}


def _obs(code: str) -> dict[str, Any]:
    return {
        "resourceType": "Observation",
        "id": f"syn-obs-{code.lower()}",
        "status": "final",
        "code": {"coding": [{"system": "http://example.test/biomarker", "code": code}]},
        "valueCodeableConcept": {"text": f"{code} result"},
    }


def _note_mentioning(marker: str) -> dict[str, Any]:
    return {
        "resourceType": "DocumentReference",
        "id": "syn-note-1",
        "code": {"coding": [{"code": marker}]},
        "content": [{"attachment": {"data": ""}}],
    }


EMPTY = _bundle()
WITH_MS = _bundle(CONDITION, MED_STATEMENT)
NO_MS = _bundle(CONDITION)


def _exclusion(
    status: str = "not_met", groups: tuple[tuple[str, ...], ...] = PRIOR_EXCLUSION, **kw: Any
) -> RiskInput:
    return RiskInput(
        criterion_id="I.B", kind="exclusion", status=status, evidence_groups=groups, **kw
    )


def _criterion(
    cid: str, status: str, groups: tuple[tuple[str, ...], ...] = PLAIN, **kw: Any
) -> RiskInput:
    return RiskInput(
        criterion_id=cid, kind="criterion", status=status, evidence_groups=groups, **kw
    )


# ---- Rule A: an exclusion cleared although the chart holds related history


def test_ac4_rule_a_fires_for_a_cleared_prior_therapy_exclusion_with_a_med_statement() -> None:
    assert risky([_exclusion()], WITH_MS, fast_self_rating="high") == {"I.B": "A"}


def test_ac4_rule_a_does_not_fire_without_a_medication_statement() -> None:
    assert risky([_exclusion()], NO_MS, fast_self_rating="high") == {}


def test_ac4_rule_a_does_not_fire_on_an_empty_chart() -> None:
    assert risky([_exclusion()], EMPTY, fast_self_rating="high") == {}


def test_ac4_rule_a_is_only_for_exclusions_not_for_a_criterion() -> None:
    item = _criterion("II.X-prior", "not_met", PRIOR_EXCLUSION)
    assert risky([item], WITH_MS, fast_self_rating="high") == {}


def test_ac4_rule_a_does_not_fire_for_an_exclusion_without_prior_therapy() -> None:
    item = _exclusion(groups=(("toxicity",), ("disease_progression",)))
    assert risky([item], WITH_MS, fast_self_rating="high") == {}


def test_ac4_rule_a_fires_when_prior_therapy_is_one_alternative_of_a_group() -> None:
    item = _exclusion(groups=(("toxicity", "prior_therapy"),))
    assert risky([item], WITH_MS, fast_self_rating="high") == {"I.B": "A"}


def test_ac4_rule_a_does_not_fire_when_the_exclusion_applies() -> None:
    # An exclusion result "met" means it applies: not cleared, and a verified met is never re-checked.
    assert risky([_exclusion(status="met")], WITH_MS, fast_self_rating="high") == {}


def test_ac4_rule_a_on_the_g12_chart() -> None:
    bundle = MockChart().get(patient("g12-prior-pd1-progression"))
    assert risky([_exclusion()], bundle, fast_self_rating="high") == {"I.B": "A"}


def test_ac4_rule_a_not_on_the_demo_1_chart_which_has_no_prior_therapy() -> None:
    bundle = MockChart().get(patient("demo-1"))
    assert risky([_exclusion()], bundle, fast_self_rating="high") == {}


# ---- Rule B: "not met" while the needed test result is missing from the chart


def test_ac4_rule_b_fires_when_no_observation_holds_any_marker_of_the_group() -> None:
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], NO_MS, fast_self_rating="high") == {"II.H": "B"}


@pytest.mark.parametrize("marker", ["MSI", "MMR", "POLE"])
def test_ac4_rule_b_does_not_fire_when_an_observation_holds_a_marker_of_the_group(
    marker: str,
) -> None:
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], _bundle(CONDITION, _obs(marker)), fast_self_rating="high") == {}


def test_ac4_rule_b_ignores_markers_outside_the_group() -> None:
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], _bundle(_obs("EGFR"), _obs("PD-L1")), fast_self_rating="high") == {
        "II.H": "B"
    }


def test_ac4_rule_b_counts_only_observations_not_other_resources_with_the_code() -> None:
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], _bundle(_note_mentioning("MSI")), fast_self_rating="high") == {"II.H": "B"}


def test_ac4_rule_b_fires_when_one_of_several_biomarker_groups_has_no_result() -> None:
    item = _criterion("II.U.1-drivers", "not_met", DRIVER_GROUPS)
    bundle = _bundle(_obs("EGFR"), _obs("RET"), _obs("ROS1"))  # ALK missing
    assert risky([item], bundle, fast_self_rating="high") == {"II.U.1-drivers": "B"}


def test_ac4_rule_b_does_not_fire_when_every_biomarker_group_has_a_result() -> None:
    item = _criterion("II.U.1-drivers", "not_met", DRIVER_GROUPS)
    bundle = _bundle(_obs("EGFR"), _obs("ALK"), _obs("RET"), _obs("ROS1"))
    assert risky([item], bundle, fast_self_rating="high") == {}


def test_ac4_rule_b_does_not_fire_for_a_not_met_without_a_biomarker_group() -> None:
    assert risky([_criterion("II.U.1-stage", "not_met")], EMPTY, fast_self_rating="high") == {}


def test_ac4_rule_b_does_not_fire_for_missing_evidence() -> None:
    item = _criterion("II.H", "missing_evidence", MSI_GROUP)
    assert risky([item], EMPTY, fast_self_rating="high") == {}


def test_ac4_rule_b_is_for_criteria_not_exclusions() -> None:
    item = RiskInput("EX-1", "exclusion", "not_met", MSI_GROUP)
    assert risky([item], EMPTY, fast_self_rating="high") == {}


def test_ac4_rule_b_on_the_g02_chart_where_the_msi_result_is_at_the_outside_lab() -> None:
    bundle = MockChart().get(patient("demo-2"))
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], bundle, fast_self_rating="high") == {"II.H": "B"}


# ---- Rule C: unsure


@pytest.mark.parametrize("rating", ["high", "medium", None])
def test_ac4_rule_c_fires_for_an_unknown_whatever_the_rating(rating: Any) -> None:
    items = [_criterion("II.U.1-stage", "unknown"), _exclusion(status="unknown")]
    assert risky(items, NO_MS, fast_self_rating=rating) == {"II.U.1-stage": "C", "I.B": "C"}


def test_ac4_rule_c_low_self_rating_rechecks_every_criterion_not_on_the_never_list() -> None:
    items = [
        _criterion("II.U.1-stage", "not_met"),
        _criterion("II.U.1.c", "missing_evidence"),
        _criterion("II.Q", "unknown"),
        _exclusion(),  # cleared, but no MedicationStatement → not A
    ]
    assert risky(items, NO_MS, fast_self_rating="low") == {
        "II.U.1-stage": "C",
        "II.U.1.c": "C",
        "II.Q": "C",
        "I.B": "C",
    }


@pytest.mark.parametrize("rating", ["high", "medium", None])
def test_ac4_rule_c_does_not_fire_for_resolved_answers_without_a_low_rating(rating: Any) -> None:
    items = [
        _criterion("II.U.1-stage", "not_met"),
        _criterion("II.U.1.c", "missing_evidence"),
        _exclusion(),
    ]
    assert risky(items, NO_MS, fast_self_rating=rating) == {}


# ---- the never-list


@pytest.mark.parametrize("status", ["met", "met_fda_stand_in"])
@pytest.mark.parametrize("rating", ["high", "low"])
def test_ac4_never_a_verified_met_even_with_a_low_self_rating(status: str, rating: Any) -> None:
    items = [_criterion("II.U.1-stage", status), _criterion("DSC-crc", status, MSI_GROUP)]
    assert risky(items, EMPTY, fast_self_rating=rating) == {}


@pytest.mark.parametrize("rating", ["high", "low"])
def test_ac4_never_a_criterion_whose_text_is_not_in_the_policy_chunks(rating: Any) -> None:
    items = [
        _criterion("II.U.1-stage", "unknown", in_policy_chunks=False),
        _criterion("II.H", "not_met", MSI_GROUP, in_policy_chunks=False),
        _exclusion(in_policy_chunks=False),
    ]
    assert risky(items, WITH_MS, fast_self_rating=rating) == {}


@pytest.mark.parametrize("rating", ["high", "low"])
def test_ac4_never_an_unknown_caused_by_a_policy_exception(rating: Any) -> None:
    item = _criterion("II.U.1-drivers", "unknown", DRIVER_GROUPS, exception_reported=True)
    assert risky([item], EMPTY, fast_self_rating=rating) == {}


def test_ac4_a_preferred_product_answer_judged_by_the_model_may_be_rechecked() -> None:
    # Only results *decided by rule* are on the never-list; those never reach `risky` (see the
    # workflow tests). A product rule the model judged is treated like any other answer.
    item = RiskInput("CPS-zirabev", "product", "unknown", (("product",),))
    assert risky([item], EMPTY, fast_self_rating="high") == {"CPS-zirabev": "C"}


# ---- precedence, order, empty input


def test_ac4_rule_a_wins_over_rule_c_when_both_fit() -> None:
    assert risky([_exclusion()], WITH_MS, fast_self_rating="low") == {"I.B": "A"}


def test_ac4_rule_b_wins_over_rule_c_when_both_fit() -> None:
    item = _criterion("II.H", "not_met", MSI_GROUP)
    assert risky([item], EMPTY, fast_self_rating="low") == {"II.H": "B"}


def test_ac4_results_keep_the_input_order() -> None:
    items = [
        _criterion("Z-last", "unknown"),
        _criterion("A-first", "unknown"),
        _exclusion(),
        _criterion("M-mid", "not_met", MSI_GROUP),
    ]
    out = risky(items, WITH_MS, fast_self_rating="high")
    assert list(out) == ["Z-last", "A-first", "I.B", "M-mid"]
    assert list(out.values()) == ["C", "C", "A", "B"]


def test_ac4_nothing_risky_gives_an_empty_mapping() -> None:
    items = [_criterion("II.U.1-stage", "met"), _exclusion()]
    assert risky(items, NO_MS, fast_self_rating="high") == {}


def test_ac4_no_inputs_gives_an_empty_mapping() -> None:
    assert risky([], WITH_MS, fast_self_rating="low") == {}


def test_ac4_risk_input_defaults_and_is_frozen() -> None:
    item = RiskInput("I.B", "exclusion", "not_met", PRIOR_EXCLUSION)
    assert item.in_policy_chunks is True
    assert item.exception_reported is False
    with pytest.raises(AttributeError):
        item.status = "met"  # type: ignore[misc]
