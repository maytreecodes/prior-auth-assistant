"""Clearly labelled simulation controls (design §13.1): stand-ins for an oncologist signing a
treatment plan in the EHR. They build a real EHR order event and post it through the same path a
real integration would use, so the event path is exercised end to end."""

import json
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any, Self

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text

from app.adapters.chart.mock import DEFAULT_BUILD_DIR, MockChart
from app.api.deps import CatalogDep, EngineDep, UserDep
from app.db.case_store import accept_event, plan_names
from app.db.seeds import load_seed_file
from app.logging_setup import get_logger
from app.patients.build import is_demo_case
from app.ports.chart import PatientNotFound
from app.workflow.events import EhrOrderEvent, OrderedItem

router = APIRouter(prefix="/simulation")
log = get_logger()


def _today() -> date:
    return datetime.now(UTC).date()


def _index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = json.loads(
        (DEFAULT_BUILD_DIR / "index.json").read_text(encoding="utf-8")
    )
    return index


class SimulationRequest(BaseModel):
    """Either a prepared scenario, or a custom order for any prepared patient."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str | None = None
    patient_id: str | None = None
    hcpcs: list[Annotated[str, Field(min_length=1, max_length=10)]] | None = Field(
        default=None, min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def _one_mode(self) -> Self:
        scenario = self.scenario_id is not None
        custom = self.patient_id is not None or self.hcpcs is not None
        if scenario == custom:
            raise ValueError("give either scenario_id, or patient_id + hcpcs")
        if custom and (self.patient_id is None or not self.hcpcs):
            raise ValueError("a custom order needs patient_id and hcpcs")
        return self


class SimulatedOrder(BaseModel):
    case_id: str
    duplicate: bool
    event: EhrOrderEvent


@router.get("/scenarios")
def scenarios(engine: EngineDep) -> list[dict[str, Any]]:
    """The 5 demo cases first (in order), then the golden-set and spare patients.
    `regimen_change` says whether "Simulate regimen change" has a prepared preset for it;
    `plan_name` is the registry's name for the plan (None if it isn't registered)."""
    presets = set(load_seed_file().get("regimen_changes", {}))
    names = plan_names(engine)
    items = [
        {
            "id": case_id,
            "title": entry["title"],
            "cancer": entry["cancer"],
            "expected_path": entry["expected_path"],
            "patient_id": entry["patient_id"],
            "payer": entry["payer"],
            "plan": entry["plan"],
            "plan_name": names.get(entry["plan"]),
            "drugs": entry["drugs"],
            "regimen_change": case_id in presets,
            "label_is_simulation": True,
        }
        for case_id, entry in _index().items()
    ]
    return sorted(items, key=lambda s: (not is_demo_case(s["id"]), s["id"]))


class RegimenProduct(BaseModel):
    hcpcs: str
    name: str


class RegimenOut(BaseModel):
    name: str
    codes: list[str]
    products: list[RegimenProduct]


@router.get("/regimens")
def regimens(catalog: CatalogDep) -> list[RegimenOut]:
    """The custom-order regimens from `config/payers.yaml`, in config order. Each code is a
    catalog product (checked when the catalog loads), so every one has a product name."""
    products = {p.hcpcs: p for d in catalog.drugs for p in d.products}
    return [
        RegimenOut(
            name=r.name,
            codes=list(r.codes),
            products=[RegimenProduct(hcpcs=c, name=products[c].name) for c in r.codes],
        )
        for r in catalog.regimens
    ]


def order_from_bundle(bundle: dict[str, Any]) -> tuple[OrderedItem, ...]:
    """The treatment-plan orders in a chart. A malformed order is a clear ValueError."""
    items = []
    for r in (e.get("resource", {}) for e in bundle.get("entry", [])):
        if r.get("resourceType") != "MedicationRequest":
            continue
        try:
            code = r["medicationCodeableConcept"]["coding"][0]["code"]
        except (KeyError, IndexError, TypeError):
            raise ValueError(f"MedicationRequest/{r.get('id')} has no HCPCS code") from None
        dose = (r.get("dosageInstruction") or [{}])[0].get("text")
        items.append(OrderedItem(hcpcs=code, dose=dose))
    return tuple(items)


@router.post("/ehr-order", status_code=202)
def simulate_order(
    request: SimulationRequest, engine: EngineDep, user: UserDep, response: Response
) -> SimulatedOrder:
    if request.scenario_id is not None:
        scenario = _index().get(request.scenario_id)
        if scenario is None:
            raise HTTPException(status_code=422, detail="unknown scenario")
        patient_id = scenario["patient_id"]
        try:
            drugs = order_from_bundle(MockChart().get(patient_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        # The scenario's scripted order date, so effective-dated PA rules give the same answer
        # as its golden-set case (e.g. G6 was ordered 2026-06-01).
        ordered_on = (
            date.fromisoformat(scenario["ordered_on"]) if scenario.get("ordered_on") else _today()
        )
        if not drugs:
            raise HTTPException(status_code=422, detail="this scenario has no treatment plan")
    else:
        assert request.patient_id is not None and request.hcpcs is not None
        try:
            MockChart().get(request.patient_id)
        except PatientNotFound:
            raise HTTPException(status_code=422, detail="unknown patient") from None
        patient_id, drugs = request.patient_id, tuple(OrderedItem(hcpcs=c) for c in request.hcpcs)
        ordered_on = _today()
    event = EhrOrderEvent(
        event_id=f"sim-{uuid.uuid4().hex[:16]}",  # each click is a new order
        kind="order",
        patient_id=patient_id,
        ordered_on=ordered_on,
        drugs=drugs,
    )
    accepted = accept_event(engine, event)
    if not accepted.created:
        response.status_code = 200
    log.info(
        "simulated_ehr_order",
        case_id=accepted.case_id,
        duplicate=not accepted.created,
        actor=user.id,
        scenario_id=request.scenario_id,
    )
    return SimulatedOrder(case_id=accepted.case_id, duplicate=not accepted.created, event=event)


class RegimenChange(BaseModel):
    """A change to an APPROVED case's regimen: a preset (data/seeds/approvals.yaml) or a list."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=100)
    preset: str | None = None
    hcpcs: list[Annotated[str, Field(min_length=1, max_length=10)]] | None = Field(
        default=None, min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def _one_mode(self) -> Self:
        if (self.preset is None) == (self.hcpcs is None):
            raise ValueError("give either preset or hcpcs")
        return self


@router.post("/regimen-change", status_code=202)
def simulate_regimen_change(
    body: RegimenChange, engine: EngineDep, user: UserDep
) -> SimulatedOrder:
    with engine.connect() as conn:
        case = conn.execute(
            text("SELECT id, patient_id, status FROM cases WHERE id = :id"), {"id": body.case_id}
        ).first()
        if case is None:
            raise HTTPException(status_code=404, detail="case not found")
        if case.status != "APPROVED":
            raise HTTPException(status_code=409, detail="only an APPROVED case can change regimen")
        approved = [
            r.hcpcs
            for r in conn.execute(
                text("SELECT hcpcs FROM case_drugs WHERE case_id = :c ORDER BY id"), {"c": case.id}
            )
        ]
    if body.preset is not None:
        preset = load_seed_file()["regimen_changes"].get(body.preset)
        scenario = _index().get(body.preset, {})
        if preset is None or scenario.get("patient_id") != case.patient_id:
            raise HTTPException(status_code=422, detail="unknown preset for this case's patient")
        codes = [c for c in approved if c not in preset["remove"]] + list(preset["add"])
    elif body.hcpcs is not None:
        codes = body.hcpcs
    else:
        raise HTTPException(status_code=422, detail="give either preset or hcpcs")
    event = EhrOrderEvent(
        event_id=f"sim-rc-{uuid.uuid4().hex[:12]}",
        kind="regimen_change",
        patient_id=case.patient_id,
        ordered_on=_today(),
        drugs=tuple(OrderedItem(hcpcs=c) for c in codes),
        replaces_case_id=case.id,
    )
    accepted = accept_event(engine, event)
    log.info("simulated_regimen_change", case_id=accepted.case_id, replaces=case.id, actor=user.id)
    return SimulatedOrder(case_id=accepted.case_id, duplicate=not accepted.created, event=event)
