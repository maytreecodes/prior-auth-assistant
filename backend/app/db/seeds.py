"""Load the seeded approvals (`data/seeds/approvals.yaml`): test data for the drift cases.

Seeding writes an already-APPROVED case directly. That is deliberate and visible: the transition
is recorded with actor "seed" and the approval with `source = 'seed'`, so nobody can mistake it
for a real decision. Idempotent: running it twice changes nothing.
"""

import json
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Engine, text

from app.adapters.pa_requirements import FilePaRequirements
from app.config import REPO_ROOT
from app.domain.pa_requirements import decide
from app.registry.catalog import Catalog, load_catalog

SEEDS = REPO_ROOT / "data" / "seeds" / "approvals.yaml"
INDEX = REPO_ROOT / "data" / "patients" / "build" / "index.json"


def load_seed_file(path: Path = SEEDS) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def _catalog_drug(catalog: Catalog, hcpcs: str) -> str | None:
    """The catalog drug ID of a seeded code; None for a code the catalog doesn't know."""
    drug = catalog.drug_for_code(hcpcs)
    return drug.id if drug else None


def load_seed_approvals(engine: Engine, path: Path = SEEDS) -> dict[str, str]:
    """Returns scenario id → seeded case id."""
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    seeded: dict[str, str] = {}
    catalog = load_catalog()
    with engine.begin() as conn:
        for item in load_seed_file(path)["approvals"]:
            scenario = item["scenario"]
            patient_id = index[scenario]["patient_id"]
            case_id, event_id = f"case-seed-{scenario}", f"seed-{scenario}"
            codes = [d["hcpcs"] for d in item["drugs"]]
            created = conn.execute(
                text(
                    "INSERT INTO cases (id, event_id, patient_id, status, payer, plan_id,"
                    " ordered_on,"
                    " reasons) VALUES (:id, :e, :p, 'APPROVED', :payer, :plan, :on,"
                    " CAST(:reasons AS jsonb)) ON CONFLICT (id) DO NOTHING RETURNING id"
                ),
                {
                    "id": case_id,
                    "e": event_id,
                    "p": patient_id,
                    "payer": item["payer"],
                    "plan": item["plan"],
                    "on": item["approved_on"],
                    "reasons": json.dumps(["seeded approval (test data)"]),
                },
            ).first()
            seeded[scenario] = case_id
            if created is None:
                continue
            payload = {
                "event_id": event_id,
                "kind": "order",
                "patient_id": patient_id,
                "ordered_on": str(item["approved_on"]),
                "drugs": [{"hcpcs": c, "dose": None} for c in codes],
            }
            conn.execute(
                text(
                    "INSERT INTO ehr_events (event_id, kind, patient_id, payload, case_id)"
                    " VALUES (:e, 'order', :p, CAST(:payload AS jsonb), :c)"
                ),
                {"e": event_id, "p": patient_id, "payload": json.dumps(payload), "c": case_id},
            )
            pa_list = FilePaRequirements().for_plan(item["plan"])
            for d in item["drugs"]:
                needs_pa = decide(pa_list, d["hcpcs"], on=item["approved_on"]).required
                conn.execute(
                    text(
                        "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role,"
                        " pa_required, outcome) VALUES (:c, :drug, :h, :prod, 'seeded', :pa,"
                        " 'APPROVED')"
                    ),
                    {
                        "c": case_id,
                        "drug": _catalog_drug(catalog, d["hcpcs"]),
                        "h": d["hcpcs"],
                        "prod": d["product"],
                        "pa": needs_pa,  # from the plan's PA list, not assumed
                    },
                )
            conn.execute(
                text(
                    "INSERT INTO approvals (case_id, patient_id, plan_id, codes, products,"
                    " approved_on, source) VALUES (:c, :p, :plan, CAST(:codes AS jsonb),"
                    " CAST(:products AS jsonb), :on, 'seed')"
                ),
                {
                    "c": case_id,
                    "p": patient_id,
                    "plan": item["plan"],
                    "codes": json.dumps(codes),
                    "products": json.dumps([d["product"] for d in item["drugs"]]),
                    "on": item["approved_on"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO case_transitions"
                    " (case_id, from_status, to_status, actor, reason, at)"
                    " VALUES (:c, NULL, 'APPROVED', 'seed', 'seeded approval (test data)', now())"
                ),
                {"c": case_id},
            )
    return seeded
