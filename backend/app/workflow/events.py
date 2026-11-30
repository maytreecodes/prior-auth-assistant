"""EHR treatment-plan events (PRD FR-1). Validated at the boundary; idempotent on `event_id`."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OrderedItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    hcpcs: str = Field(min_length=1, max_length=10)
    dose: str | None = Field(default=None, max_length=200)


class EhrOrderEvent(BaseModel):
    """A signed treatment plan (`order`) or a change to one (`regimen_change`, Task 11)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._:\-]+$")
    kind: Literal["order", "regimen_change"] = "order"
    patient_id: str = Field(min_length=1, max_length=100)
    ordered_on: date
    drugs: tuple[OrderedItem, ...] = Field(min_length=1, max_length=20)
    # For a regimen change: the approved case this order replaces, when the EHR knows it.
    replaces_case_id: str | None = Field(default=None, max_length=100)
