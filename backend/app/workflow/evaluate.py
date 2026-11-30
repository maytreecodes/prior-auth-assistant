"""Evaluate one target drug's reviewed criteria against the chart (design §7, evaluate_criteria →
verify_citations → score_confidence). The model judges; code verifies, adjusts and routes."""

import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.adapters.llm.structured import StructuredLlm
from app.domain.citations import verify_chart_citation, verify_criterion_result
from app.domain.confidence import Confidence, ConfidenceInputs, score_confidence
from app.domain.conflicts import find_conflicts
from app.domain.criteria import (
    CriteriaError,
    CriteriaSet,
    Criterion,
    Indication,
    ProductCriterion,
    select_indication,
)
from app.domain.pa_requirements import PaDecision
from app.domain.results import (
    ChartCitation,
    CriterionResult,
    PolicyCitation,
    VerifiedResult,
)
from app.domain.routing import DrugInputs, Outcome, drug_outcome
from app.logging_setup import get_logger
from app.ports.chart import FhirBundle
from app.ports.llm import LlmSuccess
from app.prompts import PromptError, load_prompt
from app.workflow.chart_view import case_facts, render_chart
from app.workflow.deps import WorkflowDeps
from app.workflow.recorder import StepRecord

Kind = Literal["criterion", "exclusion", "product"]
log = get_logger()
PROMPT_ID, PROMPT_VERSION = "criterion_eval", 2


class LlmChart(BaseModel):
    resource: str = Field(max_length=200)
    path: str = Field(max_length=200)
    quote: str = Field(max_length=2000)


class LlmVerdict(BaseModel):
    criterion_id: str = Field(max_length=100)
    status: Literal["met", "not_met", "missing_evidence", "unknown"]
    policy_quote: str = Field(default="", max_length=2000)
    chart_evidence: list[LlmChart] = Field(default_factory=list, max_length=12)
    reasons: str = Field(default="", max_length=2000)


class LlmEvaluation(BaseModel):
    results: list[LlmVerdict] = Field(max_length=40)
    self_confidence: Literal["high", "medium", "low"] = "medium"


@dataclass(frozen=True)
class OrderedDrug:
    drug_id: str
    role: str
    hcpcs: str
    product: str
    dose: str | None
    request_ref: str | None  # MedicationRequest/<id> in the chart, if the order is there


@dataclass
class DrugResult:
    drug_id: str
    hcpcs: str
    product: str
    role: str
    pa: PaDecision | None
    outcome: Outcome | None = None  # None: part of a regimen request decided by its target drug
    results: list[VerifiedResult] = field(default_factory=list)
    kinds: dict[str, Kind] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    confidence: Confidence | None = None
    notes: list[str] = field(default_factory=list)
    policy_id: str | None = None
    criteria_sha256: str | None = None
    unreviewed_criteria: bool = False

    @property
    def pa_required(self) -> bool:
        return bool(self.pa and self.pa.required)

    @property
    def bundle(self) -> str | None:
        return self.pa.bundle if self.pa else None


@dataclass(frozen=True)
class _Item:
    criterion: Criterion
    kind: Kind
    text: str  # what the model judges and the policy quote is verified against
    stand_in: bool  # defers to NCCN → judged against the FDA label (FR-4a)
    source_doc: str
    section: str
    page: int | None


def _items(criteria: CriteriaSet, indication: Indication, drug: OrderedDrug) -> list[_Item]:
    items = []
    groups: list[tuple[Kind, tuple[Criterion, ...]]] = [
        ("criterion", indication.criteria),
        ("exclusion", criteria.exclusions),
        (
            "product",
            tuple(p for p in criteria.product_criteria if drug.hcpcs in p.applies_to_products),
        ),
    ]
    for kind, members in groups:
        for c in members:
            ref = c.fda_label_ref
            if c.defers_to == "nccn" and ref is not None:
                items.append(_Item(c, kind, ref.text, True, ref.document, ref.section, None))
            else:
                items.append(_Item(c, kind, c.text, False, criteria.policy_id, c.section, c.page))
    return items


def _code_citation(bundle: FhirBundle, drug: OrderedDrug) -> ChartCitation | None:
    """A citation of the ordered HCPCS code, at its real index, checked like any other."""
    if not drug.request_ref:
        return None
    for i in range(5):
        path = f"medicationCodeableConcept.coding[{i}].code"
        cite = ChartCitation(drug.request_ref, path, drug.hcpcs)
        if verify_chart_citation(bundle, cite).ok:
            return cite
    return None


def _preferred_product_results(
    criteria: CriteriaSet, drug: OrderedDrug, bundle: FhirBundle
) -> list[tuple[ProductCriterion, VerifiedResult]]:
    """The ordered product is the insurer's preferred one → the rule is met, by code (G14)."""
    out = []
    chart = _code_citation(bundle, drug)
    for rule in criteria.product_criteria:
        if drug.hcpcs in rule.preferred_products and chart is not None:
            out.append(
                (
                    rule,
                    VerifiedResult(
                        criterion_id=rule.id,
                        status="met",
                        verified=True,
                        structured_evidence=True,
                        policy=PolicyCitation(
                            quote=rule.text,
                            document_id=criteria.policy_id,
                            section=rule.section,
                            page=rule.page,
                            version=criteria.policy_version,
                        ),
                        charts=(chart,),
                        reasons=f"{drug.product} ({drug.hcpcs}) is the insurer's preferred product",
                        verification_note="decided by rule: ordered product is preferred",
                    ),
                )
            )
    return out


def _criteria_block(items: list[_Item]) -> str:
    lines = []
    for item in items:
        label = {
            "criterion": "criterion",
            "exclusion": "EXCLUSION",
            "product": "PREFERRED-PRODUCT rule",
        }[item.kind]
        if item.stand_in:
            label += "; NCCN stand-in: judge against this FDA label text"
        needs = ", ".join(e.replace("|", " or ") for e in item.criterion.evidence_needed)
        lines.append(f'- [{item.criterion.id}] ({label}; evidence needed: {needs}): "{item.text}"')
    return "\n".join(lines)


def _to_result(verdict: LlmVerdict, item: _Item, criteria: CriteriaSet) -> CriterionResult:
    return CriterionResult(
        criterion_id=item.criterion.id,  # the reviewed id, never the model's spelling of it
        status=verdict.status,
        policy=PolicyCitation(
            quote=verdict.policy_quote,
            document_id=item.source_doc,
            section=item.section,
            page=item.page,
            version=None if item.stand_in else criteria.policy_version,
            as_of=criteria.as_of.isoformat(),
        )
        if verdict.policy_quote.strip()
        else None,
        charts=tuple(ChartCitation(c.resource, c.path, c.quote) for c in verdict.chart_evidence),
        reasons=verdict.reasons,
    )


def _unknown(item: _Item, note: str) -> VerifiedResult:
    return VerifiedResult(item.criterion.id, "unknown", False, False, None, (), "", note)


def _adjust_stand_in(v: VerifiedResult) -> VerifiedResult:
    """FR-4a: met against the FDA label → "Met (FDA-label stand-in)"; anything else → Unknown."""
    if v.status == "met":
        return VerifiedResult(**{**v.__dict__, "status": "met_fda_stand_in"})
    if v.status == "unknown":
        return v
    return VerifiedResult(
        **{
            **v.__dict__,
            "status": "unknown",
            "verification_note": "FDA label stand-in doesn't support it",
        }
    )


def evaluate_target_drug(
    deps: WorkflowDeps,
    case_id: str,
    bundle: FhirBundle,
    plan_id: str,
    regimen: frozenset[str],
    drug: OrderedDrug,
    result: DrugResult,
) -> None:
    """Fill `result` for a target drug that needs PA. Never raises for data problems: they
    become notes and route to human review."""
    doc = deps.catalog.covering_document(plan_id, drug.drug_id)
    if doc is None:
        result.outcome = "NEEDS_HUMAN_REVIEW"
        result.notes.append(f"no criteria policy covers {plan_id} × {drug.drug_id}")
        return
    try:
        loaded = deps.criteria.load(doc, drug.drug_id)
        indication = select_indication(loaded.criteria, case_facts(bundle, regimen, drug.drug_id))
    except CriteriaError as exc:
        result.outcome = "NEEDS_HUMAN_REVIEW"
        result.notes.append(str(exc))
        return
    criteria = loaded.criteria
    result.policy_id, result.criteria_sha256 = criteria.policy_id, loaded.file_sha256
    result.unreviewed_criteria = loaded.unreviewed

    for rule, verified in _preferred_product_results(criteria, drug, bundle):
        result.results.append(verified)
        result.kinds[rule.id], result.texts[rule.id] = "product", rule.text
    items = _items(criteria, indication, drug)
    verdicts, parse_failure, retry, self_rating, note = _ask_model(
        deps, case_id, drug, indication, items, bundle
    )
    if note:
        result.notes.append(note)

    for item in items:
        cid = item.criterion.id
        result.kinds[cid], result.texts[cid] = item.kind, item.text
        verdict = verdicts.pop(cid, None)
        if verdict is None:
            result.results.append(
                _unknown(item, "parse failure" if parse_failure else "the model gave no result")
            )
            continue
        verified = verify_criterion_result(
            _to_result(verdict, item, criteria),
            bundle,
            item.text,
            item.criterion.evidence_groups,
            not_met_by_absence=item.kind in ("exclusion", "product"),
        )
        result.results.append(_adjust_stand_in(verified) if item.stand_in else verified)
    for extra in verdicts:
        result.notes.append(f"dropped a result for {extra!r}: not a criterion in the reviewed list")
        log.warning("invented_criterion_dropped", case_id=case_id, criterion_id=extra)

    markers = {
        tag.split(":", 1)[1]
        for item in items
        for entry in item.criterion.evidence_needed
        for tag in entry.split("|")
        if tag.startswith("biomarker:")
    }
    conflicts = find_conflicts(bundle, markers)
    result.notes += [
        f"conflicting {c.biomarker} results: {', '.join(c.resources)}" for c in conflicts
    ]
    main = [r for r in result.results if result.kinds[r.criterion_id] != "exclusion"]
    exclusions = [r for r in result.results if result.kinds[r.criterion_id] == "exclusion"]
    result.confidence = score_confidence(
        ConfidenceInputs(
            results=main,
            parse_retry=retry,
            conflicting_evidence=bool(conflicts),
            model_self_rating=self_rating,
        ),
        deps.settings.confidence,
    )
    result.outcome = drug_outcome(
        DrugInputs(
            pa_required=True,
            criteria=main,
            exclusions=exclusions,
            parse_failure=parse_failure,
            conflicting_evidence=bool(conflicts),
        ),
        result.confidence.level,
    )


def _bare_id(criterion_id: str) -> str:
    return criterion_id.strip().strip("[]").strip()


def _ask_model(
    deps: WorkflowDeps,
    case_id: str,
    drug: OrderedDrug,
    indication: Indication,
    items: list[_Item],
    bundle: FhirBundle,
) -> tuple[dict[str, LlmVerdict], bool, bool, Literal["high", "medium", "low"] | None, str | None]:
    """One call per drug, covering all its criteria. Returns verdicts by id, parse failure,
    whether a retry was needed, the model's self-rating, and a note when it couldn't ask."""
    if not items:
        return {}, False, False, None, None
    try:
        prompt = load_prompt(PROMPT_ID, PROMPT_VERSION).render(
            drug=f"{drug.product} ({drug.drug_id}, {drug.hcpcs})",
            indication=indication.label,
            criteria=_criteria_block(items),
            chart=render_chart(bundle),
        )
    except PromptError as exc:  # e.g. chart text containing a data delimiter (injection)
        deps.recorder.step(
            case_id,
            StepRecord(
                node="evaluate_criteria",
                inputs={"drug": drug.drug_id, "hcpcs": drug.hcpcs},
                prompt_id=PROMPT_ID,
                prompt_version=PROMPT_VERSION,
                validation="prompt_refused",
            ),
        )
        return {}, True, False, None, f"not sent to the model: {exc}"
    started = time.monotonic()
    outcome = StructuredLlm(deps.llm_backend).complete(prompt, LlmEvaluation)
    latency = int((time.monotonic() - started) * 1000)
    if isinstance(outcome, LlmSuccess):
        # Models sometimes echo the list formatting ("[II.U.1-stage]"); match on the bare id.
        verdicts = {_bare_id(v.criterion_id): v for v in outcome.value.results}
        deps.recorder.step(
            case_id,
            StepRecord(
                node="evaluate_criteria",
                inputs={
                    "drug": drug.drug_id,
                    "hcpcs": drug.hcpcs,
                    "criteria": [i.criterion.id for i in items],
                },
                output=outcome.value.model_dump(),
                provider=outcome.provider,
                model=outcome.model,
                prompt_id=PROMPT_ID,
                prompt_version=PROMPT_VERSION,
                raw_output=outcome.raw_outputs[-1],
                validation="ok" if outcome.attempts == 1 else "ok_after_retry",
                latency_ms=latency,
            ),
        )
        return verdicts, False, outcome.attempts > 1, outcome.value.self_confidence, None
    deps.recorder.step(
        case_id,
        StepRecord(
            node="evaluate_criteria",
            inputs={"drug": drug.drug_id, "hcpcs": drug.hcpcs},
            provider=outcome.provider,
            model=outcome.model,
            prompt_id=PROMPT_ID,
            prompt_version=PROMPT_VERSION,
            raw_output="\n---\n".join(outcome.raw_outputs) or None,
            validation=outcome.kind,
            latency_ms=latency,
            output={"reason": outcome.reason},
        ),
    )
    return {}, True, False, None, None
