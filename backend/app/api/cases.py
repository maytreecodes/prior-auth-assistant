"""Work queue, case detail, audit trail and outbox (design §12, PRD §8)."""

from typing import Any

from fastapi import APIRouter, HTTPException

from app.adapters.criteria.file_store import read_criterion_kinds
from app.api.deps import ChartDep, CriteriaLabelsDep, EngineDep
from app.config import CRITERIA_DIR, CriteriaLabels
from app.db.case_store import (
    case_exists,
    document_titles,
    drug_policies,
    list_cases,
    load_audit,
    load_case,
    load_order,
    load_outbox,
    load_packets,
    patient_of,
)
from app.domain.state_machine import CaseStatus
from app.logging_setup import get_logger
from app.ports.chart import FhirBundle, PatientNotFound

router = APIRouter()
log = get_logger()

# PRD FR-12: insurers apply their rules "in applicable plan designs"; the benefit document wins.
PLAN_NOTE = "Based on standard plan rules; confirm against the member's benefit document."


def _require(engine: EngineDep, case_id: str) -> None:
    if not case_exists(engine, case_id):
        raise HTTPException(status_code=404, detail="case not found")


@router.get("/cases")
def queue(engine: EngineDep, status: CaseStatus | None = None) -> list[dict[str, Any]]:
    return list_cases(engine, status.value if status else None)


def _with_plain_labels(case: dict[str, Any], labels: CriteriaLabels) -> dict[str, Any]:
    """Task 21: each result's plain rule name, or None when the labels file has no entry."""
    for drug in case["drugs"]:
        by_id = labels.get(drug["policy_id"] or "", {})
        for result in drug["results"]:
            result["plain_label"] = by_id.get(result["criterion_id"])
    return case


def _add_titles(citations: list[dict[str, Any] | None], titles: dict[str, str]) -> None:
    """Set each citation's registry document title, or None when the registry has none."""
    for citation in citations:
        if citation is not None:
            citation["document_title"] = titles.get(citation.get("document_id") or "")


def _with_document_titles(case: dict[str, Any], titles: dict[str, str]) -> dict[str, Any]:
    """Task 24: titles on a case's PA-list and rule citations, added on read."""
    for drug in case["drugs"]:
        _add_titles([drug["pa_citation"], *(r["policy_citation"] for r in drug["results"])], titles)
    return case


def _with_packet_kinds(
    sent: list[dict[str, Any]], policies: dict[str, str | None]
) -> list[dict[str, Any]]:
    """Task 34 AC4: each packet criterion's `kind`, looked up on read from the criteria file of
    the case's policy for that drug, as the file is now (it may differ from the one used when the
    packet was sent). The stored packet is unchanged. Unknown → no `kind`."""
    for item in sent:
        for drug in item["packet"].get("drugs", []):
            drug_id = drug.get("drug_id")
            policy_id = policies.get(drug_id or "")
            kinds = (
                read_criterion_kinds(CRITERIA_DIR, policy_id, drug_id)
                if policy_id and drug_id
                else {}
            )
            for criterion in drug.get("criteria", []):
                kind = kinds.get(criterion.get("criterion_id", ""))
                if kind is not None:
                    criterion["kind"] = kind
    return sent


def _with_packet_titles(sent: list[dict[str, Any]], titles: dict[str, str]) -> list[dict[str, Any]]:
    """Task 25: titles on each sent packet's citations, added on read (stored row unchanged)."""
    for item in sent:
        for drug in item["packet"].get("drugs", []):
            criteria = drug.get("criteria", [])
            _add_titles(
                [drug.get("pa_citation"), *(c.get("policy_citation") for c in criteria)], titles
            )
    return sent


@router.get("/cases/{case_id}")
def case_detail(case_id: str, engine: EngineDep, labels: CriteriaLabelsDep) -> dict[str, Any]:
    _require(engine, case_id)
    case = _with_plain_labels(load_case(engine, case_id), labels)
    case = _with_document_titles(case, document_titles(engine))
    return {**case, "plan_note": PLAN_NOTE}


@router.get("/cases/{case_id}/packets")
def packets(case_id: str, engine: EngineDep) -> list[dict[str, Any]]:
    """Task 25: what was sent to CoverMyMeds, newest first."""
    _require(engine, case_id)
    sent = _with_packet_titles(load_packets(engine, case_id), document_titles(engine))
    return _with_packet_kinds(sent, drug_policies(engine, case_id))


@router.get("/cases/{case_id}/audit")
def audit(case_id: str, engine: EngineDep) -> dict[str, list[dict[str, Any]]]:
    _require(engine, case_id)
    return load_audit(engine, case_id)


@router.get("/cases/{case_id}/outbox")
def outbox(case_id: str, engine: EngineDep) -> list[dict[str, Any]]:
    _require(engine, case_id)
    return load_outbox(engine, case_id)


@router.get("/cases/{case_id}/order")
def order(case_id: str, engine: EngineDep) -> dict[str, Any]:
    """Task 22: the EHR order event this case was opened from."""
    _require(engine, case_id)
    return load_order(engine, case_id)


@router.get("/cases/{case_id}/chart")
def chart(case_id: str, engine: EngineDep, charts: ChartDep) -> FhirBundle:
    """Task 22: the patient's chart, read through the chart port as the agent read it.
    The log line carries the case id only: never chart content or the patient id."""
    _require(engine, case_id)
    try:
        bundle = charts.get(patient_of(engine, case_id))
    except PatientNotFound:
        log.warning("chart_not_found", case_id=case_id)
        raise HTTPException(status_code=404, detail="patient chart not found") from None
    log.info("chart_viewed", case_id=case_id)
    return bundle
