"""Task 34 AC1: business rules that lived in `app/workflow/` are pure functions in `app/domain/`.

Each rule gets a direct unit test where it now lives. The rules behave exactly as they did in the
workflow (no behaviour change); the workflow tests that cover them end to end stay as they are.
No LLM, no database. Synthetic values only.
"""

from dataclasses import FrozenInstanceError, replace

import pytest

from app.config import Thresholds, load_settings
from app.domain.care_team import ALTERNATIVES, alternatives
from app.domain.citations import not_in_policy_chunks
from app.domain.confidence import Confidence, DrugScore, case_confidence
from app.domain.drift import DriftResult, plan_drift
from app.domain.results import (
    NO_RESULT_NOTE,
    PARSE_FAILURE_NOTE,
    UNREACHABLE_NOTE,
    ChartCitation,
    PolicyCitation,
    VerifiedResult,
    adjust_stand_in,
    missing_answer_note,
)
from app.domain.routing import (
    BUNDLED_NOTE,
    NO_CRITERIA_NOTE,
    NOT_CHECKED_NOTE,
    UNSUPPORTED_NOTE,
    non_target_outcome,
    unsupported_order_outcome,
)

T = load_settings(env={}).confidence  # the committed thresholds from config/settings.yaml
CAUTION = "Synthetic reviewer caution for this rule."
POLICY = PolicyCitation(
    quote="Synthetic policy quote",
    document_id="synthetic-policy",
    section="Section 1",
    page=3,
    chunk_ids=("synthetic-policy#chunk-0",),
)
CHART = (ChartCitation("Condition/synthetic-dx", "code.text", "Synthetic diagnosis"),)


def _v(status: str, note: str = "verified", reasons: str = "scripted") -> VerifiedResult:
    return VerifiedResult(
        criterion_id="DSC-crc",
        status=status,  # type: ignore[arg-type]
        verified=status != "unknown",
        structured_evidence=True,
        policy=POLICY,
        charts=CHART,
        reasons=reasons,
        verification_note=note,
        caution=CAUTION,
    )


# ---- the FDA stand-in adjustment (was `_adjust_stand_in`, workflow/evaluate.py) -------------


def test_ac1_stand_in_met_becomes_met_fda_stand_in_and_keeps_everything_else() -> None:
    before = _v("met")
    after = adjust_stand_in(before)
    assert after.status == "met_fda_stand_in"
    assert replace(after, status="met") == before


def test_ac1_stand_in_unknown_is_returned_unchanged() -> None:
    before = _v("unknown", note="model reported unknown")
    assert adjust_stand_in(before) == before


@pytest.mark.parametrize("status", ["not_met", "missing_evidence"])
def test_ac1_stand_in_anything_else_becomes_unknown_with_the_stand_in_note(status: str) -> None:
    before = _v(status)
    after = adjust_stand_in(before)
    assert after.status == "unknown"
    assert after.verification_note == "FDA label stand-in doesn't support it"
    # Everything else is kept, as before the move (reasons, citations, caution, flags).
    assert replace(after, status=status, verification_note="verified") == before


def test_ac1_stand_in_adjustment_never_changes_its_input() -> None:
    before = _v("met")
    adjust_stand_in(before)
    assert before.status == "met"
    with pytest.raises(FrozenInstanceError):
        before.status = "unknown"  # type: ignore[misc]


# ---- criterion text in no chunk → Unknown, keeping the model's reasons (was in `_verify_item`) -


def test_ac1_not_in_policy_chunks_is_unknown_with_the_document_named() -> None:
    result = not_in_policy_chunks("II.U.1-stage", "aetna-cpb-0890", CAUTION, "scripted met")
    assert result == VerifiedResult(
        criterion_id="II.U.1-stage",
        status="unknown",
        verified=False,
        structured_evidence=False,
        policy=None,
        charts=(),
        reasons="scripted met",
        verification_note="criterion text not found in the chunks of aetna-cpb-0890",
        caution=CAUTION,
    )


def test_edge_not_in_policy_chunks_without_a_model_answer_has_empty_reasons() -> None:
    result = not_in_policy_chunks("I.B", "fda-label-bevacizumab", None)
    assert result.reasons == ""
    assert result.caution is None
    assert result.status == "unknown"
    assert (
        result.verification_note
        == "criterion text not found in the chunks of fda-label-bevacizumab"
    )


# ---- the provider-failure label (was `_missing_note`, workflow/evaluate.py) ----------------


def test_ac1_missing_answer_note_constants_keep_their_wording() -> None:
    assert NO_RESULT_NOTE == "the model gave no result"
    assert PARSE_FAILURE_NOTE == "parse failure"
    assert UNREACHABLE_NOTE == "the model couldn't be reached"


@pytest.mark.parametrize("validation", [None, "ok", "ok_after_retry", "provider_error"])
def test_ac1_a_usable_answer_that_left_the_criterion_out_gave_no_result(
    validation: str | None,
) -> None:
    assert missing_answer_note(False, validation) == NO_RESULT_NOTE


@pytest.mark.parametrize("validation", ["provider_error", "provider_unavailable"])
def test_ac1_a_failed_call_the_model_couldnt_be_reached(validation: str) -> None:
    assert missing_answer_note(True, validation) == UNREACHABLE_NOTE


@pytest.mark.parametrize("validation", ["parse_failure", "prompt_refused", None, "error"])
def test_ac1_any_other_failed_call_is_a_parse_failure(validation: str | None) -> None:
    assert missing_answer_note(True, validation) == PARSE_FAILURE_NOTE


# ---- case confidence (was `_case_confidence`, workflow/graph.py) --------------------------


def _conf(level: str, score: float) -> Confidence:
    return Confidence(level=level, score=score, reasons=["synthetic"])  # type: ignore[arg-type]


def test_ac1_drug_score_is_a_frozen_value() -> None:
    score = DrugScore(confidence=None, human_review=False, pa_level="high")
    with pytest.raises(FrozenInstanceError):
        score.human_review = True  # type: ignore[misc]


def test_ac1_no_drugs_means_no_case_confidence() -> None:
    assert case_confidence([], T) == (None, None)


def test_edge_drugs_that_are_all_skipped_mean_no_case_confidence() -> None:
    skipped = DrugScore(confidence=None, human_review=False, pa_level=None)
    assert case_confidence([skipped, skipped], T) == (None, None)


def test_ac1_case_confidence_is_the_lowest_level_and_the_lowest_score() -> None:
    drugs = [
        DrugScore(confidence=_conf("high", 0.95), human_review=False, pa_level="high"),
        DrugScore(confidence=_conf("medium", 0.97), human_review=False, pa_level="high"),
        DrugScore(confidence=_conf("high", 0.81), human_review=False, pa_level="high"),
    ]
    assert case_confidence(drugs, T) == ("medium", 0.81)


def test_ac1_an_evaluated_drug_uses_its_own_confidence_even_in_human_review() -> None:
    drug = DrugScore(confidence=_conf("medium", 0.7), human_review=True, pa_level="high")
    assert case_confidence([drug], T) == ("medium", 0.7)


def test_ac1_a_drug_in_human_review_without_an_evaluation_counts_as_low_zero() -> None:
    drug = DrugScore(confidence=None, human_review=True, pa_level="high")
    assert case_confidence([drug], T) == ("low", 0.0)


@pytest.mark.parametrize(
    ("pa_level", "threshold"),
    [("high", "high"), ("medium", "medium"), ("low", "medium")],
)
def test_ac1_a_drug_decided_by_its_pa_answer_scores_at_its_levels_threshold(
    pa_level: str, threshold: str
) -> None:
    drug = DrugScore(confidence=None, human_review=False, pa_level=pa_level)  # type: ignore[arg-type]
    assert case_confidence([drug], T) == (pa_level, getattr(T, threshold))


def test_ac1_case_confidence_uses_the_thresholds_it_is_given() -> None:
    thresholds = Thresholds(high=0.9, medium=0.4)
    drugs = [
        DrugScore(confidence=None, human_review=False, pa_level="high"),
        DrugScore(confidence=None, human_review=False, pa_level="medium"),
    ]
    assert case_confidence(drugs, thresholds) == ("medium", 0.4)


def test_ac1_a_pa_only_drug_and_an_unevaluated_review_drug_give_low_zero() -> None:
    drugs = [
        DrugScore(confidence=None, human_review=False, pa_level="high"),
        DrugScore(confidence=None, human_review=True, pa_level=None),
    ]
    assert case_confidence(drugs, T) == ("low", 0.0)


# ---- PA needed but no criteria → review (was in the `evaluate_criteria` node) --------------


def test_ac1_non_target_notes_keep_their_wording() -> None:
    assert BUNDLED_NOTE == "part of the regimen request; decided with the target drug"
    assert NO_CRITERIA_NOTE == "PA is required but no reviewed criteria exist for this drug"


def test_ac1_non_target_drug_in_a_regimen_request_is_decided_with_the_target() -> None:
    assert non_target_outcome(True) == (None, BUNDLED_NOTE)


def test_ac1_non_target_drug_needing_pa_on_its_own_goes_to_human_review() -> None:
    assert non_target_outcome(False) == ("NEEDS_HUMAN_REVIEW", NO_CRITERIA_NOTE)


# ---- the unsupported-code outcome loop (was the `pa_answers_only` node) -------------------


def test_ac1_unsupported_notes_keep_their_wording_and_the_graph_still_uses_them() -> None:
    import app.workflow.graph as graph

    assert UNSUPPORTED_NOTE == "this drug isn't supported yet, so no PA answer or rules check"
    assert NOT_CHECKED_NOTE == "not checked: the order includes a drug that isn't supported"
    assert graph.UNSUPPORTED_NOTE == UNSUPPORTED_NOTE
    assert graph.NOT_CHECKED_NOTE == NOT_CHECKED_NOTE


def test_ac1_with_an_unsupported_code_a_drug_needing_pa_goes_to_review_not_checked() -> None:
    assert unsupported_order_outcome(True) == ("NEEDS_HUMAN_REVIEW", NOT_CHECKED_NOTE)


def test_ac1_with_an_unsupported_code_a_drug_not_needing_pa_needs_none_and_gets_no_note() -> None:
    assert unsupported_order_outcome(False) == ("NO_PA_REQUIRED", None)


# ---- plan changed → drift (was in workflow/drift_check.py) --------------------------------


def test_ac1_same_plan_is_not_plan_drift() -> None:
    assert plan_drift("uhc-commercial", "uhc-commercial", ["J9206", "Q5107"]) is None


def test_ac1_a_changed_plan_is_drift_with_the_new_codes_and_both_plans_named() -> None:
    result = plan_drift("aetna-commercial", "uhc-commercial", ["Q5107", "J9206", "J0640", "J9206"])
    assert result == DriftResult(
        True,
        ("J0640", "J9206", "Q5107"),  # sorted, once each, as the drift check stored them
        (),
        "the patient's plan changed from aetna-commercial to uhc-commercial since the approval",
        None,
    )


def test_edge_coverage_that_cant_be_read_is_a_plan_change() -> None:
    # The eligibility port refused the patient's coverage: no current plan.
    result = plan_drift("uhc-commercial", None, ["Q5107"])
    assert result is not None
    assert result.drift is True
    assert result.added == ("Q5107",)
    assert (
        result.reason == "the patient's plan changed from uhc-commercial to None since the approval"
    )
    assert result.citation is None


def test_edge_a_plan_change_with_an_empty_order_adds_no_codes() -> None:
    result = plan_drift("uhc-commercial", "aetna-commercial", [])
    assert result is not None
    assert (result.drift, result.added, result.removed) == (True, (), ())


# ---- which preferred products the care-team note names (was `alternatives`, drafts.py) ----

# HCPCS → product name in catalog order (the shape `Catalog.products_by_code()` returns).
PRODUCTS = {
    "J9035": "Avastin",
    "Q5107": "Mvasi",
    "Q5118": "Zirabev",
    "Q5126": "Alymsys",
}


def _r(criterion_id: str, status: str) -> VerifiedResult:
    return replace(_v(status), criterion_id=criterion_id)


def _named(products: str) -> str:
    return (
        f"Consider the insurer's preferred product, {products}, or request a peer-to-peer review"
        " with the insurer's medical director."
    )


def test_ac1_generic_alternatives_keep_their_wording() -> None:
    assert ALTERNATIVES == (
        "Consider the insurer's preferred product if one applies, or request a peer-to-peer "
        "review with the insurer's medical director."
    )


def test_ac1_an_unmet_product_rule_names_its_preferred_product_with_its_code() -> None:
    results = [_r("DSC-crc", "met"), _r("PPC-intolerance", "not_met")]
    text = alternatives(results, {"PPC-intolerance": ("Q5107",)}, PRODUCTS)
    assert text == _named("Mvasi (Q5107)")


def test_ac1_several_preferred_products_are_named_once_each_in_catalog_order() -> None:
    results = [_r("CPS-a", "not_met"), _r("CPS-b", "not_met")]
    preferred = {"CPS-a": ("Q5126", "Q5107"), "CPS-b": ("Q5107", "Q5118")}
    text = alternatives(results, preferred, PRODUCTS)
    assert text == _named("Mvasi (Q5107) or Zirabev (Q5118) or Alymsys (Q5126)")


def test_edge_a_code_the_catalog_doesnt_know_is_named_by_its_code_after_the_known_ones() -> None:
    results = [_r("CPS-a", "not_met")]
    preferred = {"CPS-a": ("Q9999", "Q5107", "Q9990")}
    text = alternatives(results, preferred, PRODUCTS)
    assert text == _named("Mvasi (Q5107) or Q9990 or Q9999")


@pytest.mark.parametrize("status", ["met", "missing_evidence", "unknown", "met_fda_stand_in"])
def test_ac1_only_a_not_met_product_rule_names_products(status: str) -> None:
    results = [_r("PPC-intolerance", status)]
    assert alternatives(results, {"PPC-intolerance": ("Q5107",)}, PRODUCTS) == ALTERNATIVES


def test_ac1_an_unmet_rule_that_names_no_preferred_product_gives_the_generic_text() -> None:
    results = [_r("II.U.1-stage", "not_met")]
    assert alternatives(results, {"PPC-intolerance": ("Q5107",)}, PRODUCTS) == ALTERNATIVES


def test_edge_no_results_give_the_generic_text() -> None:
    assert alternatives([], {}, PRODUCTS) == ALTERNATIVES


def test_edge_an_empty_catalog_names_every_code_sorted() -> None:
    results = [_r("CPS-a", "not_met")]
    text = alternatives(results, {"CPS-a": ("Q5126", "Q5107")}, {})
    assert text == _named("Q5107 or Q5126")
