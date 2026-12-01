"""Task 31: the custom-order regimens live in `config/payers.yaml` under `regimens:` and are
validated when the catalog loads (AC1, AC2)."""

from pathlib import Path

import pytest

from app.registry.catalog import CatalogError, load_catalog

BASE = """
payers:
  - id: aetna
    name: Aetna
    plans: [{id: aetna-commercial, plan_type: commercial, name: Aetna Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}]
  - id: carboplatin
    drug_class: chemo
    role: backbone
    products: [{name: carboplatin, hcpcs: J9045}]
  - id: pemetrexed
    drug_class: chemo
    role: backbone
    products: [{name: pemetrexed, hcpcs: J9305}]
documents:
  - {id: aetna-cpb-0890, file: a.html, payer: aetna, doc_type: criteria_policy, format: html}
coverage:
  - {plan: aetna-commercial, drug: pembrolizumab, document: aetna-cpb-0890}
"""

GOOD_REGIMENS = """
regimens:
  - name: Carboplatin + pemetrexed + Keytruda
    codes: [J9045, J9305, J9271]
  - name: Keytruda alone
    codes: [J9271]
"""

# Today's four regimens, in today's order (copied from the hard-coded REGIMENS in
# frontend/src/features/shell/SimulateOrderDialog.tsx before Task 31).
TODAYS_REGIMENS = [
    ("Carboplatin + pemetrexed + Keytruda", ["J9045", "J9305", "J9271"]),
    ("Keytruda alone", ["J9271"]),
    ("FOLFOX + Mvasi", ["J9263", "J0640", "J9190", "Q5107"]),
    ("FOLFIRI + Mvasi", ["J9206", "J0640", "J9190", "Q5107"]),
]


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "payers.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _regimens(*entries: tuple[str, list[str]]) -> str:
    lines = ["regimens:"]
    for name, codes in entries:
        lines.append(f"  - name: {name}")
        lines.append(f"    codes: [{', '.join(codes)}]")
    return "\n".join(lines) + "\n"


# AC1: config holds the regimens, in config order.


def test_ac1_regimens_load_with_name_and_codes_in_config_order(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, BASE + GOOD_REGIMENS))
    assert [(r.name, list(r.codes)) for r in catalog.regimens] == [
        ("Carboplatin + pemetrexed + Keytruda", ["J9045", "J9305", "J9271"]),
        ("Keytruda alone", ["J9271"]),
    ]


def test_ac1_real_config_has_todays_four_regimens_in_todays_order() -> None:
    catalog = load_catalog()
    assert [(r.name, list(r.codes)) for r in catalog.regimens] == TODAYS_REGIMENS


def test_ac1_every_real_regimen_code_is_a_catalog_product() -> None:
    catalog = load_catalog()
    for regimen in catalog.regimens:
        for code in regimen.codes:
            assert catalog.product_for_code(code) is not None, (regimen.name, code)


# Edge: no `regimens:` section means no regimens, not an error.


def test_edge_missing_regimens_section_loads_as_empty(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, BASE))
    assert list(catalog.regimens) == []


def test_edge_empty_regimens_list_loads_as_empty(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, BASE + "regimens: []\n"))
    assert list(catalog.regimens) == []


# AC2: a bad entry fails loudly, naming the regimen. Each test first loads the same catalog with
# the entry fixed, so the failure is caused by the bad entry alone.


def _assert_rejected(tmp_path: Path, good: str, bad: str, *needles: str) -> None:
    load_catalog(_write(tmp_path, BASE + good))
    with pytest.raises(CatalogError) as exc:
        load_catalog(_write(tmp_path, BASE + bad))
    for needle in needles:
        assert needle in str(exc.value), (needle, str(exc.value))


def test_ac2_unknown_code_fails_naming_the_regimen_and_the_code(tmp_path: Path) -> None:
    _assert_rejected(
        tmp_path,
        _regimens(("Keytruda alone", ["J9271"]), ("Mystery combo", ["J9045", "J9305"])),
        _regimens(("Keytruda alone", ["J9271"]), ("Mystery combo", ["J9045", "J9999"])),
        "Mystery combo",
        "J9999",
    )


def test_ac2_code_of_a_drug_not_in_drugs_fails(tmp_path: Path) -> None:
    # J9035 (Avastin) is a real product in the full config, but not in this catalog's `drugs:`.
    _assert_rejected(
        tmp_path,
        _regimens(("Avastin alone", ["J9271"])),
        _regimens(("Avastin alone", ["J9035"])),
        "Avastin alone",
        "J9035",
    )


def test_ac2_duplicate_regimen_name_fails_naming_the_regimen(tmp_path: Path) -> None:
    _assert_rejected(
        tmp_path,
        _regimens(("Keytruda alone", ["J9271"]), ("Carboplatin alone", ["J9045"])),
        _regimens(("Keytruda alone", ["J9271"]), ("Keytruda alone", ["J9045"])),
        "Keytruda alone",
    )


def test_ac2_empty_codes_list_fails_naming_the_regimen(tmp_path: Path) -> None:
    _assert_rejected(
        tmp_path,
        _regimens(("Nothing at all", ["J9271"])),
        "regimens:\n  - name: Nothing at all\n    codes: []\n",
        "Nothing at all",
    )


def test_ac2_duplicate_code_in_a_regimen_fails_naming_the_regimen_and_code(
    tmp_path: Path,
) -> None:
    _assert_rejected(
        tmp_path,
        _regimens(("Double Keytruda", ["J9271", "J9045", "J9305"])),
        _regimens(("Double Keytruda", ["J9271", "J9045", "J9271"])),
        "Double Keytruda",
        "J9271",
    )


def test_ac2_regimen_without_a_name_fails(tmp_path: Path) -> None:
    _assert_rejected(
        tmp_path,
        "regimens:\n  - name: Named\n    codes: [J9271]\n",
        "regimens:\n  - codes: [J9271]\n",
    )


def test_ac2_regimen_without_codes_fails(tmp_path: Path) -> None:
    _assert_rejected(
        tmp_path,
        "regimens:\n  - name: No codes key\n    codes: [J9271]\n",
        "regimens:\n  - name: No codes key\n",
    )


def test_ac2_one_bad_regimen_fails_the_whole_load(tmp_path: Path) -> None:
    # Fails loudly: a bad regimen is never silently dropped while the good ones are served.
    _assert_rejected(
        tmp_path,
        _regimens(("Keytruda alone", ["J9271"]), ("Broken", ["J9045"])),
        _regimens(("Keytruda alone", ["J9271"]), ("Broken", ["Q9999"])),
        "Broken",
    )
