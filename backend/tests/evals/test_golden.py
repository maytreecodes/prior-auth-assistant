"""Task 13 AC1: the golden set states its expected outcomes, and a case file without one is
rejected. The committed files are checked against the data they were derived from."""

import json
from pathlib import Path

import pytest
import yaml

from app.config import REPO_ROOT
from app.domain.criteria import CriteriaSet, criteria_file_name
from app.domain.state_machine import CaseStatus
from app.registry.catalog import load_catalog
from evals.golden import GoldenCase, GoldenError, load_golden

GOLDEN_DIR = REPO_ROOT / "evals" / "golden"
INDEX = json.loads((REPO_ROOT / "data/patients/build/index.json").read_text(encoding="utf-8"))
CRITERION_STATUSES = {"met", "met_fda_stand_in", "not_met", "missing_evidence", "unknown"}


def _committed() -> list[GoldenCase]:
    return load_golden(GOLDEN_DIR)


def _criterion_ids(plan: str, hcpcs: str) -> set[str]:
    """The criterion ids of the drug's own criteria file: code → drug id (catalog), then the
    plan's covering document for that drug (config/payers.yaml)."""
    catalog = load_catalog()
    drug = catalog.drug_for_code(hcpcs)
    assert drug is not None, f"{hcpcs} is not a catalog drug but has criteria"
    document = catalog.covering_document(plan, drug.id)
    assert document is not None, f"no {plan} document covers {drug.id}"
    path = REPO_ROOT / "data" / "criteria" / criteria_file_name(document, drug.id)
    criteria = CriteriaSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return {c.id for c in criteria.all_criteria()}


def _ordered_codes(scenario: str) -> list[str]:
    overlay = yaml.safe_load(
        (REPO_ROOT / "data/patients/overlays" / f"{scenario}.yaml").read_text(encoding="utf-8")
    )
    return [d["hcpcs"] for d in overlay["order"]["drugs"]]


# ---- the committed golden set


def test_ac1_every_committed_golden_file_loads_and_ids_g01_to_g15_are_present() -> None:
    cases = _committed()
    assert [c.id for c in cases] == [f"G{n:02d}" for n in range(1, 16)]  # sorted by id
    assert sorted(p.stem for p in GOLDEN_DIR.glob("*.yaml")) == [c.id for c in cases]


def test_ac1_every_case_states_its_path_and_a_known_scenario() -> None:
    for case in _committed():
        assert CaseStatus(case.expected.status), case.id
        assert case.scenario in INDEX, case.id
        assert case.title.strip(), case.id
        assert case.notes.strip(), case.id  # where the expectation comes from


def test_ac1_demo_cases_are_g01_to_g05_in_order() -> None:
    by_id = {c.id: c for c in _committed()}
    assert [by_id[f"G0{n}"].scenario for n in range(1, 6)] == [f"demo-{n}" for n in range(1, 6)]


def test_ac1_per_drug_pa_and_per_criterion_statuses_are_stated_and_real() -> None:
    for case in _committed():
        plan = INDEX[case.scenario]["plan"]
        for drug in case.expected.drugs:
            assert drug.pa_required in (True, False, None), (case.id, drug.hcpcs)
            known = _criterion_ids(plan, drug.hcpcs) if drug.criteria else set()
            for cid, status in drug.criteria.items():
                assert cid in known, (case.id, drug.hcpcs, cid)  # from that drug's own file
                assert status in CRITERION_STATUSES, (case.id, cid)


def test_ac1_order_cases_list_every_ordered_drug() -> None:
    for case in _committed():
        if case.kind == "drift" or not case.expected.drugs:
            continue
        assert sorted(d.hcpcs for d in case.expected.drugs) == sorted(
            _ordered_codes(case.scenario)
        ), case.id


def test_ac1_drift_and_duplicate_cases_carry_their_expectations() -> None:
    by_id = {c.id: c for c in _committed()}
    for cid in ("G05", "G06"):
        case = by_id[cid]
        assert case.kind == "drift"
        assert case.expected.drift is not None and case.expected.drift.drift is True
        assert sorted(case.expected.drift.new_codes) == sorted(d.hcpcs for d in case.expected.drugs)
        assert case.expected.drift.citation_contains.strip()
    g13 = by_id["G13"]
    assert g13.kind == "duplicate"
    assert g13.expected.duplicate is not None and g13.expected.duplicate.cases_created == 1


def test_ac1_cases_built_to_test_unknown_are_flagged() -> None:
    flagged = {c.id for c in _committed() if c.tests_unknown}
    assert flagged == {"G07", "G08", "G09", "G10"}


# ---- rejected files

VALID = """\
id: {id}
title: "Synthetic case"
kind: order
scenario: demo-1
tests_unknown: false
expected:
  status: READY_FOR_REVIEW
  drugs:
    - hcpcs: J9271
      pa_required: true
      criteria:
        II.U.1-stage: met
notes: "synthetic"
"""


def _write(directory: Path, name: str, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_valid_tmp_file_loads(tmp_path: Path) -> None:
    _write(tmp_path, "G02.yaml", VALID.format(id="G02"))
    _write(tmp_path, "G01.yaml", VALID.format(id="G01"))
    cases = load_golden(tmp_path)
    assert [c.id for c in cases] == ["G01", "G02"]
    drug = cases[0].expected.drugs[0]
    assert (drug.hcpcs, drug.pa_required, drug.criteria) == ("J9271", True, {"II.U.1-stage": "met"})


BAD = {
    "missing-status": VALID.replace("  status: READY_FOR_REVIEW\n", ""),
    "missing-expected": VALID.split("expected:")[0] + 'notes: "x"\n',
    "unknown-status": VALID.replace("READY_FOR_REVIEW", "PROBABLY_FINE"),
    "unknown-criterion-status": VALID.replace("II.U.1-stage: met", "II.U.1-stage: probably"),
    "pa-not-a-bool": VALID.replace("pa_required: true", "pa_required: maybe"),
    "extra-field": VALID.replace("tests_unknown: false\n", "tests_unknown: false\nconfidence: 1\n"),
    "unknown-kind": VALID.replace("kind: order", "kind: guess"),
    "drift-without-drift": VALID.replace("kind: order", "kind: drift"),
    "duplicate-without-duplicate": VALID.replace("kind: order", "kind: duplicate"),
    "not-yaml": "id: G01\nexpected: [unclosed\n",
    "empty-file": "",
}


@pytest.mark.parametrize("text", list(BAD.values()), ids=list(BAD))
def test_ac1_an_invalid_case_file_is_rejected_naming_the_file(tmp_path: Path, text: str) -> None:
    _write(tmp_path, "G01.yaml", text.replace("{id}", "G01"))
    with pytest.raises(GoldenError, match="G01.yaml"):
        load_golden(tmp_path)


def test_ac1_an_id_that_does_not_match_the_file_name_is_rejected(tmp_path: Path) -> None:
    _write(tmp_path, "G02.yaml", VALID.format(id="G03"))
    with pytest.raises(GoldenError, match="G02.yaml"):
        load_golden(tmp_path)


def test_ac1_one_bad_file_among_good_ones_is_named(tmp_path: Path) -> None:
    _write(tmp_path, "G01.yaml", VALID.format(id="G01"))
    _write(tmp_path, "G02.yaml", VALID.format(id="G02").replace("  status: READY_FOR_REVIEW\n", ""))
    with pytest.raises(GoldenError, match="G02.yaml"):
        load_golden(tmp_path)
