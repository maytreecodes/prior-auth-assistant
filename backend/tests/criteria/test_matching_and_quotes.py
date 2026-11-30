import pytest
import yaml

from app.domain.criteria import (
    AmbiguousIndication,
    CaseFacts,
    CriteriaSet,
    NoMatchingIndication,
    quote_found,
    select_indication,
    unverified_quotes,
)
from tests.criteria.conftest import DOCUMENT_TEXT, VALID


@pytest.fixture
def criteria() -> CriteriaSet:
    return CriteriaSet.model_validate(yaml.safe_load(VALID))


def test_nsclc_nonsquamous_with_pemetrexed_and_carboplatin(criteria: CriteriaSet) -> None:
    facts = CaseFacts(
        cancer="nsclc",
        histology="nonsquamous",
        regimen={"pembrolizumab", "pemetrexed", "carboplatin"},
        target_drug="pembrolizumab",
    )
    assert select_indication(criteria, facts).id == "nsclc-nonsquamous-combo"


def test_cisplatin_satisfies_the_any_group(criteria: CriteriaSet) -> None:
    facts = CaseFacts(
        "nsclc", "nonsquamous", {"pembrolizumab", "pemetrexed", "cisplatin"}, "pembrolizumab"
    )
    assert select_indication(criteria, facts).id == "nsclc-nonsquamous-combo"


@pytest.mark.parametrize(
    "facts",
    [
        CaseFacts(
            "nsclc", "squamous", {"pembrolizumab", "pemetrexed", "carboplatin"}, "pembrolizumab"
        ),
        CaseFacts(
            "nsclc", "nonsquamous", {"pembrolizumab", "pemetrexed"}, "pembrolizumab"
        ),  # no platinum
        CaseFacts(
            "nsclc", None, {"pembrolizumab", "pemetrexed", "carboplatin"}, "pembrolizumab"
        ),  # histology unknown
        CaseFacts(
            "crc", None, {"pembrolizumab", "oxaliplatin"}, "pembrolizumab"
        ),  # not single agent
    ],
)
def test_no_matching_indication_is_explicit_not_a_guess(
    criteria: CriteriaSet, facts: CaseFacts
) -> None:
    with pytest.raises(NoMatchingIndication):
        select_indication(criteria, facts)


def test_crc_single_agent(criteria: CriteriaSet) -> None:
    facts = CaseFacts("crc", None, {"pembrolizumab"}, "pembrolizumab")
    assert select_indication(criteria, facts).id == "crc-msi-h"


def test_two_equally_specific_matches_are_ambiguous(criteria: CriteriaSet) -> None:
    twin = criteria.indications[1].model_copy(update={"id": "crc-twin"})
    doubled = criteria.model_copy(update={"indications": (*criteria.indications, twin)})
    with pytest.raises(AmbiguousIndication):
        select_indication(doubled, CaseFacts("crc", None, {"pembrolizumab"}, "pembrolizumab"))


@pytest.mark.parametrize(
    ("quote", "found"),
    [
        ("used in combination with pemetrexed and either carboplatin or cisplatin", True),
        ("USED IN   combination with\npemetrexed", True),  # whitespace and case normalised
        ("no EGFR exon 19 deletions or exon 21 L858R mutations … no ALK, RET or ROS1", True),
        ("no EGFR exon 19 deletions ... no ALK, RET or ROS1", True),  # ASCII ellipsis
        ("used in combination with nivolumab", False),  # reworded
        ("…", False),
        ("", False),
        ("ROS1 gene fusions … no EGFR exon 19", False),  # fragments out of order
    ],
)
def test_quote_found(quote: str, found: bool) -> None:
    assert quote_found(quote, DOCUMENT_TEXT) is found


def test_unverified_quotes_lists_criteria_ids(criteria: CriteriaSet) -> None:
    # The fixture's II.U.1-drivers quote says "or ALK, RET or ROS1 gene fusions", but the
    # document says "and no ALK, RET or ROS1 gene fusions": a paraphrase, so it must be flagged.
    failed = unverified_quotes(criteria, lambda _document_id: DOCUMENT_TEXT)
    assert [q.criterion_id for q in failed] == ["II.U.1-drivers"]


def test_fragments_far_apart_do_not_form_a_quote() -> None:
    doc = (
        "The member has MSI-H disease. "
        + ("Unrelated filler text. " * 80)
        + "is not covered for colorectal cancer."
    )
    assert (
        quote_found("The member has MSI-H disease … is not covered for colorectal cancer", doc)
        is False
    )
    assert quote_found("The member has MSI-H disease. Unrelated filler text", doc) is True


def test_a_quote_needs_one_substantial_fragment() -> None:
    doc = "and the member is eligible, or the drug is used with chemotherapy"
    assert quote_found("and the member … or the drug", doc) is False


@pytest.mark.parametrize(
    ("quote", "doc"),
    [
        (
            "non-small cell lung cancer with no EGFR mutation",
            "non\u2011small cell lung cancer with no EGFR mutation",
        ),
        (
            "non-small cell lung cancer with no EGFR mutation",
            "non\u2010small cell lung cancer with no EGFR mutation",
        ),
        (
            "PD-L1 expression of at least one percent or more",
            "PD\u2212L1 expression of at least one percent or more",
        ),
        (
            "mismatch repair deficient colorectal cancer",
            "mismatch re\u00adpair de\u200bficient colorectal cancer",
        ),
        (
            "mismatch repair deficient colorectal cancer",
            "mismatch re-\npair deficient colorectal cancer",
        ),
    ],
)
def test_unicode_hyphens_and_pdf_line_breaks_are_normalised(quote: str, doc: str) -> None:
    assert quote_found(quote, doc) is True


def test_case_facts_regimen_is_immutable() -> None:
    facts = CaseFacts("crc", None, frozenset({"pembrolizumab"}), "pembrolizumab")
    assert isinstance(facts.regimen, frozenset)
