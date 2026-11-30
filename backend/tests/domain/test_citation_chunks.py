"""Task 7 AC8–AC10: citations name their policy chunks, policy exceptions go to human review,
and a criterion's caution travels with its result. Synthetic policy and chart text only."""

from dataclasses import replace

import pytest

from app.config import load_settings
from app.domain.citations import (
    MAX_CITED_CHUNKS,
    citing_chunks,
    join_chunks,
    verify_criterion_result,
    verify_policy_citation,
)
from app.domain.confidence import ConfidenceInputs, score_confidence
from app.domain.criteria import normalise
from app.domain.results import ChartCitation, CriterionResult, PolicyCitation
from app.ingest.chunking import chunk_sections
from app.ingest.parsers import Section
from app.ports.policy import PolicyChunk

DOC = "synthetic-payer-pembrolizumab-2026"
OVERLAP = 25  # characters each chunk repeats from the end of the previous one
NSCLC = "Non-Small Cell Lung Cancer (NSCLC)"
EXCLUSIONS = "Exclusions"

P0 = "Coverage is provided when all of the following criteria are met."
P1 = "Diagnosis of metastatic non-small cell lung cancer (NSCLC); and"
P2 = (
    "The requested medication will be used in combination with pemetrexed and either "
    "carboplatin or cisplatin for nonsquamous cell histology; and"
)
P3 = "Tumor is negative for EGFR, ALK, ROS1 and RET genomic tumor aberrations; and"
P4 = "Patient has not received prior therapy with a PD-1 or PD-L1 inhibitor."
Q0 = "Coverage is not provided for patients with active autoimmune disease requiring treatment."
Q1 = "Authorization is approved for twelve months at a time."


def _section(section: str, page: int, pieces: list[str]) -> list[PolicyChunk]:
    """Chunks the way ingest builds them: each next chunk starts with the last OVERLAP
    characters of the previous one (app/ingest/chunking.py `_windows`)."""
    slug = section.lower().replace(" ", "-").replace("(", "").replace(")", "")
    chunks: list[PolicyChunk] = []
    for n, piece in enumerate(pieces):
        text = piece if not chunks else f"{chunks[-1].text[-OVERLAP:]} {piece}"
        chunks.append(PolicyChunk(f"{DOC}#{slug}#p{page}#{n}", DOC, section, page, text))
    return chunks


A = _section(NSCLC, 3, [P0, P1, P2, P3, P4])
B = _section(EXCLUSIONS, 4, [Q0, Q1])
CHUNKS = (*A, *B)


def _ids(*chunks: PolicyChunk) -> tuple[str, ...]:
    return tuple(c.id for c in chunks)


# Criterion texts (as reviewed criteria quote the policy).
IN_ONE = (
    "The requested medication will be used in combination with pemetrexed and either "
    "carboplatin or cisplatin for nonsquamous cell histology"
)
IN_TWO = (
    "Diagnosis of metastatic non-small cell lung cancer (NSCLC); and The requested "
    "medication will be used in combination with pemetrexed"
)
IN_THREE = (
    "non-small cell lung cancer (NSCLC); and The requested medication will be used in "
    "combination with pemetrexed and either carboplatin or cisplatin for nonsquamous cell "
    "histology; and Tumor is negative for EGFR"
)
NEEDS_FOUR = (
    "metastatic non-small cell lung cancer (NSCLC); and The requested medication will be used "
    "in combination with pemetrexed and either carboplatin or cisplatin for nonsquamous cell "
    "histology; and Tumor is negative for EGFR, ALK, ROS1 and RET genomic tumor aberrations; "
    "and Patient has not received prior therapy"
)
ACROSS_SECTIONS = (
    "prior therapy with a PD-1 or PD-L1 inhibitor. Coverage is not provided for patients "
    "with active autoimmune disease"
)
NOT_IN_POLICY = "Patient must have tried and failed a preferred biosimilar product first"
DRIVERS = "Tumor is negative for EGFR, ALK, ROS1 and RET genomic tumor aberrations"


# ---- AC8: choosing the citing chunks


def test_ac8_max_cited_chunks_is_three() -> None:
    assert MAX_CITED_CHUNKS == 3


def test_ac8_text_in_one_chunk_cites_that_chunk_only() -> None:
    assert citing_chunks(IN_ONE, CHUNKS) == _ids(A[2])


def test_ac8_shortest_run_wins_over_longer_runs_that_also_contain_the_text() -> None:
    # (A1, A2), (A2, A3) and (A1, A2, A3) all contain IN_ONE too; the single chunk wins.
    chosen = citing_chunks(IN_ONE, CHUNKS)
    assert len(chosen) == 1


def test_ac8_text_across_two_overlapping_neighbours_cites_both() -> None:
    assert citing_chunks(IN_TWO, CHUNKS) == _ids(A[1], A[2])


def test_ac8_text_across_three_overlapping_neighbours_cites_the_run() -> None:
    assert citing_chunks(IN_THREE, CHUNKS) == _ids(A[1], A[2], A[3])


def test_ac8_text_needing_four_chunks_cites_none() -> None:
    assert citing_chunks(NEEDS_FOUR, CHUNKS) == ()


def test_ac8_text_across_a_section_boundary_cites_none() -> None:
    assert citing_chunks(ACROSS_SECTIONS, CHUNKS) == ()


def test_ac8_text_not_in_the_document_cites_none() -> None:
    assert citing_chunks(NOT_IN_POLICY, CHUNKS) == ()


def test_ac8_empty_document_cites_none() -> None:
    assert citing_chunks(IN_ONE, ()) == ()


def test_ac8_empty_criterion_text_cites_none() -> None:
    assert citing_chunks("", CHUNKS) == ()


def test_ac8_matching_ignores_case_and_whitespace() -> None:
    spaced = "  the REQUESTED medication will be used in combination\n with   pemetrexed  "
    assert citing_chunks(spaced, CHUNKS) == _ids(A[2])


# ---- AC8: verifying a policy citation against its chunks


def _cite(quote: str, *chunks: PolicyChunk) -> PolicyCitation:
    return PolicyCitation(quote=quote, document_id=DOC, chunk_ids=_ids(*chunks))


def test_ac8_policy_citation_field_is_chunk_ids() -> None:
    assert PolicyCitation(quote="x").chunk_ids == ()
    assert not hasattr(PolicyCitation(quote="x"), "chunk_id")


def test_ac8_quote_in_the_cited_chunk_and_the_criterion_text_is_verified() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    assert verify_policy_citation(_cite(quote, A[2]), IN_ONE, CHUNKS).ok


def test_ac8_quote_across_the_boundary_of_two_cited_chunks_is_verified() -> None:
    quote = "Diagnosis of metastatic non-small cell lung cancer (NSCLC); and The requested"
    assert verify_policy_citation(_cite(quote, A[1], A[2]), IN_TWO, CHUNKS).ok
    # Neither chunk alone holds it: the join (overlap removed) is what makes it verify.
    assert not verify_policy_citation(_cite(quote, A[2]), IN_TWO, CHUNKS).ok
    assert not verify_policy_citation(_cite(quote, A[1]), IN_TWO, CHUNKS).ok


def test_ac8_quote_in_the_chunks_but_not_the_criterion_text_is_refused() -> None:
    check = verify_policy_citation(_cite(DRIVERS, A[3]), IN_ONE, CHUNKS)
    assert not check.ok
    assert "criterion" in check.reason


def test_ac8_quote_in_the_criterion_text_but_not_the_cited_chunks_is_refused() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    check = verify_policy_citation(_cite(quote, A[4]), IN_ONE, CHUNKS)
    assert not check.ok
    assert check.reason


def test_ac8_no_chunk_ids_is_refused() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    check = verify_policy_citation(PolicyCitation(quote=quote, document_id=DOC), IN_ONE, CHUNKS)
    assert not check.ok
    assert "chunk" in check.reason


def test_ac8_chunk_id_not_in_the_document_is_refused_and_named() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    ghost = f"{DOC}#non-small-cell-lung-cancer-nsclc#p3#99"
    citation = PolicyCitation(quote=quote, document_id=DOC, chunk_ids=(A[2].id, ghost))
    check = verify_policy_citation(citation, IN_ONE, CHUNKS)
    assert not check.ok
    assert ghost in check.reason


def test_ac8_chunks_with_a_gap_between_them_are_refused() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    check = verify_policy_citation(_cite(quote, A[2], A[4]), IN_ONE, CHUNKS)
    assert not check.ok
    assert check.reason


def test_ac8_chunks_spanning_two_sections_are_refused() -> None:
    quote = "Patient has not received prior therapy with a PD-1 or PD-L1 inhibitor"
    check = verify_policy_citation(_cite(quote, A[4], B[0]), P4, CHUNKS)
    assert not check.ok
    assert "section" in check.reason


def test_ac8_more_than_three_chunks_are_refused() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    check = verify_policy_citation(_cite(quote, A[1], A[2], A[3], A[4]), IN_ONE, CHUNKS)
    assert not check.ok
    assert check.reason


def test_ac8_three_consecutive_chunks_are_allowed() -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    assert verify_policy_citation(_cite(quote, A[1], A[2], A[3]), IN_ONE, CHUNKS).ok


def test_ac8_empty_quote_is_refused_even_with_good_chunks() -> None:
    assert not verify_policy_citation(_cite("   ", A[2]), IN_ONE, CHUNKS).ok


def test_ac8_citing_chunks_output_verifies_as_a_citation() -> None:
    citation = PolicyCitation(
        quote=IN_THREE, document_id=DOC, chunk_ids=citing_chunks(IN_THREE, CHUNKS)
    )
    assert verify_policy_citation(citation, IN_THREE, CHUNKS).ok


# ---- whole results: AC8 inside verify_criterion_result, AC9, AC10

BUNDLE = {
    "resourceType": "Bundle",
    "entry": [
        {"resource": {"resourceType": "Patient", "id": "syn-p1"}},
        {
            "resource": {
                "resourceType": "Observation",
                "id": "syn-p1-egfr",
                "code": {"coding": [{"code": "EGFR"}]},
                "valueCodeableConcept": {"text": "EGFR mutation not detected"},
            }
        },
        {
            "resource": {
                "resourceType": "Observation",
                "id": "syn-p1-egfr-2",
                "code": {"coding": [{"code": "EGFR"}]},
                "valueCodeableConcept": {"text": "EGFR exon 19 deletion detected"},
            }
        },
    ],
}
NEGATIVE = ChartCitation(
    "Observation/syn-p1-egfr", "valueCodeableConcept.text", "EGFR mutation not detected"
)
POSITIVE = ChartCitation(
    "Observation/syn-p1-egfr-2", "valueCodeableConcept.text", "EGFR exon 19 deletion detected"
)
QUOTE = "in combination with pemetrexed and either carboplatin or cisplatin"
EXCEPTION = "Patient has a documented contraindication to platinum-based chemotherapy"
CAUTION = "Confirm the histology on the pathology report, not the referral letter"


def _result(
    status: str,
    *charts: ChartCitation,
    chunk_ids: tuple[str, ...] = _ids(A[2]),
    exception_reported: bool = False,
) -> CriterionResult:
    return CriterionResult(
        criterion_id="syn-nsclc-combo",
        status=status,  # type: ignore[arg-type]
        policy=PolicyCitation(quote=QUOTE, document_id=DOC, chunk_ids=chunk_ids),
        charts=charts,
        reasons="synthetic",
        exception_reported=exception_reported,
    )


def test_ac8_met_with_verified_chunks_stays_met() -> None:
    v = verify_criterion_result(_result("met", NEGATIVE), BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.status == "met" and v.verified
    assert v.policy is not None and v.policy.chunk_ids == _ids(A[2])


@pytest.mark.parametrize(
    "chunk_ids",
    [
        (),
        (f"{DOC}#nowhere#p9#0",),
        _ids(A[2], A[4]),
        _ids(A[4], B[0]),
        _ids(A[1], A[2], A[3], A[4]),
    ],
    ids=["no-ids", "unknown-id", "gap", "two-sections", "four-ids"],
)
def test_ac8_bad_chunk_citation_makes_a_met_unknown_with_the_reason(
    chunk_ids: tuple[str, ...],
) -> None:
    v = verify_criterion_result(
        _result("met", NEGATIVE, chunk_ids=chunk_ids), BUNDLE, IN_ONE, document_chunks=CHUNKS
    )
    assert v.status == "unknown" and not v.verified
    assert v.verification_note and v.verification_note != "verified"


def test_ac8_met_with_no_document_chunks_is_unknown() -> None:
    v = verify_criterion_result(_result("met", NEGATIVE), BUNDLE, IN_ONE, document_chunks=())
    assert v.status == "unknown"


def test_ac9_verified_met_with_reported_exception_is_unknown_with_the_exception_quoted() -> None:
    v = verify_criterion_result(
        _result("met", NEGATIVE, exception_reported=True),
        BUNDLE,
        IN_ONE,
        document_chunks=CHUNKS,
        human_review_if=EXCEPTION,
    )
    assert v.status == "unknown"
    assert not v.verified
    assert EXCEPTION in v.verification_note


def test_ac9_reported_exception_on_a_not_met_is_unknown_too() -> None:
    v = verify_criterion_result(
        _result("not_met", POSITIVE, exception_reported=True),
        BUNDLE,
        IN_ONE,
        document_chunks=CHUNKS,
        human_review_if=EXCEPTION,
    )
    assert v.status == "unknown"
    assert EXCEPTION in v.verification_note


def test_ac9_no_report_leaves_the_result_unchanged() -> None:
    v = verify_criterion_result(
        _result("met", NEGATIVE), BUNDLE, IN_ONE, document_chunks=CHUNKS, human_review_if=EXCEPTION
    )
    assert v.status == "met" and v.verified
    assert v.verification_note == "verified"


def test_ac9_report_without_human_review_if_is_ignored() -> None:
    v = verify_criterion_result(
        _result("met", NEGATIVE, exception_reported=True), BUNDLE, IN_ONE, document_chunks=CHUNKS
    )
    assert v.status == "met" and v.verified


def test_ac9_exception_reported_defaults_to_false() -> None:
    r = CriterionResult(criterion_id="c", status="met", policy=None, charts=(), reasons="")
    assert r.exception_reported is False


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (_result("met", NEGATIVE), "met"),
        (_result("not_met", POSITIVE), "not_met"),
        (_result("met"), "unknown"),  # no chart citation
        (_result("unknown"), "unknown"),  # the model said unknown
        (_result("met", NEGATIVE, chunk_ids=()), "unknown"),  # bad policy chunks
        (_result("met", NEGATIVE, exception_reported=True), "unknown"),  # AC9 exception
    ],
    ids=["met", "not-met", "no-chart", "model-unknown", "bad-chunks", "exception"],
)
def test_ac10_caution_is_carried_unchanged_whatever_the_status(
    result: CriterionResult, expected: str
) -> None:
    v = verify_criterion_result(
        result,
        BUNDLE,
        IN_ONE,
        document_chunks=CHUNKS,
        human_review_if=EXCEPTION,
        caution=CAUTION,
    )
    assert v.status == expected
    assert v.caution == CAUTION


@pytest.mark.parametrize(
    "result",
    [_result("met", NEGATIVE), _result("not_met", POSITIVE), _result("met")],
    ids=["met", "not-met", "unknown"],
)
def test_ac10_caution_does_not_change_status_or_note(result: CriterionResult) -> None:
    plain = verify_criterion_result(result, BUNDLE, IN_ONE, document_chunks=CHUNKS)
    cautioned = verify_criterion_result(
        result, BUNDLE, IN_ONE, document_chunks=CHUNKS, caution=CAUTION
    )
    assert plain.caution is None
    assert replace(cautioned, caution=None) == plain


def test_ac10_no_caution_means_none() -> None:
    v = verify_criterion_result(_result("met", NEGATIVE), BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.caution is None


def test_ac10_caution_does_not_change_confidence() -> None:
    thresholds = load_settings(env={}).confidence
    results = [_result("met", NEGATIVE), _result("met", NEGATIVE)]
    plain = [verify_criterion_result(r, BUNDLE, IN_ONE, document_chunks=CHUNKS) for r in results]
    cautioned = [
        verify_criterion_result(r, BUNDLE, IN_ONE, document_chunks=CHUNKS, caution=CAUTION)
        for r in results
    ]
    a = score_confidence(ConfidenceInputs(results=plain), thresholds)
    b = score_confidence(ConfidenceInputs(results=cautioned), thresholds)
    assert (b.level, b.score) == (a.level, a.score) == ("high", 1.0)


# ---- AC8 clarifications (coordinator answers, 2026-11-30)

IN_OVERLAP = "lung cancer (NSCLC); and"  # the last characters of A1, repeated at the start of A2


def test_ac8_tie_between_equally_short_runs_goes_to_the_first_in_document_order() -> None:
    assert IN_OVERLAP in A[1].text and IN_OVERLAP in A[2].text
    assert citing_chunks(IN_OVERLAP, CHUNKS) == _ids(A[1])


@pytest.mark.parametrize("cited", [(A[2], A[1]), (A[2], A[2])], ids=["reversed", "repeated"])
def test_ac8_cited_ids_out_of_order_or_repeated_are_refused(
    cited: tuple[PolicyChunk, ...],
) -> None:
    quote = "in combination with pemetrexed and either carboplatin or cisplatin"
    check = verify_policy_citation(_cite(quote, *cited), IN_ONE, CHUNKS)
    assert not check.ok
    assert "consecutive" in check.reason


PA_SECTION = "Prior Authorization Requirements"
C0 = "Prior authorization is required for every infusion of the requested drug."
C1 = "Requests must include the most recent pathology report and staging."
# Ingest starts a chunk without an overlap tail when the tail would not fit.
NO_OVERLAP = (
    PolicyChunk(f"{DOC}#prior-authorization-requirements#p5#0", DOC, PA_SECTION, 5, C0),
    PolicyChunk(f"{DOC}#prior-authorization-requirements#p5#1", DOC, PA_SECTION, 5, C1),
)
ACROSS_NO_OVERLAP = "every infusion of the requested drug. Requests must include the most recent"


def test_ac8_neighbours_without_overlap_are_joined_with_a_space_when_choosing() -> None:
    assert citing_chunks(ACROSS_NO_OVERLAP, NO_OVERLAP) == _ids(*NO_OVERLAP)


def test_ac8_quote_across_neighbours_without_overlap_verifies() -> None:
    citation = PolicyCitation(quote=ACROSS_NO_OVERLAP, document_id=DOC, chunk_ids=_ids(*NO_OVERLAP))
    assert verify_policy_citation(citation, ACROSS_NO_OVERLAP, NO_OVERLAP).ok


# ---- AC8: the chunker's long-sentence path splits mid-word (app/ingest/chunking.py `_windows`)

LONG = (
    "Approval of the requested medication requires documentation of a confirmed diagnosis "
    "of metastatic disease by the treating oncologist."
)
CUT = LONG.index("documen") + len("documen")  # the window ends inside "documentation"
MID_WORD = (
    PolicyChunk(f"{DOC}#approval#p6#0", DOC, "Approval", 6, LONG[:CUT]),
    PolicyChunk(f"{DOC}#approval#p6#1", DOC, "Approval", 6, LONG[CUT - OVERLAP :]),
)
ACROSS_MID_WORD = (
    "Approval of the requested medication requires documentation of a confirmed diagnosis"
)


def test_ac8_fixture_splits_mid_word() -> None:
    assert ACROSS_MID_WORD.split(" requires")[0] not in MID_WORD[1].text  # needs both chunks
    assert MID_WORD[0].text.endswith("requires documen")
    assert MID_WORD[1].text.startswith(MID_WORD[0].text[-OVERLAP:] + "tation")


def test_ac8_citing_chunks_finds_text_across_a_mid_word_split() -> None:
    assert citing_chunks(ACROSS_MID_WORD, MID_WORD) == _ids(*MID_WORD)


def test_ac8_quote_across_a_mid_word_split_verifies() -> None:
    citation = PolicyCitation(quote=ACROSS_MID_WORD, document_id=DOC, chunk_ids=_ids(*MID_WORD))
    assert verify_policy_citation(citation, ACROSS_MID_WORD, MID_WORD).ok


def test_join_chunks_keeps_a_mid_word_overlap_once_without_a_space() -> None:
    joined = join_chunks(MID_WORD)
    assert joined == normalise(LONG)
    assert "documen tation" not in joined


def test_join_chunks_keeps_a_word_boundary_overlap_once() -> None:
    assert join_chunks(A[:3]) == normalise(f"{P0} {P1} {P2}")


def test_join_chunks_joins_neighbours_without_overlap_with_one_space() -> None:
    assert join_chunks(NO_OVERLAP) == normalise(f"{C0} {C1}")


def test_join_chunks_of_one_chunk_is_its_normalised_text() -> None:
    assert join_chunks(A[2:3]) == normalise(A[2].text)


# ---- Review round 2, finding 4: `document_chunks` is a required keyword


def test_verify_criterion_result_requires_document_chunks() -> None:
    with pytest.raises(TypeError):
        verify_criterion_result(_result("met", NEGATIVE), BUNDLE, IN_ONE)  # type: ignore[call-arg]


# ---- Review round 2, finding 1: round trip through the real chunker (app/ingest/chunking.py)

SENTENCES = " ".join(
    f"Criterion {i} requires that the member has documented result {i} on file." for i in range(60)
)
NO_PUNCTUATION = " ".join(f"term{i:03d} of the policy wording" for i in range(70))  # ~1800 chars
NO_PUNCTUATION_THEN_SENTENCES = f"{NO_PUNCTUATION}. " + " ".join(
    f"Short rule {i} applies." for i in range(30)
)
WITH_NEWLINES = "\n".join(
    f"Line {i}: the requesting provider must attach record {i}." for i in range(40)
)
SECTION_TEXTS = {
    "sentences": SENTENCES,
    "no-punctuation": NO_PUNCTUATION,
    "no-punctuation-then-sentences": NO_PUNCTUATION_THEN_SENTENCES,
    "newlines": WITH_NEWLINES,
}
CHUNKER_SETTINGS = [(1200, 200), (300, 50), (200, 20)]


def _real_chunks(text: str, max_chars: int, overlap: int) -> list[PolicyChunk]:
    chunks = chunk_sections(
        DOC,
        [Section(title="Real Chunker", page=7, text=text)],
        max_chars=max_chars,
        overlap=overlap,
    )
    return [PolicyChunk(c.id, c.document_id, c.section, c.page, c.text) for c in chunks]


_ROUND_TRIP = [
    pytest.param(text, m, o, id=f"{name}-{m}-{o}")
    for name, text in SECTION_TEXTS.items()
    for m, o in CHUNKER_SETTINGS
]


def test_no_punctuation_fixture_takes_the_long_sentence_path() -> None:
    assert len(NO_PUNCTUATION) >= 1700
    assert len(_real_chunks(NO_PUNCTUATION, 1200, 200)) >= 2


@pytest.mark.parametrize(("text", "max_chars", "overlap"), _ROUND_TRIP)
def test_join_chunks_of_real_chunker_output_is_the_normalised_section(
    text: str, max_chars: int, overlap: int
) -> None:
    chunks = _real_chunks(text, max_chars, overlap)
    assert len(chunks) >= 2
    assert join_chunks(chunks) == normalise(text)


@pytest.mark.parametrize(("text", "max_chars", "overlap"), _ROUND_TRIP)
def test_citing_chunks_finds_text_across_every_real_chunk_boundary(
    text: str, max_chars: int, overlap: int
) -> None:
    chunks = _real_chunks(text, max_chars, overlap)
    whole = normalise(text)
    for left, right in zip(chunks, chunks[1:], strict=False):
        end = whole.find(normalise(left.text)[-40:]) + 40  # where `left` ends in the section
        assert end >= 40
        # Starts before `right`'s overlap and ends after it, so it needs both chunks.
        criterion = whole[max(0, end - overlap - 30) : end + 30]
        chosen = citing_chunks(criterion, chunks)
        assert chosen == (left.id, right.id), f"boundary after {left.id}"
        citation = PolicyCitation(quote=criterion, document_id=DOC, chunk_ids=chosen)
        assert verify_policy_citation(citation, criterion, chunks).ok


# ---- Review round 2, finding 2: citation metadata must match the cited chunks

QUOTE_A2 = "in combination with pemetrexed and either carboplatin or cisplatin"


@pytest.mark.parametrize(
    ("field", "value"),
    [("document_id", "another-synthetic-policy"), ("page", 9)],
)
def test_metadata_that_differs_from_the_cited_chunks_is_refused(field: str, value: object) -> None:
    citation = replace(_cite(QUOTE_A2, A[2]), **{field: value})
    check = verify_policy_citation(citation, IN_ONE, CHUNKS)
    assert not check.ok
    assert field.split("_")[0] in check.reason


@pytest.mark.parametrize(
    ("field", "value"),
    [("document_id", "another-synthetic-policy"), ("page", 9)],
)
def test_metadata_mismatch_makes_a_met_unknown(field: str, value: object) -> None:
    result = _result("met", NEGATIVE)
    assert result.policy is not None
    result = replace(result, policy=replace(result.policy, **{field: value}))
    v = verify_criterion_result(result, BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.status == "unknown" and not v.verified
    assert field.split("_")[0] in v.verification_note


def test_missing_metadata_is_filled_from_the_cited_run() -> None:
    result = replace(
        _result("met", NEGATIVE), policy=PolicyCitation(quote=QUOTE_A2, chunk_ids=_ids(A[2]))
    )
    assert verify_policy_citation(result.policy, IN_ONE, CHUNKS).ok  # type: ignore[arg-type]
    v = verify_criterion_result(result, BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.status == "met" and v.verified
    assert v.policy is not None
    # Task 8 AC11: the section label comes from the reviewed criterion, never a chunk heading.
    assert (v.policy.document_id, v.policy.section, v.policy.page) == (DOC, None, 3)
    assert v.policy.quote == QUOTE_A2 and v.policy.chunk_ids == _ids(A[2])


def test_ac11_a_section_label_that_differs_from_the_chunk_heading_is_kept_as_given() -> None:
    # Task 8 AC11 (supersedes Task 7 review round 2's section check): PDF headings are
    # unreliable, so the criterion's own section label is never compared or replaced.
    label = "Policy > Pembrolizumab (Keytruda) > Criteria for Initial Approval, II.U.1.c"
    citation = replace(_cite(QUOTE_A2, A[2]), section=label)
    assert verify_policy_citation(citation, IN_ONE, CHUNKS).ok
    result = replace(_result("met", NEGATIVE), policy=citation)
    v = verify_criterion_result(result, BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.status == "met" and v.verified
    assert v.policy is not None and v.policy.section == label


def test_matching_metadata_is_verified_and_kept_unchanged() -> None:
    policy = PolicyCitation(
        quote=QUOTE_A2, document_id=DOC, section=NSCLC, page=3, chunk_ids=_ids(A[2])
    )
    result = replace(_result("met", NEGATIVE), policy=policy)
    assert verify_policy_citation(policy, IN_ONE, CHUNKS).ok
    v = verify_criterion_result(result, BUNDLE, IN_ONE, document_chunks=CHUNKS)
    assert v.status == "met"
    assert v.policy == policy


# A section whose chunks sit on different pages: a citation's page is its first chunk's page.
PAGED = (
    PolicyChunk(f"{DOC}#dosing#p5#0", DOC, "Dosing", 5, P2),
    PolicyChunk(f"{DOC}#dosing#p6#0", DOC, "Dosing", 6, f"{P2[-OVERLAP:]} {P3}"),
)


def test_page_is_the_first_cited_chunks_page() -> None:
    quote = "nonsquamous cell histology; and Tumor is negative for EGFR"
    first = PolicyCitation(quote=quote, page=5, chunk_ids=_ids(*PAGED))
    second = PolicyCitation(quote=quote, page=6, chunk_ids=_ids(*PAGED))
    assert verify_policy_citation(first, quote, PAGED).ok
    check = verify_policy_citation(second, quote, PAGED)
    assert not check.ok and "page" in check.reason


# ---- Task 8 AC11: the criterion's own section is preferred

IV_HEADING = "Policy > Pembrolizumab (Keytruda)"
QLEX_HEADING = "Policy > Pembrolizumab and berahyaluronidase alfa (Keytruda Qlex)"
SHARED = (
    "when there are no EGFR exon 19 deletions or exon 21 L858R mutations or ALK, RET or ROS1 "
    "gene fusions"
)
TWO_SECTIONS = (
    PolicyChunk(f"{DOC}#keytruda#p2#0", DOC, IV_HEADING, 2, f"Keytruda IV route, {SHARED}."),
    PolicyChunk(f"{DOC}#qlex#p5#0", DOC, QLEX_HEADING, 5, f"Keytruda Qlex route, {SHARED}."),
)
IV_SECTION = f"{IV_HEADING} > Criteria for Initial Approval, II.U.1"
QLEX_SECTION = f"{QLEX_HEADING} > Criteria for Initial Approval, II.B.1"


def test_ac11_same_text_in_two_sections_cites_the_criterions_own_section() -> None:
    assert citing_chunks(SHARED, TWO_SECTIONS, section=QLEX_SECTION) == _ids(TWO_SECTIONS[1])
    assert citing_chunks(SHARED, TWO_SECTIONS, section=IV_SECTION) == _ids(TWO_SECTIONS[0])


def test_ac11_heading_prefix_is_matched_after_normalising() -> None:
    messy = (
        "  POLICY >  pembrolizumab and berahyaluronidase alfa (keytruda qlex)  > Criteria, II.B.1"
    )
    assert citing_chunks(SHARED, TWO_SECTIONS, section=messy) == _ids(TWO_SECTIONS[1])


@pytest.mark.parametrize(
    "section", [None, "Summary of Policy Changes > Pembrolizumab"], ids=["none", "no-heading-match"]
)
def test_ac11_no_heading_match_falls_back_to_the_first_run_in_the_document(
    section: str | None,
) -> None:
    assert citing_chunks(SHARED, TWO_SECTIONS, section=section) == _ids(TWO_SECTIONS[0])


def test_ac11_own_section_without_the_text_falls_back_to_the_whole_document() -> None:
    only_iv = (TWO_SECTIONS[0], PolicyChunk(f"{DOC}#qlex#p5#0", DOC, QLEX_HEADING, 5, Q1))
    assert citing_chunks(SHARED, only_iv, section=QLEX_SECTION) == _ids(TWO_SECTIONS[0])


def test_ac11_a_chunk_heading_never_replaces_the_criterions_section_label() -> None:
    citation = PolicyCitation(
        quote=SHARED, document_id=DOC, section=QLEX_SECTION, chunk_ids=_ids(TWO_SECTIONS[1])
    )
    check = verify_policy_citation(citation, SHARED, TWO_SECTIONS)
    assert check.ok
    assert check.policy is not None and check.policy.section == QLEX_SECTION


def test_ac11_page_mismatch_is_unknown_and_a_missing_page_is_filled_from_the_first_chunk() -> None:
    wrong = PolicyCitation(quote=SHARED, document_id=DOC, page=4, chunk_ids=_ids(TWO_SECTIONS[1]))
    check = verify_policy_citation(wrong, SHARED, TWO_SECTIONS)
    assert not check.ok and "page" in check.reason
    missing = replace(wrong, page=None)
    filled = verify_policy_citation(missing, SHARED, TWO_SECTIONS)
    assert filled.ok and filled.policy is not None and filled.policy.page == 5


def test_ac11_document_mismatch_is_refused() -> None:
    other = PolicyCitation(
        quote=SHARED, document_id="aetna-cpb-0685", chunk_ids=_ids(TWO_SECTIONS[1])
    )
    check = verify_policy_citation(other, SHARED, TWO_SECTIONS)
    assert not check.ok and "document" in check.reason
