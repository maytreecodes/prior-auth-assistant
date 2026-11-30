from datetime import date
from pathlib import Path

import pytest

from app.adapters.pa_requirements import FilePaRequirements
from app.domain.pa_requirements import (
    InvalidCode,
    InvalidPaList,
    PaDecision,
    PaListNotActive,
    PaRequirementList,
    UnsupportedPlan,
    codes_missing_from_quotes,
    decide,
)

TODAY = date(2026, 11, 29)
REPO_LISTS = FilePaRequirements()


def _aetna() -> PaRequirementList:
    return REPO_LISTS.for_plan("aetna-commercial")


def _uhc() -> PaRequirementList:
    return REPO_LISTS.for_plan("uhc-commercial")


def _d(pa_list: PaRequirementList, code: str, on: date = TODAY) -> PaDecision:
    return decide(pa_list, code, on=on)


@pytest.mark.parametrize(
    "code", ["J9271", "J9277", "J9035", "Q5107", "Q5118", "Q5126", "Q5129", "Q5160"]
)
def test_aetna_targets_need_pa_with_a_citation(code: str) -> None:
    d = _d(_aetna(), code)
    assert d.required is True
    assert d.basis == "listed"
    assert code in d.citation.quote
    assert d.citation.document_id == "aetna-precert-list"
    assert d.citation.page is not None
    assert d.confidence == "high"
    assert d.as_of == TODAY


@pytest.mark.parametrize("code", ["J9045", "J9305", "J9263", "J9190", "J0640", "J9060", "J9206"])
def test_aetna_generic_backbone_needs_no_pa(code: str) -> None:
    d = _d(_aetna(), code)
    assert d.required is False
    assert d.basis == "not_listed"
    assert d.citation.note == "Not on the Aetna precertification list (updated December 1, 2026)"
    # the list itself warns that newly approved drugs "may require precertification review"
    assert d.confidence == "medium"


def test_aetna_branded_pemetrexed_needs_pa_golden_g15() -> None:
    d = _d(_aetna(), "J9304")
    assert d.required is True
    assert "commercial members effective July 1, 2026" in d.citation.quote


def test_effective_dates_are_respected() -> None:
    # Pemfexy (commercial) from 2026-07-01; Jobevne from 2026-10-01.
    assert _d(_aetna(), "J9304", on=date(2026, 6, 30)).required is False
    assert _d(_aetna(), "J9304", on=date(2026, 7, 1)).required is True
    assert _d(_aetna(), "Q5160", on=date(2026, 9, 30)).required is False
    assert _d(_aetna(), "Q5160", on=date(2026, 10, 1)).required is True


def test_aetna_is_per_drug_and_uhc_bundles_the_regimen() -> None:
    assert _d(_aetna(), "J9271").bundle == "per_drug"
    assert _d(_uhc(), "J9271").bundle == "regimen"


@pytest.mark.parametrize(
    "code", ["J9000", "J9999", "J9035", "J9045", "J9263", "J9190", "J9206", "J9271"]
)
def test_uhc_every_j9_code_needs_pa(code: str) -> None:
    d = _d(_uhc(), code)
    assert (d.required, d.basis, d.confidence) == (True, "range", "high")
    assert d.citation.quote == "Injectable chemotherapy drugs (J9000-J9999)"


def test_uhc_q_codes_need_pa_but_the_reading_is_medium_confidence() -> None:
    d = _d(_uhc(), "Q5107")
    assert (d.required, d.basis, d.confidence) == (True, "prefix", "medium")
    assert d.interpretation


@pytest.mark.parametrize("code", ["J0640", "J0641", "J0642", "J0897", "J1299", "J3263"])
def test_uhc_named_codes_need_pa(code: str) -> None:
    d = _d(_uhc(), code)
    assert (d.required, d.basis, d.confidence) == (True, "listed", "high")
    assert code in d.citation.quote


@pytest.mark.parametrize("code", ["J3490", "J3590"])
def test_uhc_miscellaneous_codes_need_pa(code: str) -> None:
    d = _d(_uhc(), code)
    assert (d.required, d.confidence) == (True, "medium")
    assert "miscellaneous" in d.citation.quote


@pytest.mark.parametrize("code", ["J8999", "J1100"])
def test_uhc_codes_outside_the_rules_need_no_pa(code: str) -> None:
    assert (_d(_uhc(), code).required, _d(_uhc(), code).basis) == (False, "not_listed")


@pytest.mark.parametrize("code", ["J9271", "J9035", "Q5107", "J9045"])
def test_traditional_medicare_needs_no_pa_and_is_a_medium_confidence_absence(code: str) -> None:
    d = _d(REPO_LISTS.for_plan("medicare-traditional"), code)
    assert (d.required, d.basis, d.confidence) == (False, "not_listed", "medium")
    assert d.citation.document_id == "cms-ffs-pa-initiatives"
    assert "Hospital Outpatient Department" in d.citation.quote  # the program list itself


@pytest.mark.parametrize("code", [" j9271 ", "j9271"])
def test_codes_are_normalised(code: str) -> None:
    assert _d(_aetna(), code).hcpcs == "J9271"


@pytest.mark.parametrize("code", ["", "J92", "J92711", "X9271", "9271"])
def test_malformed_codes_are_rejected(code: str) -> None:
    with pytest.raises(InvalidCode):
        _d(_aetna(), code)


def test_unsupported_plan_golden_g9() -> None:
    with pytest.raises(UnsupportedPlan):
        REPO_LISTS.for_plan("cigna-commercial")


def test_a_list_the_sync_did_not_approve_is_refused_at_runtime() -> None:
    lists = FilePaRequirements(active_plans={"aetna-commercial"})
    assert lists.for_plan("aetna-commercial").plan == "aetna-commercial"
    with pytest.raises(PaListNotActive):
        lists.for_plan("uhc-commercial")


LIST_TEMPLATE = """
plan: x
document: d
bundle: per_drug
rules: [{rules}]
default: {{required: false, confidence: high, section: s, quote: "default quote text", note: n}}
"""


def _write(tmp_path: Path, rules: str) -> FilePaRequirements:
    (tmp_path / "x.yaml").write_text(LIST_TEMPLATE.format(rules=rules), encoding="utf-8")
    return FilePaRequirements(tmp_path)


def test_explicit_code_rule_wins_over_a_range(tmp_path: Path) -> None:
    lists = _write(
        tmp_path,
        '{code_range: [J9000, J9999], required: true, section: s, quote: "J9000-J9999"},'
        '{codes: [J9045], required: false, section: s, quote: "J9045 is exempt"}',
    )
    assert _d(lists.for_plan("x"), "J9045").required is False
    assert _d(lists.for_plan("x"), "J9046").required is True


@pytest.mark.parametrize(
    "rule",
    [
        "{required: true, section: s, quote: q}",  # no matcher
        "{codes: [J9045], code_prefix: Q, required: true, section: s, quote: q}",  # two
        "{code_range: [J9999, J9000], required: true, section: s, quote: q}",  # reversed
        "{codes: [J904], required: true, section: s, quote: q}",  # malformed code
        # an interpretation (our reading, not the payer's words) can't claim high confidence
        "{code_prefix: Q, required: true, confidence: high, interpretation: i, section: s, quote: q}",
    ],
)
def test_invalid_rules_are_rejected(tmp_path: Path, rule: str) -> None:
    with pytest.raises(InvalidPaList):
        _write(tmp_path, rule).for_plan("x")


def test_codes_must_appear_in_their_own_quote(tmp_path: Path) -> None:
    lists = _write(
        tmp_path,
        '{codes: [J9045], required: true, section: s, quote: "Keytruda (pembrolizumab, J9271)"},'
        '{code_range: [J9000, J9999], required: true, section: s, quote: "J9000-J9999"},'
        "{code_prefix: Q, required: true, confidence: medium, interpretation: i,"
        ' section: s, quote: "drugs that have a Q code"}',
    )
    assert codes_missing_from_quotes(lists.for_plan("x")) == ["J9045"]


def test_repo_lists_name_their_codes_in_their_quotes() -> None:
    for plan in ("aetna-commercial", "uhc-commercial", "medicare-traditional"):
        assert codes_missing_from_quotes(REPO_LISTS.for_plan(plan)) == []


def test_every_catalog_plan_has_a_pa_list() -> None:
    from app.registry.catalog import load_catalog

    for plan in load_catalog().plans:
        assert REPO_LISTS.for_plan(plan.id).plan == plan.id
