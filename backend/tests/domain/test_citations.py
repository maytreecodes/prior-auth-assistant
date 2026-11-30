import base64

import pytest

from app.domain.citations import (
    resolve_path,
    verify_chart_citation,
    verify_criterion_result,
    verify_policy_citation,
)
from app.domain.results import ChartCitation, CriterionResult, PolicyCitation, VerifiedResult
from app.ports.policy import PolicyChunk

NOTE = "MSI/MMR testing sent to outside lab on 11/20/2026; result pending."


def _obs(oid: str, marker: str, value: str) -> dict:  # type: ignore[type-arg]
    return {
        "resource": {
            "resourceType": "Observation",
            "id": oid,
            "code": {"coding": [{"code": marker}]},
            "valueCodeableConcept": {"text": value},
        }
    }


BUNDLE = {
    "resourceType": "Bundle",
    "entry": [
        {"resource": {"resourceType": "Patient", "id": "p1"}},
        _obs("p1-egfr", "EGFR", "EGFR mutation not detected"),
        _obs("p1-alk", "ALK", "ALK rearrangement not detected"),
        _obs("p1-ros1", "ROS1", "ROS1 fusion not detected"),
        _obs("p1-ret", "RET", "RET fusion not detected"),
        _obs("p2-egfr", "EGFR", "EGFR exon 19 deletion detected"),
        {
            "resource": {
                "resourceType": "DocumentReference",
                "id": "p1-lab",
                "content": [{"attachment": {"data": base64.b64encode(NOTE.encode()).decode()}}],
            }
        },
        {
            "resource": {
                "resourceType": "DiagnosticReport",
                "id": "p1-dr",
                "conclusion": "Adenocarcinoma, nonsquamous",
            }
        },
    ],
}
CRITERION_TEXT = (
    "The requested medication will be used in combination with pemetrexed and either "
    "carboplatin or cisplatin for nonsquamous cell histology"
)
# The policy document: one chunk holding the criterion text (AC8 citations name their chunks).
CHUNK = PolicyChunk("syn-policy#nsclc#p3#0", "syn-policy", "NSCLC", 3, CRITERION_TEXT + "; and")
DOC_CHUNKS = (CHUNK,)
DRIVER_GROUPS = (("biomarker:EGFR",), ("biomarker:ALK",), ("biomarker:ROS1",), ("biomarker:RET",))


def _c(ref: str, quote: str, path: str = "valueCodeableConcept.text") -> ChartCitation:
    return ChartCitation(resource=ref, path=path, quote=quote)


def _lab(quote: str) -> ChartCitation:
    return _c("DocumentReference/p1-lab", quote, "content[0].attachment.data")


# ---- path resolution


def test_resolve_path_handles_dots_indexes_and_base64() -> None:
    obs = BUNDLE["entry"][1]["resource"]
    assert resolve_path(obs, "valueCodeableConcept.text") == "EGFR mutation not detected"
    assert resolve_path(obs, "code.coding[0].code") == "EGFR"
    doc = next(e["resource"] for e in BUNDLE["entry"] if e["resource"]["id"] == "p1-lab")
    assert resolve_path(doc, "content[0].attachment.data") == NOTE
    assert resolve_path(obs, "code.coding[5].code") is None
    assert resolve_path(obs, "nope.text") is None


# ---- single chart citations


def test_a_structured_field_must_be_quoted_whole() -> None:
    whole = verify_chart_citation(BUNDLE, _c("Observation/p1-egfr", "EGFR mutation not detected"))
    assert whole.ok and whole.structured
    assert not verify_chart_citation(BUNDLE, _c("Observation/p2-egfr", "detected")).ok
    assert not verify_chart_citation(BUNDLE, _c("Observation/p2-egfr", "EGFR")).ok


def test_a_note_quote_must_be_substantial_and_word_bounded() -> None:
    ok = verify_chart_citation(BUNDLE, _lab("MSI/MMR testing sent to outside lab"))
    assert ok.ok and not ok.structured
    assert not verify_chart_citation(BUNDLE, _lab("pending")).ok  # too short to be evidence
    assert not verify_chart_citation(BUNDLE, _lab("ing sent to outside la")).ok  # mid-word


def test_unlisted_fields_count_as_free_text_not_structured() -> None:
    r = verify_chart_citation(
        BUNDLE, _c("DiagnosticReport/p1-dr", "Adenocarcinoma, nonsquamous", "conclusion")
    )
    assert r.ok and not r.structured


@pytest.mark.parametrize(
    ("citation", "reason"),
    [
        (_c("Observation/p1-egfr", "EGFR exon 19 deletion detected"), "not found"),
        (_c("Observation/nope", "EGFR mutation not detected"), "no resource"),
        (_c("Observation/p1-egfr", "1", "valueQuantity.value"), "path"),
        (_c("Observation/p1-egfr", "   "), "empty"),
        (_c("p1-egfr", "EGFR mutation not detected"), "reference"),
    ],
)
def test_bad_chart_citations_fail_with_a_reason(citation: ChartCitation, reason: str) -> None:
    r = verify_chart_citation(BUNDLE, citation)
    assert not r.ok
    assert reason in r.reason


# ---- policy citations


@pytest.mark.parametrize(
    ("quote", "ok"),
    [
        ("in combination with pemetrexed and either carboplatin or cisplatin", True),
        ("in combination with pemetrexed or any chemotherapy", False),
        ("the", False),  # too short to be a quote
        ("", False),
    ],
)
def test_policy_quote_must_be_a_real_quote_of_the_criterion(quote: str, ok: bool) -> None:
    assert (
        verify_policy_citation(
            PolicyCitation(quote=quote, chunk_ids=(CHUNK.id,)), CRITERION_TEXT, DOC_CHUNKS
        ).ok
        is ok
    )


# ---- whole criterion results

POLICY = "in combination with pemetrexed and either carboplatin or cisplatin"


def _r(status: str, *charts: ChartCitation, policy: str | None = POLICY) -> CriterionResult:
    return CriterionResult(
        criterion_id="c",
        status=status,  # type: ignore[arg-type]
        policy=PolicyCitation(quote=policy, chunk_ids=(CHUNK.id,)) if policy is not None else None,
        charts=charts,
        reasons="x",
    )


def _verify(result: CriterionResult, *args: object, **kwargs: object) -> VerifiedResult:
    """verify_criterion_result against this file's policy document chunks."""
    return verify_criterion_result(result, *args, document_chunks=DOC_CHUNKS, **kwargs)  # type: ignore[arg-type]


ALL_DRIVERS_NEGATIVE = (
    _c("Observation/p1-egfr", "EGFR mutation not detected"),
    _c("Observation/p1-alk", "ALK rearrangement not detected"),
    _c("Observation/p1-ros1", "ROS1 fusion not detected"),
    _c("Observation/p1-ret", "RET fusion not detected"),
)


def test_met_with_verified_citations_for_every_biomarker_group_stays_met() -> None:
    v = _verify(_r("met", *ALL_DRIVERS_NEGATIVE), BUNDLE, CRITERION_TEXT, DRIVER_GROUPS)
    assert v.status == "met"
    assert v.verified and v.structured_evidence


def test_met_missing_a_biomarker_group_is_unknown() -> None:
    v = _verify(_r("met", *ALL_DRIVERS_NEGATIVE[:3]), BUNDLE, CRITERION_TEXT, DRIVER_GROUPS)
    assert v.status == "unknown"
    assert "RET" in v.verification_note


def test_evidence_from_the_wrong_biomarker_is_unknown() -> None:
    # an ALK result cited as the EGFR evidence
    groups = (("biomarker:EGFR",),)
    v = _verify(
        _r("met", _c("Observation/p1-alk", "ALK rearrangement not detected")),
        BUNDLE,
        CRITERION_TEXT,
        groups,
    )
    assert v.status == "unknown"


def test_not_met_needs_only_the_failing_biomarker() -> None:
    v = _verify(
        _r("not_met", _c("Observation/p2-egfr", "EGFR exon 19 deletion detected")),
        BUNDLE,
        CRITERION_TEXT,
        DRIVER_GROUPS,
    )
    assert v.status == "not_met"


def test_one_bad_citation_among_good_ones_makes_it_unknown() -> None:
    bad = _c("Observation/p1-egfr", "EGFR exon 19 deletion detected")
    v = _verify(_r("met", *ALL_DRIVERS_NEGATIVE, bad), BUNDLE, CRITERION_TEXT, DRIVER_GROUPS)
    assert v.status == "unknown"


def test_met_without_chart_citation_is_unknown_fr4() -> None:
    v = _verify(_r("met"), BUNDLE, CRITERION_TEXT)
    assert v.status == "unknown"
    assert "chart" in v.verification_note


def test_met_without_policy_citation_is_unknown() -> None:
    v = _verify(_r("met", *ALL_DRIVERS_NEGATIVE, policy=None), BUNDLE, CRITERION_TEXT)
    assert v.status == "unknown"


def test_missing_evidence_needs_no_chart_quote_but_a_given_one_must_verify() -> None:
    assert _verify(_r("missing_evidence"), BUNDLE, CRITERION_TEXT).status == "missing_evidence"
    ok = _verify(
        _r("missing_evidence", _lab("MSI/MMR testing sent to outside lab")), BUNDLE, CRITERION_TEXT
    )
    assert ok.status == "missing_evidence" and ok.charts
    fake = _verify(
        _r("missing_evidence", _lab("MSI-H confirmed by outside lab")), BUNDLE, CRITERION_TEXT
    )
    assert fake.status == "unknown"


def test_missing_evidence_with_an_invented_policy_quote_is_unknown() -> None:
    v = _verify(
        _r("missing_evidence", policy="requires a PET scan within 30 days"), BUNDLE, CRITERION_TEXT
    )
    assert v.status == "unknown"


def test_exclusion_cleared_without_chart_evidence_is_allowed_as_absence() -> None:
    v = _verify(_r("not_met"), BUNDLE, CRITERION_TEXT, not_met_by_absence=True)
    assert v.status == "not_met"
    assert v.verified and not v.structured_evidence
    assert "not found in the chart" in v.verification_note


def test_exclusion_applying_needs_chart_evidence() -> None:
    assert _verify(_r("met"), BUNDLE, CRITERION_TEXT, not_met_by_absence=True).status == "unknown"


def test_unknown_stays_unknown() -> None:
    assert _verify(_r("unknown", policy=None), BUNDLE, CRITERION_TEXT).status == "unknown"
