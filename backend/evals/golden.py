"""Golden cases: the expected outcome of each synthetic case, written before any prompt tuning
(Task 13 AC1). One YAML file per case in `evals/golden/` at the repo root (G01–G15)."""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.domain.state_machine import CaseStatus

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "evals" / "golden"

ExpectedCriterion = Literal["met", "met_fda_stand_in", "not_met", "missing_evidence", "unknown"]


class GoldenError(Exception):
    """A golden file is missing, unreadable or incomplete. The message names the file."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExpectedDrug(_Strict):
    hcpcs: str = Field(min_length=1)
    pa_required: bool | None  # None: not decided (e.g. an unsupported drug)
    criteria: dict[str, ExpectedCriterion] = {}


class ExpectedDrift(_Strict):
    drift: bool
    new_codes: tuple[str, ...] = Field(min_length=1)
    citation_contains: str = Field(min_length=1)


class ExpectedDuplicate(_Strict):
    cases_created: int = Field(ge=0)


class Expected(_Strict):
    status: CaseStatus
    drugs: tuple[ExpectedDrug, ...]
    drift: ExpectedDrift | None = None
    duplicate: ExpectedDuplicate | None = None


class GoldenCase(_Strict):
    id: str = Field(pattern=r"^G\d{2}$")
    title: str = Field(min_length=1)
    kind: Literal["order", "drift", "duplicate"]
    scenario: str = Field(min_length=1)
    tests_unknown: bool = False
    expected: Expected
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def _kind_has_its_expectation(self) -> Self:
        if self.kind == "drift" and self.expected.drift is None:
            raise ValueError("a drift case needs expected.drift")
        if self.kind == "duplicate" and self.expected.duplicate is None:
            raise ValueError("a duplicate case needs expected.duplicate")
        return self


def load_case(path: Path) -> GoldenCase:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise GoldenError(f"{path.name}: can't read it ({exc})") from None
    if not isinstance(data, dict):
        raise GoldenError(f"{path.name}: empty or not a mapping")
    try:
        case = GoldenCase.model_validate(data)
    except ValidationError as exc:
        raise GoldenError(f"{path.name}: {exc}") from None
    if case.id != path.stem:
        raise GoldenError(f"{path.name}: id {case.id!r} doesn't match the file name")
    return case


def load_golden(directory: Path = GOLDEN_DIR) -> list[GoldenCase]:
    """Every golden case in `directory`, sorted by id. Any bad file stops the run, named."""
    return sorted((load_case(p) for p in directory.glob("*.yaml")), key=lambda c: c.id)
