"""Case persistence: accept events idempotently, record the audit trail, save and load results.

The case tables are the official record (design D3); every SQL statement uses bound parameters.
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import Connection, Engine, text

from app.domain.policy_version import same_policy_version
from app.domain.state_machine import CaseStatus, Transition, transition
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult
from app.workflow.recorder import OutboxDraft, StepRecord


@dataclass(frozen=True)
class Accepted:
    case_id: str
    created: bool


def insert_transition(conn: Connection, case_id: str, t: Transition) -> None:
    conn.execute(
        text(
            "INSERT INTO case_transitions (case_id, from_status, to_status, actor, reason, at)"
            " VALUES (:case_id, :from_status, :to_status, :actor, :reason, :at)"
        ),
        {
            "case_id": case_id,
            "from_status": t.from_status.value if t.from_status else None,
            "to_status": t.to_status.value,
            "actor": t.actor,
            "reason": t.reason[:2000],
            "at": t.at,
        },
    )
    conn.execute(
        text("UPDATE cases SET status = :s, updated_at = now() WHERE id = :id"),
        {"s": t.to_status.value, "id": case_id},
    )


def accept_event(engine: Engine, event: EhrOrderEvent) -> Accepted:
    """Create one case + one job per unique `event_id` (FR-1, G13). A repeat returns the same case.
    Safe under concurrency: the event id is the primary key, so only one insert can win."""
    with engine.begin() as conn:
        return accept_event_in(conn, event)


def accept_event_in(conn: Connection, event: EhrOrderEvent) -> Accepted:
    """`accept_event` inside the caller's transaction (the eval runner rolls it back for G13)."""
    case_id = f"case-{uuid.uuid4().hex[:12]}"
    conn.execute(
        text(
            "INSERT INTO cases (id, event_id, patient_id, status, ordered_on)"
            " VALUES (:id, :event_id, :patient_id, 'NEW', :ordered_on)"
            " ON CONFLICT (event_id) DO NOTHING"
        ),
        {
            "id": case_id,
            "event_id": event.event_id,
            "patient_id": event.patient_id,
            "ordered_on": event.ordered_on,
        },
    )
    existing = conn.execute(
        text("SELECT id FROM cases WHERE event_id = :e"), {"e": event.event_id}
    ).scalar_one()
    if existing != case_id:
        return Accepted(existing, created=False)
    conn.execute(
        text(
            "INSERT INTO ehr_events (event_id, kind, patient_id, payload, case_id)"
            " VALUES (:event_id, :kind, :patient_id, CAST(:payload AS jsonb), :case_id)"
        ),
        {
            "event_id": event.event_id,
            "kind": event.kind,
            "patient_id": event.patient_id,
            "payload": event.model_dump_json(),
            "case_id": case_id,
        },
    )
    conn.execute(
        text("INSERT INTO jobs (case_id, status) VALUES (:case_id, 'queued')"),
        {"case_id": case_id},
    )
    insert_transition(
        conn,
        case_id,
        transition(None, CaseStatus.NEW, actor="agent", reason="EHR event accepted"),
    )
    return Accepted(case_id, created=True)


def patient_of(engine: Engine, case_id: str) -> str:
    """The case's patient id (`cases.patient_id`), for asking the chart port (Task 22)."""
    with engine.connect() as conn:
        patient_id: str = conn.execute(
            text("SELECT patient_id FROM cases WHERE id = :id"), {"id": case_id}
        ).scalar_one()
    return patient_id


def load_order(engine: Engine, case_id: str) -> dict[str, Any]:
    """The case's stored EHR order event, each drug with its registry product name (Task 22).
    A code missing from the registry gets `product_name: None`."""
    event = load_event(engine, case_id)
    codes = [d.hcpcs for d in event.drugs]
    with engine.connect() as conn:
        names: dict[str, str] = dict(
            conn.execute(
                text("SELECT hcpcs, product_name FROM drug_codes WHERE hcpcs = ANY(:codes)"),
                {"codes": codes},
            ).all()
        )
    order = event.model_dump(mode="json")
    order["drugs"] = [
        {"hcpcs": d.hcpcs, "dose": d.dose, "product_name": names.get(d.hcpcs)} for d in event.drugs
    ]
    return order


def load_event(engine: Engine, case_id: str) -> EhrOrderEvent:
    with engine.connect() as conn:
        payload = conn.execute(
            text("SELECT payload FROM ehr_events WHERE case_id = :c"), {"c": case_id}
        ).scalar_one()
    return EhrOrderEvent.model_validate(payload)


class DbRecorder:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def step(self, case_id: str, record: StepRecord) -> None:
        values = asdict(record)
        values["retrieved_chunk_ids"] = list(record.retrieved_chunk_ids)
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO agent_steps (case_id, node, inputs, output, provider, model,"
                    " prompt_id, prompt_version, raw_output, validation, confidence, score,"
                    " latency_ms, retrieved_chunk_ids) VALUES (:case_id, :node,"
                    " CAST(:inputs AS jsonb), CAST(:output AS jsonb), :provider, :model,"
                    " :prompt_id, :prompt_version, :raw_output, :validation, :confidence, :score,"
                    " :latency_ms, CAST(:retrieved_chunk_ids AS jsonb))"
                ),
                {
                    **values,
                    "case_id": case_id,
                    "inputs": json.dumps(record.inputs, default=str),
                    "output": json.dumps(record.output, default=str),
                    "retrieved_chunk_ids": json.dumps(values["retrieved_chunk_ids"]),
                },
            )

    def transition(self, case_id: str, record: Transition) -> None:
        with self._engine.begin() as conn:
            insert_transition(conn, case_id, record)

    def clear_drafts(self, case_id: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text("DELETE FROM outbox WHERE case_id = :id AND status = 'draft'"), {"id": case_id}
            )

    def add_outbox(self, case_id: str, draft: OutboxDraft) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO outbox (case_id, kind, recipient, drug_id, subject, body, status,"
                    " generated_by) VALUES (:case_id, :kind, :recipient, :drug_id, :subject, :body,"
                    " :status, :generated_by)"
                ),
                {**asdict(draft), "case_id": case_id},
            )


def _citation(obj: Any) -> str | None:
    return json.dumps(asdict(obj)) if obj is not None else None


def save_run(engine: Engine, result: CaseRunResult) -> None:
    """Write the run's outcome and its final transition in one transaction. Re-running a case
    replaces its drugs and criterion results."""
    elig = result.eligibility
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE cases SET payer = :payer, plan_id = :plan, member_id = :member,"
                " plan_in_program = :program, confidence_level = :level, confidence_score = :score,"
                " reasons = CAST(:reasons AS jsonb), used_unreviewed_criteria = :unreviewed,"
                " unconfirmed_stand_ins = :stand_ins, updated_at = now() WHERE id = :id"
            ),
            {
                "id": result.case_id,
                "payer": elig.payer if elig else None,
                "plan": elig.plan_id if elig else None,
                "member": elig.member_id if elig else None,
                "program": elig.plan_in_program if elig else None,
                "level": result.confidence_level,
                "score": result.confidence_score,
                "reasons": json.dumps(result.reasons),
                "unreviewed": result.used_unreviewed_criteria,
                "stand_ins": result.unconfirmed_stand_ins,
            },
        )
        conn.execute(text("DELETE FROM case_drugs WHERE case_id = :id"), {"id": result.case_id})
        _insert_drugs(conn, result)
        # The final status is written in the same transaction as its evidence (never apart).
        for t in result.transitions[-1:]:
            insert_transition(conn, result.case_id, t)


def _insert_drugs(conn: Connection, result: CaseRunResult) -> None:
    for drug in result.drugs:
        drug_row = conn.execute(
            text(
                "INSERT INTO case_drugs (case_id, drug_id, hcpcs, product, role, pa_required,"
                " pa_basis, pa_confidence, pa_citation, bundle, outcome, confidence_level,"
                " confidence_score, confidence_reasons, notes, policy_id, criteria_sha256,"
                " unreviewed_criteria) VALUES (:case_id, :drug_id, :hcpcs, :product, :role,"
                " :pa_required, :pa_basis, :pa_confidence, CAST(:pa_citation AS jsonb),"
                " :bundle,"
                " :outcome, :level, :score, CAST(:reasons AS jsonb), CAST(:notes AS jsonb),"
                " :policy_id, :sha, :unreviewed) RETURNING id"
            ),
            {
                "case_id": result.case_id,
                "drug_id": drug.drug_id,
                "hcpcs": drug.hcpcs,
                "product": drug.product,
                "role": drug.role,
                "pa_required": drug.pa.required if drug.pa else None,
                "pa_basis": drug.pa.basis if drug.pa else None,
                "pa_confidence": drug.pa.confidence if drug.pa else None,
                "pa_citation": _citation(drug.pa.citation) if drug.pa else None,
                "bundle": drug.bundle,
                "outcome": drug.outcome,
                "level": drug.confidence.level if drug.confidence else None,
                "score": drug.confidence.score if drug.confidence else None,
                "reasons": json.dumps(drug.confidence.reasons if drug.confidence else []),
                "notes": json.dumps(drug.notes),
                "policy_id": drug.policy_id,
                "sha": drug.criteria_sha256,
                "unreviewed": drug.unreviewed_criteria,
            },
        ).scalar_one()
        for r in drug.results:
            conn.execute(
                text(
                    "INSERT INTO criterion_results (case_drug_id, criterion_id, kind,"
                    " criterion_text, status, verified, structured_evidence, policy_citation,"
                    " chart_citations, reasons, verification_note, caution) VALUES (:drug,"
                    " :cid, :kind, :ctext, :status, :verified, :structured,"
                    " CAST(:policy AS jsonb), CAST(:charts AS jsonb), :reasons, :note, :caution)"
                ),
                {
                    "drug": drug_row,
                    "cid": r.criterion_id,
                    "kind": drug.kinds.get(r.criterion_id, "criterion"),
                    "ctext": drug.texts.get(r.criterion_id, ""),
                    "status": r.status,
                    "verified": r.verified,
                    "structured": r.structured_evidence,
                    "policy": _citation(r.policy),
                    "charts": json.dumps([asdict(c) for c in r.charts]),
                    "reasons": r.reasons,
                    "note": r.verification_note,
                    "caution": r.caution,
                },
            )


def load_case(engine: Engine, case_id: str) -> dict[str, Any]:
    with engine.connect() as conn:
        case = (
            conn.execute(
                text(
                    "SELECT c.*, pl.name AS plan_name FROM cases c"
                    " LEFT JOIN plans pl ON pl.id = c.plan_id WHERE c.id = :id"
                ),
                {"id": case_id},
            )
            .mappings()
            .one()
        )
        drugs = [
            dict(d)
            for d in conn.execute(
                text("SELECT * FROM case_drugs WHERE case_id = :id ORDER BY id"), {"id": case_id}
            ).mappings()
        ]
        for d in drugs:
            d["results"] = [
                dict(r)
                for r in conn.execute(
                    text("SELECT * FROM criterion_results WHERE case_drug_id = :d ORDER BY id"),
                    {"d": d["id"]},
                ).mappings()
            ]
    return {**dict(case), "drugs": drugs}


def list_cases(engine: Engine, status: str | None = None) -> list[dict[str, Any]]:
    """The work queue: newest first, with each case's products."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.id, c.status, c.payer, c.plan_id, pl.name AS plan_name,"
                " c.confidence_level, c.confidence_score, c.used_unreviewed_criteria,"
                " c.created_at, c.updated_at,"
                " COALESCE(array_agg(d.product ORDER BY d.id) FILTER (WHERE d.id IS NOT NULL),"
                " '{}') AS products"
                " FROM cases c LEFT JOIN case_drugs d ON d.case_id = c.id"
                " LEFT JOIN plans pl ON pl.id = c.plan_id"
                " WHERE (CAST(:status AS text) IS NULL OR c.status = :status)"
                " GROUP BY c.id, pl.name ORDER BY c.created_at DESC, c.id"
            ),
            {"status": status},
        ).mappings()
        return [dict(r) for r in rows]


def case_exists(engine: Engine, case_id: str) -> bool:
    with engine.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM cases WHERE id = :id"), {"id": case_id}).first()
    return found is not None


def load_audit(engine: Engine, case_id: str) -> dict[str, list[dict[str, Any]]]:
    with engine.connect() as conn:
        transitions = conn.execute(
            text(
                "SELECT from_status, to_status, actor, reason, at FROM case_transitions"
                " WHERE case_id = :id ORDER BY id"
            ),
            {"id": case_id},
        ).mappings()
        steps = conn.execute(
            text(
                "SELECT node, inputs, output, provider, model, prompt_id, prompt_version,"
                " raw_output, validation, confidence, score, latency_ms, retrieved_chunk_ids, at"
                " FROM agent_steps WHERE case_id = :id ORDER BY id"
            ),
            {"id": case_id},
        ).mappings()
        transition_rows = [dict(t) for t in transitions]
        step_rows = [dict(s) for s in steps]
        actions = conn.execute(
            text(
                "SELECT actor, action, details, at FROM human_actions WHERE case_id = :id"
                " ORDER BY id"
            ),
            {"id": case_id},
        ).mappings()
        return {
            "transitions": transition_rows,
            "steps": step_rows,
            "human_actions": [dict(a) for a in actions],
        }


def load_outbox(engine: Engine, case_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, kind, recipient, drug_id, codes, subject, body, status, generated_by,"
                " sent_by, sent_at, created_at FROM outbox WHERE case_id = :id ORDER BY id"
            ),
            {"id": case_id},
        ).mappings()
        return [dict(r) for r in rows]


def coverage_matrix(engine: Engine) -> list[dict[str, Any]]:
    """Payer × plan × drug → policy document, version, retrieved date, criteria review state."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT p.payer_id, pc.plan_id, p.name AS plan_name, pc.drug_id,"
                " d.id AS document_id, NULLIF(d.title, d.id) AS title, d.version,"
                " d.url, d.retrieved, d.status AS document_status, cs.status AS criteria_status,"
                " cs.reviewed_by, cs.reviewed_on, cs.policy_version AS reviewed_version"
                " FROM policy_coverage pc"
                " JOIN plans p ON p.id = pc.plan_id"
                " JOIN policy_documents d ON d.id = pc.document_id"
                " LEFT JOIN criteria_sets cs ON cs.id = pc.document_id || '--' || pc.drug_id"
                " ORDER BY pc.plan_id, pc.drug_id"
            )
        ).mappings()
        return [{**r, "version_changed": _version_changed(r)} for r in map(dict, rows)]


def _version_changed(row: Mapping[str, Any]) -> bool:
    """Task 35 AC4: the rules were reviewed against a different version than the registry's."""
    reviewed, now = row["reviewed_version"], row["version"]
    return bool(reviewed and now) and not same_policy_version(reviewed, now)


def close_case(engine: Engine, case_id: str, current: CaseStatus, reason: str) -> None:
    """End a case without evaluating it: → CHECKING (if needed) → NEEDS_HUMAN_REVIEW."""
    with engine.begin() as conn:
        if current != CaseStatus.CHECKING:
            insert_transition(
                conn,
                case_id,
                transition(current, CaseStatus.CHECKING, actor="agent", reason="worker"),
            )
        insert_transition(
            conn,
            case_id,
            transition(
                CaseStatus.CHECKING, CaseStatus.NEEDS_HUMAN_REVIEW, actor="agent", reason=reason
            ),
        )
        conn.execute(
            text("UPDATE cases SET reasons = CAST(:r AS jsonb) WHERE id = :id"),
            {"r": json.dumps([reason]), "id": case_id},
        )


def plan_names(engine: Engine) -> dict[str, str]:
    """Plan ID → the registry's display name (Task 24)."""
    with engine.connect() as conn:
        return {r.id: r.name for r in conn.execute(text("SELECT id, name FROM plans"))}


def document_titles(engine: Engine) -> dict[str, str]:
    """Policy document ID → its title (Task 24). The registry sync stores the ID as the title when
    the source register has no entry; that isn't a title, so it's left out."""
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, NULLIF(title, id) AS title FROM policy_documents"))
        return {r.id: r.title for r in rows if r.title}


def load_packets(engine: Engine, case_id: str) -> list[dict[str, Any]]:
    """Task 25: the case's sent packets, newest first, as stored at hand-off or resubmit."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT reference, submitted_by, submitted_at, decision, decided_at, packet"
                " FROM submissions WHERE case_id = :id ORDER BY submitted_at DESC, id DESC"
            ),
            {"id": case_id},
        ).mappings()
        return [dict(r) for r in rows]


def drug_policies(engine: Engine, case_id: str) -> dict[str, str | None]:
    """The case's catalog drugs → the policy their rules came from (None: none was used)."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT drug_id, policy_id FROM case_drugs"
                " WHERE case_id = :id AND drug_id IS NOT NULL"
            ),
            {"id": case_id},
        )
        return {r.drug_id: r.policy_id for r in rows}
