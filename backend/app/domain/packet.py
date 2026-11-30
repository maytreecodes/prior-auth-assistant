"""The CoverMyMeds case packet (design §7 build_packet, PRD FR-8): plain code, no LLM.

Assembled from data that is already verified. Before handoff, `handoff_problems` must return
nothing: every drug that needs PA (and isn't decided as part of its regimen) has criteria, and
each one is met and verified — or, for exclusions, verified as not applying. A case that a person
moved to READY_FOR_REVIEW by override is therefore still refused if anything is unverified.
"""

from collections.abc import Mapping, Sequence
from typing import Any

MET = frozenset({"met", "met_fda_stand_in"})


def _result_problem(result: Mapping[str, Any]) -> str | None:
    cid, status, verified = result["criterion_id"], result["status"], result["verified"]
    if not verified:
        return f"{cid} is not verified ({status})"
    if result["kind"] == "exclusion":
        return (
            None if status == "not_met" else f"exclusion {cid} applies or is unresolved ({status})"
        )
    return None if status in MET else f"{cid} is {status.replace('_', ' ')}"


def handoff_problems(drugs: Sequence[Mapping[str, Any]]) -> list[str]:
    """Why this case can't be handed off; empty when it can."""
    needing = [d for d in drugs if d["pa_required"] and d["outcome"] is not None]
    if not needing:
        return ["no drug on this case needs PA, or none was evaluated"]
    problems = []
    for drug in needing:
        results = drug["results"]
        if not results:
            problems.append(f"{drug['product']}: no verified criteria results")
        problems += [f"{drug['product']}: {p}" for r in results if (p := _result_problem(r))]
    return problems


def cited_conditions(drugs: Sequence[Mapping[str, Any]]) -> set[str]:
    """Condition resources cited by verified results: the diagnoses the evidence relies on."""
    return {
        c["resource"]
        for d in drugs
        for r in d["results"]
        if r["verified"]
        for c in r["chart_citations"]
        if str(c["resource"]).startswith("Condition/")
    }


def build_packet(
    case: Mapping[str, Any],
    drugs: Sequence[Mapping[str, Any]],
    doses: Mapping[str, str | None],
    diagnoses: Sequence[Mapping[str, str]],
) -> dict[str, Any]:
    bundles = {d["bundle"] for d in drugs if d["bundle"]}
    return {
        "case_id": case["id"],
        "patient": {"patient_id": case["patient_id"], "member_id": case["member_id"]},
        "plan": {"payer": case["payer"], "plan_id": case["plan_id"]},
        "bundle": "regimen" if "regimen" in bundles else "per_drug",
        "diagnoses": list(diagnoses),
        "ordered_on": str(case["ordered_on"]),
        "drugs": [
            {
                "drug_id": d["drug_id"],
                "product": d["product"],
                "hcpcs": d["hcpcs"],
                "dose": doses.get(d["hcpcs"]),
                "pa_required": d["pa_required"],
                "pa_citation": d["pa_citation"],
                "criteria": [
                    {
                        "criterion_id": r["criterion_id"],
                        "status": r["status"],
                        "verified": r["verified"],
                        "policy_citation": r["policy_citation"],
                        "chart_citations": r["chart_citations"],
                        "nccn_confirmed_by": r["nccn_confirmed_by"],
                    }
                    for r in d["results"]
                ],
            }
            for d in drugs
        ],
    }
