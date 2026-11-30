import pytest

from app.config import Thresholds, load_settings
from app.domain.confidence import ConfidenceInputs, score_confidence
from app.domain.conflicts import find_conflicts
from app.domain.results import VerifiedResult
from app.domain.routing import DrugInputs, drug_outcome, route_case

T = load_settings(env={}).confidence  # the committed thresholds from config/settings.yaml


def _v(status: str, structured: bool = True, criterion_id: str = "c") -> VerifiedResult:
    return VerifiedResult(
        criterion_id=criterion_id,
        status=status,  # type: ignore[arg-type]
        verified=status != "unknown",
        structured_evidence=structured,
        policy=None,
        charts=(),
        reasons="",
        verification_note="",
    )


# ---- confidence (design §9)


def test_all_structured_and_verified_is_high() -> None:
    c = score_confidence(ConfidenceInputs(results=[_v("met"), _v("met")]), T)
    assert c.level == "high"
    assert c.score == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("inputs", "reason_word"),
    [
        (ConfidenceInputs(results=[_v("met"), _v("met", structured=False)]), "free-text"),
        (ConfidenceInputs(results=[_v("met_fda_stand_in")]), "FDA-label stand-in"),
        (ConfidenceInputs(results=[], pa_absence=True), "absence"),
    ],
)
def test_medium_conditions(inputs: ConfidenceInputs, reason_word: str) -> None:
    c = score_confidence(inputs, T)
    assert c.level == "medium"
    assert any(reason_word in r for r in c.reasons)


@pytest.mark.parametrize(
    "inputs",
    [
        ConfidenceInputs(results=[_v("met")], parse_retry=True),
        ConfidenceInputs(results=[_v("met")], conflicting_evidence=True),
        ConfidenceInputs(results=[_v("met")], model_self_rating="low"),
    ],
)
def test_low_conditions(inputs: ConfidenceInputs) -> None:
    assert score_confidence(inputs, T).level == "low"


def test_model_self_rating_only_ever_lowers() -> None:
    high = score_confidence(ConfidenceInputs(results=[_v("met")], model_self_rating="high"), T)
    medium = score_confidence(ConfidenceInputs(results=[_v("met")], model_self_rating="medium"), T)
    assert high.level == "high"
    assert medium.level == "medium"


def test_score_is_clamped_and_thresholds_cap_the_level() -> None:
    inputs = ConfidenceInputs(
        results=[_v("met", structured=False)] * 3,
        parse_retry=True,
        conflicting_evidence=True,
        model_self_rating="low",
        pa_absence=True,
    )
    c = score_confidence(inputs, T)
    assert 0.0 <= c.score <= 1.0
    strict = Thresholds(high=0.99, medium=0.98)
    assert (
        score_confidence(
            ConfidenceInputs(results=[_v("met"), _v("met", structured=False)]), strict
        ).level
        == "low"
    )


def test_unresolved_criteria_lower_the_score() -> None:
    c = score_confidence(ConfidenceInputs(results=[_v("met"), _v("unknown")]), T)
    assert c.score == pytest.approx(0.5)
    assert c.level != "high"


# ---- conflicting chart evidence (golden G8)


def _obs(oid: str, marker: str, value: str) -> dict:  # type: ignore[type-arg]
    return {
        "resource": {
            "resourceType": "Observation",
            "id": oid,
            "code": {"coding": [{"code": marker}]},
            "valueCodeableConcept": {"text": value},
        }
    }


def test_disagreeing_biomarker_results_are_a_conflict() -> None:
    bundle = {
        "entry": [
            _obs("a", "EGFR", "EGFR mutation not detected"),
            _obs("b", "EGFR", "EGFR exon 19 deletion detected"),
        ]
    }
    (conflict,) = find_conflicts(bundle)
    assert conflict.biomarker == "EGFR"
    assert set(conflict.resources) == {"Observation/a", "Observation/b"}


def test_agreeing_results_or_different_markers_are_not_conflicts() -> None:
    bundle = {
        "entry": [
            _obs("a", "EGFR", "EGFR mutation not detected"),
            _obs("b", "EGFR", "No EGFR mutation detected"),
            _obs("c", "ALK", "ALK rearrangement detected"),
        ]
    }
    assert find_conflicts(bundle) == []


# ---- per-drug outcome and case routing (design §8)


def _drug(results: list[VerifiedResult], **kw: object) -> DrugInputs:
    return DrugInputs(pa_required=kw.pop("pa_required", True), criteria=results, **kw)  # type: ignore[arg-type]


def test_no_pa_required() -> None:
    assert drug_outcome(_drug([], pa_required=False), "high") == "NO_PA_REQUIRED"


def test_all_met_is_ready_and_stand_in_counts_as_met() -> None:
    assert drug_outcome(_drug([_v("met"), _v("met_fda_stand_in")]), "medium") == "READY_FOR_REVIEW"


def test_not_met_wins_over_missing() -> None:
    assert drug_outcome(_drug([_v("not_met"), _v("missing_evidence")]), "high") == "NOT_MET"


def test_exclusion_hit_is_not_met() -> None:
    assert drug_outcome(_drug([_v("met")], exclusions=[_v("met")]), "high") == "NOT_MET"


def test_exclusion_cleared_is_fine() -> None:
    assert (
        drug_outcome(_drug([_v("met")], exclusions=[_v("not_met")]), "high") == "READY_FOR_REVIEW"
    )


def test_unknown_exclusion_needs_human_review() -> None:
    assert (
        drug_outcome(_drug([_v("met")], exclusions=[_v("unknown")]), "high") == "NEEDS_HUMAN_REVIEW"
    )


def test_missing_evidence_is_needs_docs() -> None:
    assert drug_outcome(_drug([_v("met"), _v("missing_evidence")]), "high") == "NEEDS_DOCS"


@pytest.mark.parametrize(
    ("drug", "level"),
    [
        (_drug([_v("met"), _v("unknown")]), "high"),
        (_drug([_v("met")]), "low"),
        (_drug([]), "high"),  # PA required but nothing evaluated
    ],
)
def test_human_review_cases(drug: DrugInputs, level: str) -> None:
    assert drug_outcome(drug, level) == "NEEDS_HUMAN_REVIEW"  # type: ignore[arg-type]


@pytest.mark.parametrize("flag", ["parse_failure", "conflicting_evidence", "unsupported"])
def test_fail_safe_signals_win_even_over_not_met(flag: str) -> None:
    # Proposal: a result we can't trust (parse failure, conflicting chart data, unsupported
    # payer/drug) must not be presented as a confident "Not met" (golden G8, G9, G10).
    drug = _drug([_v("not_met")], **{flag: True})
    assert drug_outcome(drug, "high") == "NEEDS_HUMAN_REVIEW"


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        (["READY_FOR_REVIEW", "NO_PA_REQUIRED"], "READY_FOR_REVIEW"),
        (["NO_PA_REQUIRED", "NO_PA_REQUIRED"], "NO_PA_REQUIRED"),
        (["READY_FOR_REVIEW", "NEEDS_DOCS"], "NEEDS_DOCS"),
        (["NEEDS_DOCS", "NOT_MET"], "NOT_MET"),
        (["NOT_MET", "NEEDS_HUMAN_REVIEW", "READY_FOR_REVIEW"], "NEEDS_HUMAN_REVIEW"),
        ([], "NEEDS_HUMAN_REVIEW"),
    ],
)
def test_case_takes_the_most_cautious_drug_outcome(outcomes: list[str], expected: str) -> None:
    assert route_case(outcomes) == expected  # type: ignore[arg-type]


def test_mixed_values_in_one_result_are_ambiguous_and_flagged() -> None:
    bundle = {"entry": [_obs("a", "EGFR", "EGFR exon 19 deletion detected; T790M not detected")]}
    (conflict,) = find_conflicts(bundle)
    assert conflict.biomarker == "EGFR"


def test_conflicts_can_be_limited_to_the_markers_a_criterion_uses() -> None:
    bundle = {
        "entry": [
            _obs("a", "ALK", "ALK not detected"),
            _obs("b", "ALK", "ALK rearrangement detected"),
        ]
    }
    assert find_conflicts(bundle, markers={"EGFR"}) == []
    assert len(find_conflicts(bundle, markers={"ALK"})) == 1


def test_g8_committed_patient_conflict_routes_to_human_review() -> None:
    import json

    from app.config import REPO_ROOT

    build = REPO_ROOT / "data" / "patients" / "build"
    pid = json.loads((build / "index.json").read_text(encoding="utf-8"))["g8-conflicting-egfr"][
        "patient_id"
    ]
    bundle = json.loads((build / f"{pid}.json").read_text(encoding="utf-8"))
    conflicts = find_conflicts(bundle, markers={"EGFR", "ALK", "ROS1", "RET"})
    assert [c.biomarker for c in conflicts] == ["EGFR"]
    confidence = score_confidence(
        ConfidenceInputs(results=[_v("not_met")], conflicting_evidence=True), T
    )
    assert confidence.level == "low"
    drug = _drug([_v("not_met")], conflicting_evidence=bool(conflicts))
    assert drug_outcome(drug, confidence.level) == "NEEDS_HUMAN_REVIEW"


def test_case_routing_follows_the_priority_for_every_combination() -> None:
    import itertools

    from app.domain.routing import PRIORITY

    for n in (1, 2, 3):
        for combo in itertools.product(PRIORITY, repeat=n):
            expected = min(combo, key=PRIORITY.index)
            assert route_case(list(combo)) == expected
