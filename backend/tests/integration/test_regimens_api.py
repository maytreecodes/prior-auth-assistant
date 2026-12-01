"""Task 31 AC3: `GET /simulation/regimens` serves the config regimens, read-only, with no acting
user (like `/simulation/scenarios`). The API loads the catalog at startup into
`app.state.catalog`; tests swap in a tmp catalog there to try other configs."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.registry.catalog import Catalog, load_catalog

pytestmark = pytest.mark.integration

ME = {"X-Acting-User": "maitri"}

TODAYS_REGIMENS = [
    {
        "name": "Carboplatin + pemetrexed + Keytruda",
        "codes": ["J9045", "J9305", "J9271"],
        "products": [
            {"hcpcs": "J9045", "name": "carboplatin"},
            {"hcpcs": "J9305", "name": "pemetrexed"},
            {"hcpcs": "J9271", "name": "Keytruda"},
        ],
    },
    {
        "name": "Keytruda alone",
        "codes": ["J9271"],
        "products": [{"hcpcs": "J9271", "name": "Keytruda"}],
    },
    {
        "name": "FOLFOX + Mvasi",
        "codes": ["J9263", "J0640", "J9190", "Q5107"],
        "products": [
            {"hcpcs": "J9263", "name": "oxaliplatin"},
            {"hcpcs": "J0640", "name": "leucovorin"},
            {"hcpcs": "J9190", "name": "fluorouracil"},
            {"hcpcs": "Q5107", "name": "Mvasi"},
        ],
    },
    {
        "name": "FOLFIRI + Mvasi",
        "codes": ["J9206", "J0640", "J9190", "Q5107"],
        "products": [
            {"hcpcs": "J9206", "name": "irinotecan"},
            {"hcpcs": "J0640", "name": "leucovorin"},
            {"hcpcs": "J9190", "name": "fluorouracil"},
            {"hcpcs": "Q5107", "name": "Mvasi"},
        ],
    },
]

SMALL_CATALOG = """
payers:
  - id: aetna
    name: Aetna
    plans: [{id: aetna-commercial, plan_type: commercial, name: Aetna Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}, {name: Keytruda Qlex, hcpcs: J9277}]
  - id: carboplatin
    drug_class: chemo
    role: backbone
    products: [{name: carboplatin, hcpcs: J9045}]
documents:
  - {id: aetna-cpb-0890, file: a.html, payer: aetna, doc_type: criteria_policy, format: html}
"""


def _use_catalog(client: TestClient, tmp_path: Path, text: str) -> None:
    path = tmp_path / "payers.yaml"
    path.write_text(text, encoding="utf-8")
    client.app.state.catalog = load_catalog(path)  # type: ignore[attr-defined]


def test_ac3_api_loads_the_catalog_at_startup(client: TestClient) -> None:
    catalog = client.app.state.catalog  # type: ignore[attr-defined]
    assert isinstance(catalog, Catalog)
    assert [r.name for r in catalog.regimens] == [r["name"] for r in TODAYS_REGIMENS]


def test_ac3_endpoint_returns_todays_regimens_in_config_order(client: TestClient) -> None:
    response = client.get("/simulation/regimens")
    assert response.status_code == 200
    assert response.json() == TODAYS_REGIMENS


def test_ac3_each_regimen_has_name_codes_and_products(client: TestClient) -> None:
    response = client.get("/simulation/regimens")
    assert response.status_code == 200
    for regimen in response.json():
        assert set(regimen) == {"name", "codes", "products"}, regimen["name"]
        assert [p["hcpcs"] for p in regimen["products"]] == regimen["codes"], regimen["name"]
        for product in regimen["products"]:
            assert set(product) == {"hcpcs", "name"}, regimen["name"]
            assert product["name"], (regimen["name"], product["hcpcs"])


def test_ac3_endpoint_follows_config_order_and_catalog_names(
    client: TestClient, tmp_path: Path
) -> None:
    _use_catalog(
        client,
        tmp_path,
        SMALL_CATALOG
        + "regimens:\n"
        + "  - {name: Zeta Qlex alone, codes: [J9277]}\n"
        + "  - {name: Alpha carboplatin + Keytruda, codes: [J9045, J9271]}\n",
    )
    assert client.get("/simulation/regimens").json() == [
        {
            "name": "Zeta Qlex alone",
            "codes": ["J9277"],
            "products": [{"hcpcs": "J9277", "name": "Keytruda Qlex"}],
        },
        {
            "name": "Alpha carboplatin + Keytruda",
            "codes": ["J9045", "J9271"],
            "products": [
                {"hcpcs": "J9045", "name": "carboplatin"},
                {"hcpcs": "J9271", "name": "Keytruda"},
            ],
        },
    ]


def test_edge_no_regimens_section_returns_empty_list(client: TestClient, tmp_path: Path) -> None:
    _use_catalog(client, tmp_path, SMALL_CATALOG)
    response = client.get("/simulation/regimens")
    assert response.status_code == 200
    assert response.json() == []


def test_ac3_needs_no_acting_user(client: TestClient) -> None:
    response = client.get("/simulation/regimens")  # no X-Acting-User header
    assert response.status_code == 200
    assert response.json()


def test_ac3_unknown_acting_user_header_is_ignored(client: TestClient) -> None:
    response = client.get("/simulation/regimens", headers={"X-Acting-User": "nobody"})
    assert response.status_code == 200


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_ac3_endpoint_is_read_only(client: TestClient, method: str) -> None:
    response = client.request(method.upper(), "/simulation/regimens", headers=ME, json={})
    assert response.status_code == 405


def test_ac3_repeated_reads_return_the_same_list(client: TestClient) -> None:
    first = client.get("/simulation/regimens").json()
    second = client.get("/simulation/regimens").json()
    assert first == second == TODAYS_REGIMENS
