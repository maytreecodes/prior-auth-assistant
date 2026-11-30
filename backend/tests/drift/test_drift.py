"""Drift detection (PRD FR-14, design §7 "Drift"): deterministic, no LLM."""

import pytest

from app.adapters.pa_requirements import FilePaRequirements
from app.domain.drift import compare_regimens

UHC = FilePaRequirements().for_plan("uhc-commercial")
AETNA = FilePaRequirements().for_plan("aetna-commercial")
FOLFOX_MVASI = ["J9263", "J0640", "J9190", "Q5107"]
FOLFIRI_MVASI = ["J9206", "J0640", "J9190", "Q5107"]


def test_uhc_drug_added_is_drift_and_cites_the_new_authorization_rule_demo_5() -> None:
    result = compare_regimens(FOLFOX_MVASI, FOLFIRI_MVASI, UHC)
    assert result.drift is True
    assert result.added == ("J9206",)
    assert result.removed == ("J9263",)
    assert result.citation is not None
    assert "will require new authorization" in result.citation.quote
    assert result.citation.document_id == "uhc-injectable-chemo-pa"


def test_aetna_product_code_change_is_drift_g6() -> None:
    result = compare_regimens(["J9045", "J9305", "J9271"], ["J9045", "J9305", "J9277"], AETNA)
    assert result.drift is True
    assert result.added == ("J9277",)
    assert "not covered by the existing approval" in result.reason


def test_same_regimen_is_not_drift() -> None:
    assert compare_regimens(FOLFOX_MVASI, list(reversed(FOLFOX_MVASI)), UHC).drift is False


def test_a_drug_removed_only_is_not_drift() -> None:
    # Proposal: stopping a drug doesn't need a new authorization (flagged for Maitri).
    result = compare_regimens(FOLFOX_MVASI, ["J0640", "J9190", "Q5107"], UHC)
    assert result.drift is False
    assert result.removed == ("J9263",)


def test_aetna_adding_a_drug_that_needs_no_pa_is_not_drift() -> None:
    # Aetna authorizes per drug; generic oxaliplatin isn't on its precert list.
    result = compare_regimens(["J9271"], ["J9271", "J9263"], AETNA)
    assert result.drift is False


def test_codes_are_normalised_and_bad_codes_rejected() -> None:
    assert compare_regimens(["j9271"], [" J9271 "], AETNA).drift is False
    with pytest.raises(ValueError):
        compare_regimens(["J9271"], ["NOPE"], AETNA)
