"""Drift detection (PRD FR-14, design §7 "Drift"): deterministic, no LLM."""

import pytest

from app.adapters.pa_requirements import FilePaRequirements
from app.domain.drift import compare_regimens, drift_reason_code
from app.registry.catalog import load_catalog

UHC = FilePaRequirements().for_plan("uhc-commercial")
AETNA = FilePaRequirements().for_plan("aetna-commercial")
FOLFOX_MVASI = ["J9263", "J0640", "J9190", "Q5107"]
FOLFIRI_MVASI = ["J9206", "J0640", "J9190", "Q5107"]
MOLECULES = load_catalog().molecule_by_code()
UHC_RANGE_QUOTE = "Injectable chemotherapy drugs (J9000-J9999)"
UHC_Q_CODE_QUOTE = "Injectable chemotherapy drugs that have a Q code"
UHC_NEW_DRUG_QUOTE = "Adding a new injectable chemotherapy drug"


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


# ---- product-code change (same molecule) vs a new drug


def test_catalog_maps_every_product_code_to_its_molecule() -> None:
    assert MOLECULES["J9271"] == "pembrolizumab"
    assert MOLECULES["J9277"] == "pembrolizumab"  # Keytruda Qlex: its own drug, same molecule
    assert MOLECULES["J9035"] == MOLECULES["Q5107"] == "bevacizumab"
    assert MOLECULES["J9263"] == "oxaliplatin"  # no molecule set → the drug id
    assert MOLECULES["J9206"] != MOLECULES["J9263"]


def test_uhc_keytruda_to_qlex_is_a_product_change_citing_the_code_rule() -> None:
    result = compare_regimens(["J9271"], ["J9277"], UHC, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.product_changes == (("J9271", "J9277"),)
    assert "product code changed" in result.reason
    assert "J9277 replaces J9271" in result.reason
    assert result.citation is not None
    assert result.citation.quote == UHC_RANGE_QUOTE  # the J9000-J9999 rule for the new code
    assert UHC_NEW_DRUG_QUOTE not in result.citation.quote


def test_aetna_keytruda_to_qlex_is_a_product_change_citing_the_pd1_row_g6() -> None:
    old, new = ["J9045", "J9305", "J9271"], ["J9045", "J9305", "J9277"]
    result = compare_regimens(old, new, AETNA, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.product_changes == (("J9271", "J9277"),)
    assert "J9277 replaces J9271" in result.reason
    assert result.citation is not None
    assert "PD1/PDL1 drugs" in result.citation.quote
    assert "J9277" in result.citation.quote


def test_uhc_avastin_to_mvasi_is_a_product_change_citing_the_q_code_rule() -> None:
    old = ["J9263", "J0640", "J9190", "J9035"]
    result = compare_regimens(old, FOLFOX_MVASI, UHC, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.product_changes == (("J9035", "Q5107"),)
    assert "Q5107 replaces J9035" in result.reason
    assert result.citation is not None and result.citation.quote == UHC_Q_CODE_QUOTE


def test_uhc_new_drug_cites_the_drift_rule_and_lists_the_stopped_drug_demo_5() -> None:
    result = compare_regimens(FOLFOX_MVASI, FOLFIRI_MVASI, UHC, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.product_changes == ()
    assert "J9206 needs PA and is not covered by the existing approval" in result.reason
    assert "stopped J9263" in result.reason
    assert "replaces" not in result.reason  # oxaliplatin → irinotecan is not a product change
    assert result.citation is not None
    assert UHC_NEW_DRUG_QUOTE in result.citation.quote
    assert result.citation.document_id == "uhc-injectable-chemo-pa"


def test_a_new_drug_and_a_product_change_together_cite_the_new_drug_rule() -> None:
    old = ["J9263", "J0640", "J9190", "J9035"]  # FOLFOX + Avastin
    result = compare_regimens(old, FOLFIRI_MVASI, UHC, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.product_changes == (("J9035", "Q5107"),)
    assert "J9206 needs PA and is not covered by the existing approval" in result.reason
    assert "stopped J9263" in result.reason
    assert "replaces J9263" not in result.reason
    assert result.citation is not None and UHC_NEW_DRUG_QUOTE in result.citation.quote


def test_without_a_molecule_map_every_added_code_is_a_new_drug() -> None:
    result = compare_regimens(["J9271"], ["J9277"], UHC)
    assert result.drift is True
    assert result.product_changes == ()
    assert result.citation is not None and UHC_NEW_DRUG_QUOTE in result.citation.quote


def test_product_swap_plus_a_new_drug_that_needs_no_pa_logs_product_code_change() -> None:
    # Task 33 review: an added code that needs no PA (carboplatin on Aetna) isn't a "new drug".
    old, new = ["J9305", "J9271"], ["J9045", "J9305", "J9277"]
    result = compare_regimens(old, new, AETNA, molecule_of=MOLECULES)
    assert result.drift is True
    assert result.new_drugs == ()
    assert drift_reason_code(result, plan_changed=False) == "product_code_change"
