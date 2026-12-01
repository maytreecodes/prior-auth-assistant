"""Task 29: a missing prescriber attestation is "Information missing", not "Doesn't meet" (pure
domain).

Interface defined here (AC7): `app.domain.attestation`
- `ATTESTATION_NOTE == "no prescriber attestation found in the chart"`
- `attestation_missing(results, evidence_needed) -> list[VerifiedResult]`
  - `results`: the drug's verified results, after the cascade and verification.
  - `evidence_needed`: criterion id → that criterion's `evidence_needed` list, as written in the
    criteria file (e.g. `["prescriber_attestation"]`). A result whose id is not a key is never
    changed.
  - Returns a new list in the same order. Only a `not_met` result with no chart citations whose
    criterion needs exactly `[prescriber_attestation]` changes: it becomes `missing_evidence`
    with `ATTESTATION_NOTE`, keeping its id, policy citation, reasons and caution.
"""

from dataclasses import replace

from app.domain.attestation import ATTESTATION_NOTE, attestation_missing
from app.domain.results import ChartCitation, PolicyCitation, VerifiedResult

ATTEST = "PPC-attestation"
INTOLERANCE = "PPC-intolerance"
EVIDENCE = {
    ATTEST: ["prescriber_attestation"],
    INTOLERANCE: ["intolerance:preferred_product|contraindication:preferred_product"],
    "DSC-crc": ["diagnosis:colorectal"],
}
POLICY = PolicyCitation(
    quote="Physician attests that, in their clinical opinion",
    document_id="uhc-oncology-medication",
    section="Coverage Rationale > Preferred Product Criteria",
    page=2,
)
CAUTION = "Check whether the patient is established on therapy before acting on this result."
NOTE_CHART = ChartCitation(
    "DocumentReference/synthetic-onc-note",
    "content[0].attachment.data",
    "Physician declined to attest that the reaction would not recur.",
)


def _v(
    cid: str = ATTEST,
    status: str = "not_met",
    *,
    charts: tuple[ChartCitation, ...] = (),
    policy: PolicyCitation | None = POLICY,
    note: str = "exclusion not found in the chart (absence)",
    verified: bool = True,
) -> VerifiedResult:
    return VerifiedResult(
        criterion_id=cid,
        status=status,  # type: ignore[arg-type]
        verified=verified,
        structured_evidence=False,
        policy=policy,
        charts=charts,
        reasons="scripted reasons from the model",
        verification_note=note,
        caution=CAUTION,
    )


# ---- AC1: the rule -------------------------------------------------------------------------


def test_ac1_note_is_the_specified_wording() -> None:
    assert ATTESTATION_NOTE == "no prescriber attestation found in the chart"


def test_ac1_not_met_attestation_resting_on_absence_becomes_missing_evidence() -> None:
    (out,) = attestation_missing([_v()], EVIDENCE)
    assert out.status == "missing_evidence"
    assert out.verification_note == ATTESTATION_NOTE


def test_ac1_keeps_id_policy_citation_reasons_and_caution() -> None:
    (out,) = attestation_missing([_v()], EVIDENCE)
    assert out.criterion_id == ATTEST
    assert out.policy == POLICY
    assert out.charts == ()
    assert out.reasons == "scripted reasons from the model"
    assert out.caution == CAUTION


def test_ac1_edge_policy_citation_but_no_chart_citation_becomes_missing_evidence() -> None:
    result = _v(policy=POLICY, charts=())
    (out,) = attestation_missing([result], EVIDENCE)
    assert out.status == "missing_evidence"
    assert out.verification_note == ATTESTATION_NOTE


def test_ac1_edge_no_policy_and_no_chart_citation_also_becomes_missing_evidence() -> None:
    (out,) = attestation_missing([_v(policy=None)], EVIDENCE)
    assert out.status == "missing_evidence"
    assert out.verification_note == ATTESTATION_NOTE


def test_ac1_only_the_attestation_result_changes_in_a_mixed_list_and_order_is_kept() -> None:
    dsc = _v("DSC-crc", "met_fda_stand_in", charts=(NOTE_CHART,), note="verified")
    intolerance = _v(INTOLERANCE, "not_met")
    attest = _v()
    out = attestation_missing([dsc, intolerance, attest], EVIDENCE)
    assert [r.criterion_id for r in out] == ["DSC-crc", INTOLERANCE, ATTEST]
    assert out[0] == dsc
    assert out[1] == intolerance  # an absent intolerance stays not_met (Out of scope)
    assert out[2].status == "missing_evidence"


# ---- AC2: a documented refusal stays "Not met" ---------------------------------------------


def test_ac2_not_met_citing_chart_evidence_is_unchanged() -> None:
    refusal = _v(charts=(NOTE_CHART,), note="verified")
    (out,) = attestation_missing([refusal], EVIDENCE)
    assert out == refusal
    assert out.status == "not_met"
    assert out.verification_note == "verified"


# ---- AC3: other answers unchanged ----------------------------------------------------------


def test_ac3_met_attestation_is_unchanged() -> None:
    met = _v(status="met", charts=(NOTE_CHART,), note="verified")
    assert attestation_missing([met], EVIDENCE) == [met]


def test_ac3_missing_evidence_attestation_is_unchanged() -> None:
    missing = _v(status="missing_evidence", note="verified")
    (out,) = attestation_missing([missing], EVIDENCE)
    assert out == missing
    assert out.verification_note == "verified"


def test_ac3_unknown_attestation_is_unchanged() -> None:
    unknown = _v(status="unknown", note="model reported unknown", verified=False)
    assert attestation_missing([unknown], EVIDENCE) == [unknown]


def test_ac3_edge_attestation_unknown_because_its_citation_failed_stays_unknown() -> None:
    failed = _v(
        status="unknown",
        note="policy quote not found in the cited chunks",
        verified=False,
    )
    (out,) = attestation_missing([failed], EVIDENCE)
    assert out.status == "unknown"
    assert out.verification_note == "policy quote not found in the cited chunks"
    assert out.verified is False


# ---- Which criteria: exactly [prescriber_attestation] --------------------------------------


def test_edge_two_evidence_types_including_attestation_is_unchanged() -> None:
    evidence = {ATTEST: ["prescriber_attestation", "intolerance:preferred_product"]}
    result = _v()
    assert attestation_missing([result], evidence) == [result]


def test_edge_attestation_inside_an_or_group_is_not_exactly_attestation_and_is_unchanged() -> None:
    evidence = {ATTEST: ["prescriber_attestation|intolerance:preferred_product"]}
    result = _v()
    assert attestation_missing([result], evidence) == [result]


def test_edge_other_evidence_type_not_met_by_absence_is_unchanged() -> None:
    intolerance = _v(INTOLERANCE, "not_met")
    assert attestation_missing([intolerance], EVIDENCE) == [intolerance]


def test_edge_criterion_with_empty_evidence_needed_is_unchanged() -> None:
    result = _v()
    assert attestation_missing([result], {ATTEST: []}) == [result]


def test_edge_result_whose_id_is_not_in_the_evidence_map_is_unchanged() -> None:
    result = _v("not-a-known-criterion")
    assert attestation_missing([result], EVIDENCE) == [result]


def test_edge_empty_evidence_map_changes_nothing() -> None:
    result = _v()
    assert attestation_missing([result], {}) == [result]


# ---- Empty input, idempotence, purity (AC7) ------------------------------------------------


def test_edge_empty_results_list_returns_empty_list() -> None:
    assert attestation_missing([], EVIDENCE) == []


def test_edge_applying_the_rule_twice_gives_the_same_results_as_once() -> None:
    results = [_v(INTOLERANCE, "not_met"), _v()]
    once = attestation_missing(results, EVIDENCE)
    assert attestation_missing(once, EVIDENCE) == once


def test_ac7_input_list_and_results_are_not_changed_and_a_new_list_is_returned() -> None:
    original = _v()
    results = [original]
    out = attestation_missing(results, EVIDENCE)
    assert results == [original]
    assert results[0].status == "not_met"
    assert out is not results


def test_ac7_lives_in_app_domain_as_a_plain_function() -> None:
    assert attestation_missing.__module__ == "app.domain.attestation"
    # Same inputs, same output: no hidden state between calls.
    assert attestation_missing([_v()], EVIDENCE) == attestation_missing([_v()], EVIDENCE)


def test_ac1_result_is_the_input_with_only_status_and_note_changed() -> None:
    original = _v()
    (out,) = attestation_missing([original], EVIDENCE)
    expected = replace(
        original,
        status="missing_evidence",
        verification_note=ATTESTATION_NOTE,
        verified=out.verified,  # Spec question: AC1 doesn't say whether `verified` changes
    )
    assert out == expected
