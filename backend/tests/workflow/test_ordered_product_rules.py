"""Task 27: product rules only for the ordered product.

A product rule (`product_criteria`) is written about non-preferred products (`applies_to_products`)
and names the preferred ones (`preferred_products`). It appears on a drug only when the ordered
code is in its `applies_to_products`. A preferred-product order gets no product-rule results and
one plain note instead. Synthetic patients, FakeLlm only.
"""

import copy
from pathlib import Path

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.llm.fake import FakeLlm
from app.domain.criteria import CriteriaSet
from app.registry.catalog import load_catalog
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import DrugResult
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from tests.workflow.conftest import (
    CRITERIA_DIR,
    Harness,
    Verdict,
    committed_criteria,
    order,
    patient,
    verdicts,
)

NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
DEMO3 = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
G7 = {
    "I.E": Verdict("met", [("dx-crc", "code.text")]),
    **{x: Verdict("not_met") for x in ("EIU-I.squamous-lung", "EIU-II", "EIU-IV")},
}
STAGE = ("dx-nsclc", "stage[0].summary.text")
HISTOLOGY = ("dx-nsclc", "extension[0].valueCodeableConcept.text")
DRIVERS = [(m, "valueCodeableConcept.text") for m in ("egfr", "alk", "ros1", "ret")]
PEMETREXED = ("mr-pemetrexed", "medicationCodeableConcept.text")
DEMO1_MET = {
    "II.U.1-stage": Verdict("met", [STAGE]),
    "II.U.1-drivers": Verdict("met", DRIVERS),
    "II.U.1.c": Verdict("met", [HISTOLOGY, PEMETREXED]),
    "I.B": Verdict("not_met"),
}
UHC_BEV_FILE = "uhc-oncology-medication--bevacizumab"
AETNA_BEV_FILE = "aetna-cpb-0685--bevacizumab"
PPC = {"PPC-intolerance", "PPC-attestation"}
CPS = {"CPS-avastin", "CPS-jobevne", "CPS-vegzelma", "CPS-zirabev"}
# A plain fragment of the AC2 note, used to find it among the drug's other notes.
NOTE_FRAGMENT = "preferred product"


def preferred_note(product: str) -> str:
    """Task 27 AC2: the note on a preferred-product order, word for word."""
    return (
        f"{product} is the insurer's preferred product, so the preferred-product rules don't apply"
    )


def _run(case_id: str, script: dict[str, list[object]], h: Harness | None = None):  # type: ignore[no-untyped-def]
    h = h or Harness(FakeLlm(script))  # type: ignore[arg-type]
    result = run_case(h.deps(), f"case-{case_id}", EhrOrderEvent.model_validate(order(case_id)))
    return result, h


def _bev(result: CaseRunResult) -> DrugResult:
    return next(d for d in result.drugs if d.drug_id == "bevacizumab")


def _product_ids(drug: DrugResult) -> set[str]:
    return {r.criterion_id for r in drug.results if drug.kinds.get(r.criterion_id) == "product"}


def _preferred_notes(drug: DrugResult) -> list[str]:
    return [n for n in drug.notes if NOTE_FRAGMENT in n]


def _prompt_text(h: Harness) -> str:
    return "\n".join(m.content for call in h.llm.calls for m in call.messages)


def _swapped_harness(
    case_id: str,
    old: str,
    new: str,
    script: dict[str, list[object]],
    criteria_dir: Path = CRITERIA_DIR,
) -> tuple[Harness, EhrOrderEvent]:
    """`case_id`'s chart and order with the product code `old` replaced by `new`."""
    bundle = copy.deepcopy(MockChart().get(patient(case_id)))
    for e in bundle["entry"]:
        r = e["resource"]
        if r["resourceType"] == "MedicationRequest":
            for coding in r["medicationCodeableConcept"]["coding"]:
                if coding["code"] == old:
                    coding["code"] = new

    class SwappedChart(MockChart):
        def get(self, patient_id: str) -> dict:  # type: ignore[type-arg, override]
            return bundle

    event = order(case_id)
    event["drugs"] = [
        {**d, "hcpcs": new} if d["hcpcs"] == old else d  # type: ignore[index]
        for d in event["drugs"]  # type: ignore[attr-defined]
    ]
    h = Harness(FakeLlm(script), criteria_dir=criteria_dir)  # type: ignore[arg-type]
    base = h.deps()
    chart = SwappedChart()

    def deps() -> WorkflowDeps:
        return WorkflowDeps(
            **{**base.__dict__, "chart": chart, "eligibility": MockEligibility(chart)}
        )

    h.deps = deps  # type: ignore[method-assign]
    return h, EhrOrderEvent.model_validate(event)


def _applies_to(file_stem: str) -> dict[str, tuple[str, ...]]:
    criteria: CriteriaSet = committed_criteria()[file_stem]
    return {p.id: tuple(p.applies_to_products) for p in criteria.product_criteria}


# ---- AC1: only the ordered product's rules


def test_ac1_every_product_result_is_a_rule_whose_applies_to_holds_the_ordered_code() -> None:
    runs = {
        "g14-uhc-mvasi": (
            _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})[0],
            UHC_BEV_FILE,
        ),
        "demo-3": (
            _run("demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})[0],
            UHC_BEV_FILE,
        ),
        "g7-policy-silent": (
            _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})[0],
            AETNA_BEV_FILE,
        ),
    }
    for name, (result, file_stem) in runs.items():
        bev = _bev(result)
        applies = _applies_to(file_stem)
        for cid in _product_ids(bev):
            assert bev.hcpcs in applies[cid], (name, cid, bev.hcpcs)


def test_ac1_uhc_avastin_order_g03_evaluates_both_ppc_rules_as_today() -> None:
    result, h = _run("demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})
    bev = _bev(result)
    assert bev.hcpcs == "J9035"
    assert _product_ids(bev) == PPC
    statuses = {r.criterion_id: r.status for r in bev.results}
    assert statuses["PPC-intolerance"] == "not_met"
    assert statuses["PPC-attestation"] == "missing_evidence"  # Task 29: no statement in the chart
    prompt = _prompt_text(h)
    assert "[PPC-intolerance]" in prompt and "[PPC-attestation]" in prompt  # asked of the model
    assert _preferred_notes(bev) == []  # Avastin is not a preferred product: no note
    assert result.status == "NOT_MET"


def test_ac1_aetna_avastin_order_evaluates_only_cps_avastin() -> None:
    spec = {**G7, "CPS-avastin": Verdict("not_met")}
    h, event = _swapped_harness(
        "g7-policy-silent",
        "Q5107",
        "J9035",
        {"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]},
    )
    result = run_case(h.deps(), "case-g7-avastin", event)
    bev = _bev(result)
    assert bev.hcpcs == "J9035"
    assert _product_ids(bev) == {"CPS-avastin"}
    assert {r.criterion_id: r.status for r in bev.results}["CPS-avastin"] == "not_met"
    prompt = _prompt_text(h)
    assert "[CPS-avastin]" in prompt
    for other in ("CPS-jobevne", "CPS-vegzelma", "CPS-zirabev"):
        assert other not in prompt
        assert other not in {r.criterion_id for r in bev.results}
    assert _preferred_notes(bev) == []


# ---- AC2: a preferred-product order gets a note, not rules


def test_ac2_uhc_mvasi_order_g14_has_no_ppc_results_and_one_note_naming_mvasi() -> None:
    result, h = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    bev = _bev(result)
    assert bev.hcpcs == "Q5107"
    ids = {r.criterion_id for r in bev.results}
    assert not ids & PPC, "a Mvasi order lists no rule written about the non-preferred products"
    assert _product_ids(bev) == set()
    assert "product" not in bev.kinds.values()
    assert bev.notes.count(preferred_note("Mvasi")) == 1
    assert len(_preferred_notes(bev)) == 1
    assert "PPC-" not in _prompt_text(h)  # never asked of the model either


def test_ac2_aetna_mvasi_order_g07_has_no_cps_results_and_one_note() -> None:
    result, h = _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})
    bev = _bev(result)
    assert bev.hcpcs == "Q5107"
    assert not {r.criterion_id for r in bev.results} & CPS
    assert _product_ids(bev) == set()
    assert bev.notes.count(preferred_note("Mvasi")) == 1
    assert "CPS-" not in _prompt_text(h)


def test_ac2_the_note_appears_once_however_many_rules_name_the_product_as_preferred() -> None:
    aetna = committed_criteria()[AETNA_BEV_FILE]
    naming_mvasi = [p.id for p in aetna.product_criteria if "Q5107" in p.preferred_products]
    assert len(naming_mvasi) == 4  # the premise: four Aetna rules name Mvasi as preferred
    result, _ = _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})
    assert len(_preferred_notes(_bev(result))) == 1


def test_ac2_the_product_name_in_the_note_comes_from_the_catalog() -> None:
    product = load_catalog().product_for_code("Q5107")
    assert product is not None
    result, _ = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    bev = _bev(result)
    assert bev.notes.count(preferred_note(product.name)) == 1
    assert product.name == "Mvasi"
    assert "Q5107" not in _preferred_notes(bev)[0]  # the product name, not the billing code


def test_ac2_a_code_in_one_rules_applies_to_and_anothers_preferred_gets_the_rule_and_no_note(
    tmp_path: Path,
) -> None:
    """Not in today's data: CPS-jobevne is changed (on a copy) to also name Zirabev (Q5118) as
    preferred, while CPS-zirabev applies to Q5118. A Zirabev order gets CPS-zirabev and no note."""
    criteria_dir = tmp_path / "criteria"
    criteria_dir.mkdir()
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if path.stem == AETNA_BEV_FILE:
            marker = "  - id: CPS-jobevne\n"
            head, tail = text.split(marker, 1)
            block, rest = tail.split("  - id:", 1)
            assert "    preferred_products: [Q5107, Q5126]\n" in block
            block = block.replace(
                "    preferred_products: [Q5107, Q5126]\n",
                "    preferred_products: [Q5107, Q5126, Q5118]\n",
            )
            text = head + marker + block + "  - id:" + rest
        (criteria_dir / path.name).write_text(text, encoding="utf-8")
    spec = {**G7, "CPS-zirabev": Verdict("not_met")}
    h, event = _swapped_harness(
        "g7-policy-silent",
        "Q5107",
        "Q5118",
        {"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]},
        criteria_dir=criteria_dir,
    )
    result = run_case(h.deps(), "case-g7-zirabev-overlap", event)
    bev = _bev(result)
    assert bev.hcpcs == "Q5118"
    assert _product_ids(bev) == {"CPS-zirabev"}  # the applies_to rule, evaluated by the model
    assert {r.criterion_id: r.status for r in bev.results}["CPS-zirabev"] == "not_met"
    assert "[CPS-zirabev]" in _prompt_text(h)
    assert "CPS-jobevne" not in {r.criterion_id for r in bev.results}
    assert _preferred_notes(bev) == []


# ---- AC3: a product no rule mentions


def test_ac3_a_criteria_set_with_no_product_rules_gets_no_product_results_and_no_note() -> None:
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(DEMO1_MET)]})
    pembro = next(d for d in result.drugs if d.drug_id == "pembrolizumab")
    assert committed_criteria()["aetna-cpb-0890--pembrolizumab"].product_criteria == ()
    assert _product_ids(pembro) == set()
    assert _preferred_notes(pembro) == []
    assert result.status == "READY_FOR_REVIEW"


def test_ac3_a_bevacizumab_product_no_rule_mentions_gets_no_product_results_and_no_note(
    tmp_path: Path,
) -> None:
    """On a copy of the criteria, Mvasi (Q5107) is taken out of every UHC rule's
    preferred_products, so no rule mentions it: no product results and no note."""
    criteria_dir = tmp_path / "criteria"
    criteria_dir.mkdir()
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if path.stem == UHC_BEV_FILE:
            assert text.count("    preferred_products: [Q5107]\n") == 2
            text = text.replace(
                "    preferred_products: [Q5107]\n", "    preferred_products: [Q5126]\n"
            )
        (criteria_dir / path.name).write_text(text, encoding="utf-8")
    h = Harness(FakeLlm({"criterion_eval": [verdicts(DSC)]}), criteria_dir=criteria_dir)  # type: ignore[arg-type]
    result, _ = _run("g14-uhc-mvasi", {}, h)
    bev = _bev(result)
    assert _product_ids(bev) == set()
    assert _preferred_notes(bev) == []


# ---- AC4: routing on the other criteria alone


def test_ac4_g14_reaches_ready_for_review_with_confidence_above_low() -> None:
    result, _ = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    bev = _bev(result)
    assert {r.criterion_id: r.status for r in bev.results} == {"DSC-crc": "met_fda_stand_in"}
    assert bev.confidence is not None
    assert bev.confidence.level != "low", bev.confidence
    assert bev.outcome == "READY_FOR_REVIEW"
    assert result.status == "READY_FOR_REVIEW"
    assert result.unconfirmed_stand_ins == 1  # the NCCN box is still required
    assert result.reasons == []  # the note is not a blocker in the case header


def test_ac4_g05_new_case_reaches_ready_for_review_with_confidence_above_low() -> None:
    """G05's new case: the changed regimen FOLFIRI + Mvasi on the demo-5 patient."""
    event = {
        **order("demo-5"),
        "event_id": "evt-demo-5-changed",
        "drugs": [{"hcpcs": c} for c in ("J9206", "J0640", "J9190", "Q5107")],
    }
    h = Harness(FakeLlm({"criterion_eval": [verdicts(DSC)]}))  # type: ignore[arg-type]
    result = run_case(h.deps(), "case-demo-5-changed", EhrOrderEvent.model_validate(event))
    bev = _bev(result)
    assert {r.criterion_id: r.status for r in bev.results} == {"DSC-crc": "met_fda_stand_in"}
    assert bev.notes.count(preferred_note("Mvasi")) == 1
    assert bev.confidence is not None
    assert bev.confidence.level != "low", bev.confidence
    assert bev.outcome == "READY_FOR_REVIEW"
    assert result.status == "READY_FOR_REVIEW"
    assert result.unconfirmed_stand_ins == 1


def test_ac4_g07_is_decided_on_its_other_criteria_alone() -> None:
    result, _ = _run("g7-policy-silent", {"criterion_eval": [verdicts(G7)]})
    bev = _bev(result)
    assert {r.criterion_id: r.status for r in bev.results} == {
        "I.E": "met",
        "EIU-I.squamous-lung": "not_met",
        "EIU-II": "not_met",
        "EIU-IV": "not_met",
    }
    assert bev.confidence is not None and bev.confidence.level != "low"
    assert result.status == "READY_FOR_REVIEW"


# ---- fail-safe paths still hold on a preferred-product order


def test_parse_failure_on_a_mvasi_order_goes_to_human_review_with_no_product_rules() -> None:
    result, _ = _run("g14-uhc-mvasi", {"criterion_eval": ["not json", "still not json"]})
    bev = _bev(result)
    assert bev.outcome == "NEEDS_HUMAN_REVIEW"
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert _product_ids(bev) == set()  # no "met" product results to lean on
    assert {r.criterion_id: r.status for r in bev.results} == {"DSC-crc": "unknown"}


def test_failed_citation_on_a_mvasi_order_is_unknown_and_human_review() -> None:
    bad = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")], policy_quote="not in the label")}
    result, _ = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(bad)]})
    bev = _bev(result)
    assert {r.criterion_id: r.status for r in bev.results} == {"DSC-crc": "unknown"}
    assert result.status == "NEEDS_HUMAN_REVIEW"
    assert bev.notes.count(preferred_note("Mvasi")) == 1  # the note doesn't depend on the outcome


def test_the_same_mvasi_order_run_twice_gives_the_note_once_each_time() -> None:
    first, _ = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    second, _ = _run("g14-uhc-mvasi", {"criterion_eval": [verdicts(DSC)]})
    for result in (first, second):
        assert len(_preferred_notes(_bev(result))) == 1
