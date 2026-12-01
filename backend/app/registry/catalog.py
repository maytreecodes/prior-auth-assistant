"""`config/payers.yaml`: payers, plans, drugs with HCPCS codes, documents, coverage (design §11),
and the regimens the custom-order simulation offers.

Validated on load: codes are well-formed and unique across drugs, and every cross-reference
(coverage → plan/drug/document, document → payer, regimen → product code) points at something
that exists.
"""

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.config import REPO_ROOT
from app.domain.criteria import CriteriaSet

DEFAULT_CATALOG_PATH = REPO_ROOT / "config" / "payers.yaml"
HCPCS_PATTERN = re.compile(r"^[A-Z]\d{4}$")
# Drug codes we handle are J (drugs) and Q (biosimilars and others) HCPCS Level II codes.
_DRUG_CODE = re.compile(r"^[JQ]\d{4}$")


class CatalogError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Plan(_Strict):
    id: str
    plan_type: Literal["commercial", "traditional_medicare"]
    name: str
    supported: bool
    payer_id: str = ""


class Payer(_Strict):
    id: str
    name: str
    plans: tuple[Plan, ...]


class Product(_Strict):
    name: str
    hcpcs: str
    biosimilar: bool = False
    branded: bool = False

    @field_validator("hcpcs")
    @classmethod
    def _code(cls, value: str) -> str:
        if not _DRUG_CODE.match(value):
            raise ValueError(f"malformed HCPCS drug code {value!r}")
        return value


class Drug(_Strict):
    id: str
    drug_class: str
    role: Literal["target", "backbone"]
    products: tuple[Product, ...] = Field(min_length=1)
    # The medicine itself, when one molecule is split into several catalog drugs (Keytruda and
    # Keytruda Qlex are both pembrolizumab). Unset → the drug id. Drift uses it to tell a new
    # product code for the same medicine from a new drug.
    molecule: str | None = None


class Document(_Strict):
    id: str
    file: str
    doc_type: Literal["criteria_policy", "pa_list", "cms_page", "fda_label", "preferred_drug_list"]
    format: Literal["html", "pdf", "spl_xml"]
    payer: str | None = None
    exclude_sections: tuple[str, ...] = ()
    include_sections: tuple[str, ...] = ()


class Coverage(_Strict):
    plan: str
    drug: str
    document: str


class Regimen(_Strict):
    """A regimen the custom-order simulation offers (Task 31): a name and its product codes."""

    name: str = Field(min_length=1)
    codes: tuple[str, ...]

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value  # "  " is not a name


class Catalog(_Strict):
    payers: tuple[Payer, ...]
    drugs: tuple[Drug, ...]
    documents: tuple[Document, ...]
    coverage: tuple[Coverage, ...] = ()
    regimens: tuple[Regimen, ...] = ()

    @field_validator("coverage", "regimens", mode="before")
    @classmethod
    def _empty_list(cls, value: object) -> object:
        return () if value is None else value  # an empty `coverage:` or `regimens:` key means none

    @property
    def plans(self) -> list[Plan]:
        return [
            p.model_copy(update={"payer_id": payer.id})
            for payer in self.payers
            for p in payer.plans
        ]

    def plan(self, plan_id: str) -> Plan:
        return next(p for p in self.plans if p.id == plan_id)

    def document(self, document_id: str) -> Document:
        return next(d for d in self.documents if d.id == document_id)

    def citable_by(self, document_id: str, payer: str) -> bool:
        """A criterion's `document` must be the same payer's own policy or preferred-drug list,
        never an FDA label (those are `fda_label_ref` stand-ins) or another payer's document."""
        doc = next((d for d in self.documents if d.id == document_id), None)
        return (
            doc is not None
            and doc.payer == payer
            and doc.doc_type in ("criteria_policy", "preferred_drug_list")
        )

    def uncitable_documents(self, criteria: CriteriaSet) -> list[str]:
        """The `document:` ids in a criteria file that it may not cite (see `citable_by`)."""
        cited = {c.document for c in criteria.all_criteria() if c.document}
        return sorted(d for d in cited if not self.citable_by(d, criteria.payer))

    def drug_for_code(self, code: str) -> Drug | None:
        normalised = code.strip().upper()
        return next((d for d in self.drugs for p in d.products if p.hcpcs == normalised), None)

    def product_for_code(self, code: str) -> Product | None:
        normalised = code.strip().upper()
        return next((p for d in self.drugs for p in d.products if p.hcpcs == normalised), None)

    def products_by_code(self) -> dict[str, str]:
        """Every product's HCPCS code → its product name, in catalog order."""
        return {p.hcpcs: p.name for d in self.drugs for p in d.products}

    def molecule_by_code(self) -> dict[str, str]:
        """Every product's HCPCS code → its molecule (or its drug id when no molecule is set)."""
        return {p.hcpcs: d.molecule or d.id for d in self.drugs for p in d.products}

    def covering_document(self, plan_id: str, drug_id: str) -> str | None:
        return next(
            (c.document for c in self.coverage if c.plan == plan_id and c.drug == drug_id), None
        )


def _check_unique(kind: str, values: list[str]) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise CatalogError(f"duplicate {kind} {value!r}")
        seen.add(value)


def _check_references(catalog: Catalog) -> None:
    _check_unique("payer id", [p.id for p in catalog.payers])
    _check_unique("plan id", [p.id for p in catalog.plans])
    _check_unique("drug id", [d.id for d in catalog.drugs])
    _check_unique("document id", [d.id for d in catalog.documents])
    _check_unique("coverage entry", [f"{c.plan} × {c.drug}" for c in catalog.coverage])
    payer_ids = {p.id for p in catalog.payers}
    plan_ids = {p.id for p in catalog.plans}
    drug_ids = {d.id for d in catalog.drugs}
    doc_ids = {d.id for d in catalog.documents}
    seen: dict[str, str] = {}
    for drug in catalog.drugs:
        for product in drug.products:
            if product.hcpcs in seen:
                raise CatalogError(
                    f"HCPCS {product.hcpcs} appears twice ({seen[product.hcpcs]} and {drug.id})"
                )
            seen[product.hcpcs] = drug.id
    for doc in catalog.documents:
        if doc.payer is not None and doc.payer not in payer_ids:
            raise CatalogError(f"document {doc.id} names unknown payer {doc.payer!r}")
    for cov in catalog.coverage:
        for kind, value, known in (
            ("plan", cov.plan, plan_ids),
            ("drug", cov.drug, drug_ids),
            ("document", cov.document, doc_ids),
        ):
            if value not in known:
                raise CatalogError(f"coverage names unknown {kind} {value!r}")
    all_product_codes = set(seen)  # every HCPCS code in drugs:
    _check_regimens(catalog.regimens, all_product_codes)


def _check_regimens(regimens: tuple[Regimen, ...], product_codes: set[str]) -> None:
    names: set[str] = set()
    for regimen in regimens:
        where = f"regimen {regimen.name!r}"
        if regimen.name in names:
            raise CatalogError(f"duplicate {where}")
        names.add(regimen.name)
        if not regimen.codes:
            raise CatalogError(f"{where} has no codes")
        codes: set[str] = set()
        for code in regimen.codes:
            if code in codes:
                raise CatalogError(f"{where} lists {code} twice")
            if code not in product_codes:
                raise CatalogError(f"{where} names {code}, which is not a product in drugs:")
            codes.add(code)


def load_catalog(path: Path = DEFAULT_CATALOG_PATH) -> Catalog:
    if not path.is_file():
        raise CatalogError(f"catalog file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        catalog = Catalog.model_validate(data)
    except (yaml.YAMLError, ValidationError) as exc:
        raise CatalogError(f"invalid catalog {path.name}: {exc}") from None
    _check_references(catalog)
    return catalog
