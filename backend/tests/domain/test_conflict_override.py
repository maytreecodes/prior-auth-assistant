"""Task 26: conflicting biomarker results force Unknown on the rules they touch (pure domain).

Interface defined here (AC6): `app.domain.conflict_override.force_unknown_on_conflicts(results,
markers, conflicts) -> list[VerifiedResult]`.
- `results`: the drug's verified results, after the cascade and verification.
- `markers`: criterion id → the biomarkers its `evidence_needed` names (every tag of an `a|b`
  group included). Given for every criterion and exclusion result; a result whose id is not a key
  (a product rule) is never changed.
- `conflicts`: what `find_conflicts` returned for the chart.
"""

from app.domain.conflict_override import force_unknown_on_conflicts
from app.domain.conflicts import Conflict, find_conflicts
from app.domain.results import ChartCitation, PolicyCitation, VerifiedResult
from app.ports.chart import FhirBundle

TISSUE = "Observation/p-egfr-tissue"
LIQUID = "Observation/p-egfr-liquid"
EGFR_CONFLICT = Conflict("EGFR", (TISSUE, LIQUID))
EGFR_NOTE = "conflicting EGFR results in the chart"
POLICY = PolicyCitation(quote="no EGFR exon 19 deletions", document_id="doc", section="II.U.1")


def _chart(resource: str, quote: str = "value") -> ChartCitation:
    return ChartCitation(resource, "valueCodeableConcept.text", quote)


def _v(
    cid: str,
    status: str = "met",
    charts: tuple[ChartCitation, ...] = (),
    note: str = "verified",
    reasons: str = "the model's reasons",
) -> VerifiedResult:
    return VerifiedResult(
        criterion_id=cid,
        status=status,  # type: ignore[arg-type]
        verified=status in ("met", "met_fda_stand_in", "not_met"),
        structured_evidence=True,
        policy=POLICY,
        charts=charts,
        reasons=reasons,
        verification_note=note,
        caution=None,
    )


def _by_id(results: list[VerifiedResult]) -> dict[str, VerifiedResult]:
    return {r.criterion_id: r for r in results}


# ---- AC1: which rules ----------------------------------------------------------------------


def test_ac1_rule_naming_the_conflicting_biomarker_becomes_unknown() -> None:
    drivers = _v("drivers", charts=(_chart(TISSUE, "EGFR mutation not detected"),))
    (out,) = force_unknown_on_conflicts([drivers], {"drivers": {"EGFR", "ALK"}}, [EGFR_CONFLICT])
    assert out.status == "unknown"


def test_ac1_rule_naming_the_biomarker_without_citing_it_still_becomes_unknown() -> None:
    drivers = _v("drivers", charts=())
    (out,) = force_unknown_on_conflicts([drivers], {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert out.status == "unknown"


def test_ac1_edge_rule_citing_a_conflicting_observation_but_naming_another_biomarker_is_unknown() -> (
    None
):
    stage = _v("stage", charts=(_chart(LIQUID, "EGFR exon 19 deletion detected"),))
    (out,) = force_unknown_on_conflicts([stage], {"stage": {"ALK"}}, [EGFR_CONFLICT])
    assert out.status == "unknown"
    assert out.verification_note == EGFR_NOTE


def test_ac1_rule_citing_a_conflicting_observation_and_naming_no_biomarker_is_unknown() -> None:
    stage = _v("stage", charts=(_chart("Condition/p-dx", "Stage IV"), _chart(TISSUE)))
    (out,) = force_unknown_on_conflicts([stage], {"stage": set()}, [EGFR_CONFLICT])
    assert out.status == "unknown"
    assert out.verification_note == EGFR_NOTE


def test_ac1_edge_group_rule_where_only_one_member_of_the_group_conflicts_is_unknown() -> None:
    # evidence_needed "biomarker:EGFR|biomarker:ALK" → the caller passes both markers.
    alk_conflict = Conflict("ALK", ("Observation/p-alk-a", "Observation/p-alk-b"))
    rule = _v("group-rule")
    (out,) = force_unknown_on_conflicts([rule], {"group-rule": {"EGFR", "ALK"}}, [alk_conflict])
    assert out.status == "unknown"
    assert out.verification_note == "conflicting ALK results in the chart"


def test_ac1_edge_exclusion_naming_the_biomarker_becomes_unknown() -> None:
    exclusion = _v("EXCL-egfr", status="not_met", note="exclusion not found in the chart (absence)")
    (out,) = force_unknown_on_conflicts([exclusion], {"EXCL-egfr": {"EGFR"}}, [EGFR_CONFLICT])
    assert (out.status, out.verified) == ("unknown", False)
    assert out.verification_note == EGFR_NOTE


# ---- AC2: what Unknown looks like ----------------------------------------------------------


def test_ac2_met_answer_becomes_unknown_unverified_with_the_conflict_note() -> None:
    drivers = _v("drivers", charts=(_chart(TISSUE),))
    (out,) = force_unknown_on_conflicts([drivers], {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert out.status == "unknown"
    assert out.verified is False
    assert out.verification_note == EGFR_NOTE


def test_ac2_every_answer_kind_becomes_unknown() -> None:
    results = [
        _v("a", status="met"),
        _v("b", status="met_fda_stand_in"),
        _v("c", status="not_met"),
        _v("d", status="missing_evidence", note="model reported missing evidence"),
    ]
    markers = {cid: {"EGFR"} for cid in "abcd"}
    out = force_unknown_on_conflicts(results, markers, [EGFR_CONFLICT])
    assert [(r.criterion_id, r.status, r.verified) for r in out] == [
        ("a", "unknown", False),
        ("b", "unknown", False),
        ("c", "unknown", False),
        ("d", "unknown", False),
    ]
    assert {r.verification_note for r in out} == {EGFR_NOTE}


def test_ac2_edge_not_met_and_missing_evidence_on_an_affected_rule_are_still_unknown() -> None:
    out = force_unknown_on_conflicts(
        [_v("x", status="not_met"), _v("y", status="missing_evidence")],
        {"x": {"EGFR"}, "y": {"EGFR"}},
        [EGFR_CONFLICT],
    )
    assert [r.status for r in out] == ["unknown", "unknown"]


def test_ac2_edge_model_unknown_stays_unknown_and_takes_the_conflict_note() -> None:
    rule = _v("drivers", status="unknown", note="model reported unknown")
    (out,) = force_unknown_on_conflicts([rule], {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert (out.status, out.verified) == ("unknown", False)
    assert out.verification_note == EGFR_NOTE


def test_ac2_reasons_citations_and_caution_are_kept() -> None:
    charts = (_chart(TISSUE, "EGFR mutation not detected"), _chart("Observation/p-alk"))
    rule = VerifiedResult(
        criterion_id="drivers",
        status="met",
        verified=True,
        structured_evidence=True,
        policy=POLICY,
        charts=charts,
        reasons="EGFR not detected on tissue NGS",
        verification_note="verified",
        caution="reviewer caution",
    )
    (out,) = force_unknown_on_conflicts([rule], {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert out.reasons == "EGFR not detected on tissue NGS"
    assert out.charts == charts
    assert out.policy == POLICY
    assert out.caution == "reviewer caution"
    assert out.criterion_id == "drivers"


def test_ac2_product_results_are_not_touched() -> None:
    # A product rule is not a key of `markers`, even when it cites a conflicting Observation.
    product = _v("PPC-intolerance", charts=(_chart(TISSUE),))
    out = force_unknown_on_conflicts([product], {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert out == [product]


def test_ac2_input_results_are_not_changed() -> None:
    drivers = _v("drivers")
    given = [drivers]
    force_unknown_on_conflicts(given, {"drivers": {"EGFR"}}, [EGFR_CONFLICT])
    assert given == [drivers]
    assert drivers.status == "met"


# ---- AC3: only what the conflict touches ---------------------------------------------------


def test_ac3_rules_neither_naming_nor_citing_the_conflict_keep_their_status() -> None:
    results = [
        _v("drivers", charts=(_chart(TISSUE),)),
        _v("stage", charts=(_chart("Condition/p-dx", "Stage IV"),)),
        _v("I.B", status="not_met"),
    ]
    markers = {"drivers": {"EGFR"}, "stage": set(), "I.B": set()}
    out = _by_id(force_unknown_on_conflicts(results, markers, [EGFR_CONFLICT]))
    assert out["drivers"].status == "unknown"
    assert out["stage"] == results[1]
    assert out["I.B"] == results[2]


def test_ac3_conflict_in_a_biomarker_no_rule_uses_changes_nothing() -> None:
    results = [_v("drivers", charts=(_chart("Observation/p-alk"),)), _v("stage")]
    ros1 = Conflict("ROS1", ("Observation/p-ros1-a", "Observation/p-ros1-b"))
    out = force_unknown_on_conflicts(results, {"drivers": {"EGFR"}, "stage": set()}, [ros1])
    assert out == results


def test_ac3_result_order_is_kept() -> None:
    results = [_v("a"), _v("drivers"), _v("c")]
    out = force_unknown_on_conflicts(
        results, {"a": set(), "drivers": {"EGFR"}, "c": set()}, [EGFR_CONFLICT]
    )
    assert [r.criterion_id for r in out] == ["a", "drivers", "c"]


def test_ac1_rule_touched_by_two_conflicts_is_unknown_with_a_conflict_note() -> None:
    alk = Conflict("ALK", ("Observation/p-alk-a", "Observation/p-alk-b"))
    (out,) = force_unknown_on_conflicts(
        [_v("drivers")], {"drivers": {"EGFR", "ALK"}}, [EGFR_CONFLICT, alk]
    )
    assert (out.status, out.verified) == ("unknown", False)
    assert out.verification_note.startswith("conflicting ")
    assert out.verification_note.endswith(" results in the chart")


# ---- edge cases ----------------------------------------------------------------------------


def test_edge_no_conflict_returns_every_result_as_given() -> None:
    results = [_v("drivers"), _v("stage", status="not_met"), _v("x", status="unknown")]
    out = force_unknown_on_conflicts(results, {"drivers": {"EGFR"}, "stage": set()}, [])
    assert out == results
    assert all(a is b for a, b in zip(out, results, strict=True))


def test_edge_empty_results_list_gives_an_empty_list() -> None:
    assert force_unknown_on_conflicts([], {}, [EGFR_CONFLICT]) == []
    assert force_unknown_on_conflicts([], {"drivers": {"EGFR"}}, []) == []


def test_edge_mixed_single_result_counts_as_a_conflict() -> None:
    bundle: FhirBundle = {
        "resourceType": "Bundle",
        "entry": [
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "p-egfr",
                    "code": {"coding": [{"code": "EGFR"}]},
                    "valueCodeableConcept": {
                        "text": "EGFR exon 19 deletion detected; T790M not detected"
                    },
                }
            }
        ],
    }
    conflicts = find_conflicts(bundle, {"EGFR"})
    drivers = _v("drivers", charts=(_chart("Observation/p-egfr"),))
    (out,) = force_unknown_on_conflicts([drivers], {"drivers": {"EGFR"}}, conflicts)
    assert out.status == "unknown"
    assert out.verification_note == EGFR_NOTE
