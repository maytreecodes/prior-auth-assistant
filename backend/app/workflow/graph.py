"""The case workflow as a LangGraph graph (design §7, D3: LangGraph for orchestration only).

Nodes call plain functions in `app/domain/`; LLM calls go through our own port (no LangChain
model wrappers); the case tables are the record. Any data problem stops the run early with a
reason and routes the case to NEEDS_HUMAN_REVIEW (fail safe), except an unsupported drug code,
which is listed as its own row and sent to review with the other drugs' PA answers (Task 28).
"""

import os

# D3: LangSmith stays off. Set before LangGraph is imported so nothing can be traced out.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from dataclasses import dataclass, field  # noqa: E402
from typing import Any, TypedDict  # noqa: E402

from langgraph.graph import END, START, StateGraph  # noqa: E402

from app.config import Thresholds  # noqa: E402
from app.domain.confidence import Level  # noqa: E402
from app.domain.pa_requirements import (  # noqa: E402
    InvalidCode,
    PaListNotActive,
    UnsupportedPlan,
    decide,
)
from app.domain.routing import DrugInputs, Outcome, drug_outcome, route_case  # noqa: E402
from app.domain.state_machine import CaseStatus, Transition, transition  # noqa: E402
from app.logging_setup import get_logger  # noqa: E402
from app.ports.chart import EligibilityResult, FhirBundle, PatientNotFound, UnsupportedCoverage  # noqa: E402
from app.registry.catalog import HCPCS_PATTERN  # noqa: E402
from app.workflow.deps import WorkflowDeps  # noqa: E402
from app.workflow.drafts import draft_messages  # noqa: E402
from app.workflow.evaluate import DrugResult, OrderedDrug, evaluate_target_drug  # noqa: E402
from app.workflow.events import EhrOrderEvent  # noqa: E402
from app.workflow.recorder import StepRecord  # noqa: E402

log = get_logger()

_LEVEL_RANK: dict[Level, int] = {"low": 0, "medium": 1, "high": 2}

# Task 28: an order with a code the catalog doesn't support gets PA answers only.
UNSUPPORTED_ROLE = "unsupported"
UNSUPPORTED_NOTE = "this drug isn't supported yet, so no PA answer or rules check"
NOT_CHECKED_NOTE = "not checked: the order includes a drug that isn't supported"


class CaseState(TypedDict, total=False):
    case_id: str
    event: EhrOrderEvent
    bundle: FhirBundle
    eligibility: EligibilityResult
    drugs: list[OrderedDrug]
    unsupported: list[str]  # normalised codes the catalog doesn't support, once each
    results: list[DrugResult]
    reasons: list[str]
    halted: bool


@dataclass
class CaseRunResult:
    case_id: str
    status: str
    drugs: list[DrugResult]
    reasons: list[str]
    confidence_level: Level | None
    confidence_score: float | None
    eligibility: EligibilityResult | None
    used_unreviewed_criteria: bool
    unconfirmed_stand_ins: int
    transitions: list[Transition] = field(default_factory=list)


def _halt(state: CaseState, reason: str) -> CaseState:
    return {"halted": True, "reasons": [*state.get("reasons", []), reason]}


def build_graph(deps: WorkflowDeps) -> Any:
    def step(case_id: str, node: str, **inputs: Any) -> None:
        deps.recorder.step(case_id, StepRecord(node=node, inputs=inputs))

    def load_chart(state: CaseState) -> CaseState:
        event = state["event"]
        step(state["case_id"], "load_chart", patient_id=event.patient_id)
        try:
            return {"bundle": deps.chart.get(event.patient_id)}
        except PatientNotFound:
            log.warning("patient_not_found", case_id=state["case_id"])  # no patient ID: PHI
            return _halt(state, "the patient's chart couldn't be found")

    def eligibility(state: CaseState) -> CaseState:
        try:
            result = deps.eligibility.check(state["event"].patient_id)
        except UnsupportedCoverage as exc:
            step(state["case_id"], "eligibility", outcome="unsupported_coverage")
            log.warning("unsupported_coverage", case_id=state["case_id"], reason=exc.reason)
            return _halt(state, "the patient's insurance coverage couldn't be read")
        step(state["case_id"], "eligibility", payer=result.payer, plan=result.plan_id)
        plans = {p.id: p for p in deps.catalog.plans}
        if result.plan_id not in plans or not plans[result.plan_id].supported:
            log.warning(
                "unsupported_plan",
                case_id=state["case_id"],
                payer=result.payer,
                plan=result.plan_id,
            )
            return {
                **_halt(state, "this patient's insurance plan isn't supported yet"),
                "eligibility": result,
            }
        return {"eligibility": result}

    def split_regimen(state: CaseState) -> CaseState:
        drugs, unknown = [], []
        for item in state["event"].drugs:
            code = item.hcpcs.strip().upper()
            drug, product = deps.catalog.drug_for_code(code), deps.catalog.product_for_code(code)
            if drug is None or product is None:
                if code not in unknown:
                    unknown.append(code)
                continue
            drugs.append(OrderedDrug(drug.id, drug.role, code, product.name, item.dose))
        step(
            state["case_id"],
            "split_regimen",
            codes=[i.hcpcs for i in state["event"].drugs],
            unsupported=unknown,
        )
        if unknown:
            # Only well-formed codes reach the log: a malformed value is free text from the event.
            codes = [c for c in unknown if HCPCS_PATTERN.match(c)]
            log.warning(
                "unsupported_drug_codes",
                case_id=state["case_id"],
                codes=codes,
                malformed=len(unknown) - len(codes),
            )
        return {"drugs": drugs, "unsupported": unknown}

    def pa_requirements(state: CaseState) -> CaseState:
        plan_id = state["eligibility"].plan_id
        try:
            pa_list = deps.pa_lists.for_plan(plan_id)
            results = [
                DrugResult(
                    d.drug_id,
                    d.hcpcs,
                    d.product,
                    d.role,
                    decide(pa_list, d.hcpcs, on=state["event"].ordered_on),
                )
                for d in state["drugs"]
            ]
        except UnsupportedPlan as exc:
            step(state["case_id"], "pa_requirements", plan=plan_id, outcome="unsupported")
            payer = state["eligibility"].payer
            log.warning(
                "no_pa_list",
                case_id=state["case_id"],
                payer=payer,
                plan=plan_id,
                error=type(exc).__name__,
                detail=str(exc),
            )
            if isinstance(exc, PaListNotActive):
                return _halt(state, "this plan's PA list hasn't passed its checks yet")
            return _halt(state, "there's no list yet of which drugs need PA under this plan")
        except InvalidCode as exc:
            step(state["case_id"], "pa_requirements", plan=plan_id, outcome="unsupported")
            return _halt(state, str(exc))
        step(
            state["case_id"],
            "pa_requirements",
            plan=plan_id,
            decisions={r.hcpcs: r.pa_required for r in results if r.pa},
        )
        unsupported = [
            DrugResult(
                drug_id=None,
                hcpcs=code,
                product=code,  # the order event carries no product name, so the code is shown
                role=UNSUPPORTED_ROLE,
                pa=None,
                outcome="NEEDS_HUMAN_REVIEW",
                notes=[UNSUPPORTED_NOTE],
            )
            for code in state.get("unsupported", [])
        ]
        return {"results": results + unsupported}

    def evaluate_criteria(state: CaseState) -> CaseState:
        results = state["results"]
        drugs = {d.hcpcs: d for d in state["drugs"]}
        regimen = frozenset(d.drug_id for d in state["drugs"])
        bundled_target = any(
            r.pa_required and r.role == "target" and r.bundle == "regimen" for r in results
        )
        for result in results:
            if not result.pa_required:
                result.outcome = "NO_PA_REQUIRED"
            elif result.role == "target":
                evaluate_target_drug(
                    deps,
                    state["case_id"],
                    state["bundle"],
                    state["eligibility"].plan_id,
                    regimen,
                    drugs[result.hcpcs],
                    result,
                )
            elif bundled_target:
                result.notes.append("part of the regimen request; decided with the target drug")
            else:
                result.outcome = "NEEDS_HUMAN_REVIEW"
                result.notes.append("PA is required but no reviewed criteria exist for this drug")
        return {"results": results}

    def needs_evaluation(state: CaseState) -> str:
        if state.get("halted"):
            return "finalize"
        if state.get("unsupported"):
            return "pa_answers_only"
        return "evaluate_criteria" if any(r.pa_required for r in state["results"]) else "no_pa"

    def pa_answers_only(state: CaseState) -> CaseState:
        """Task 28: with an unsupported code in the order, no drug's criteria are checked and
        no model call is made; a person takes it from the PA answers."""
        for result in state["results"]:
            if result.role == UNSUPPORTED_ROLE:
                continue
            # pa_required and unsupported decide the outcome; confidence never comes into it.
            result.outcome = drug_outcome(
                DrugInputs(pa_required=result.pa_required, unsupported=True), "low"
            )
            if result.outcome == "NEEDS_HUMAN_REVIEW":
                result.notes.append(NOT_CHECKED_NOTE)
        return {"results": state["results"]}

    def no_pa(state: CaseState) -> CaseState:
        for result in state["results"]:
            result.outcome = "NO_PA_REQUIRED"
        return {"results": state["results"]}

    def drafts(state: CaseState) -> CaseState:
        draft_messages(
            deps, state["case_id"], state["eligibility"], state["bundle"], state["results"]
        )
        return {}

    def go_on(next_node: str) -> Any:
        return lambda state: "finalize" if state.get("halted") else next_node

    graph = StateGraph(CaseState)
    for name, fn in [
        ("load_chart", load_chart),
        ("eligibility", eligibility),
        ("split_regimen", split_regimen),
        ("pa_requirements", pa_requirements),
        ("evaluate_criteria", evaluate_criteria),
        ("no_pa", no_pa),
        ("pa_answers_only", pa_answers_only),
        ("drafts", drafts),
        ("finalize", lambda state: {}),
    ]:
        graph.add_node(name, fn)
    graph.add_edge(START, "load_chart")
    graph.add_conditional_edges("load_chart", go_on("eligibility"), ["eligibility", "finalize"])
    graph.add_conditional_edges(
        "eligibility", go_on("split_regimen"), ["split_regimen", "finalize"]
    )
    graph.add_conditional_edges(
        "split_regimen", go_on("pa_requirements"), ["pa_requirements", "finalize"]
    )
    graph.add_conditional_edges(
        "pa_requirements",
        needs_evaluation,
        ["evaluate_criteria", "no_pa", "pa_answers_only", "finalize"],
    )
    graph.add_edge("evaluate_criteria", "drafts")
    graph.add_edge("no_pa", "finalize")
    graph.add_edge("pa_answers_only", "finalize")
    graph.add_edge("drafts", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


def _case_confidence(
    results: list[DrugResult], thresholds: Thresholds
) -> tuple[Level | None, float | None]:
    """Lowest drug confidence. A drug decided only by its PA answer scores at its level's
    threshold; a drug sent to human review without an evaluation counts as Low."""
    levels: list[tuple[Level, float]] = []
    for r in results:
        if r.confidence is not None:
            levels.append((r.confidence.level, r.confidence.score))
        elif r.outcome == "NEEDS_HUMAN_REVIEW":
            levels.append(("low", 0.0))
        elif r.pa is not None and r.outcome is not None:
            score = thresholds.high if r.pa.confidence == "high" else thresholds.medium
            levels.append((r.pa.confidence, score))
    if not levels:
        return None, None
    level = min((lvl for lvl, _ in levels), key=_LEVEL_RANK.__getitem__)
    return level, min(score for _, score in levels)


def _blocker_notes(results: list[DrugResult]) -> list[str]:
    """The notes that explain why a person must review the case, labelled with their drug.
    Other drug notes stay on their drug only, so the case header doesn't repeat them."""
    return [
        f"{r.product}: {note}"
        for r in results
        if r.outcome == "NEEDS_HUMAN_REVIEW"
        for note in r.notes
    ]


def run_case(
    deps: WorkflowDeps,
    case_id: str,
    event: EhrOrderEvent,
    current: CaseStatus = CaseStatus.NEW,
) -> CaseRunResult:
    """Run the workflow for one case. Records the start (→ CHECKING) and returns the end
    transition in `transitions[-1]` WITHOUT recording it: the caller saves it in the same
    transaction as the results, so a case can never show an outcome without its evidence.
    Never raises for data problems; an unexpected error is the worker's to handle."""
    deps.recorder.clear_drafts(case_id)
    transitions: list[Transition] = []
    if current != CaseStatus.CHECKING:  # already CHECKING when retrying after a crash mid-run
        start = transition(current, CaseStatus.CHECKING, actor="agent", reason="workflow started")
        deps.recorder.transition(case_id, start)
        transitions.append(start)
    final: CaseState = build_graph(deps).invoke({"case_id": case_id, "event": event, "reasons": []})
    results = final.get("results", [])
    # The header shows blockers only; the audit transition keeps every note (Task 23).
    case_reasons = list(final.get("reasons", []))
    reasons = case_reasons + _blocker_notes(results)
    audit_reasons = case_reasons + [n for r in results for n in r.notes]
    outcomes: list[Outcome] = [r.outcome for r in results if r.outcome is not None]
    status = "NEEDS_HUMAN_REVIEW" if final.get("halted") else route_case(outcomes)
    level, score = _case_confidence(results, deps.settings.confidence)
    end = transition(
        CaseStatus.CHECKING,
        CaseStatus(status),
        actor="agent",
        reason="; ".join(audit_reasons) or status,
    )
    transitions.append(end)
    return CaseRunResult(
        case_id=case_id,
        status=status,
        drugs=results,
        reasons=reasons,
        confidence_level=level,
        confidence_score=score,
        eligibility=final.get("eligibility"),
        used_unreviewed_criteria=any(r.unreviewed_criteria for r in results),
        unconfirmed_stand_ins=sum(
            1 for r in results for v in r.results if v.status == "met_fda_stand_in"
        ),
        transitions=transitions,
    )
