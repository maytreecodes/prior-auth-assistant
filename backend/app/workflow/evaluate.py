"""Evaluate one target drug's reviewed criteria against the chart (design §7, evaluate_criteria →
verify_citations → score_confidence). The model judges; code verifies, adjusts and routes."""

import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Literal

from pydantic import BaseModel, Field

from app.adapters.llm.structured import StructuredLlm
from app.domain.attestation import attestation_missing
from app.domain.cascade import RiskInput, Rule, SelfRating, risky
from app.domain.citations import (
    citing_chunks,
    verify_criterion_result,
)
from app.domain.confidence import Confidence, ConfidenceInputs, score_confidence
from app.domain.conflict_override import force_unknown_on_conflicts
from app.domain.conflicts import Conflict, find_conflicts
from app.domain.criteria import (
    AmbiguousIndication,
    CriteriaError,
    CriteriaNotFound,
    CriteriaSet,
    Criterion,
    IncompleteReview,
    Indication,
    InvalidCriteria,
    NoMatchingIndication,
    ProductCriterion,
    UnreviewedCriteria,
    select_indication,
)
from app.domain.pa_requirements import PaDecision
from app.domain.policy_version import same_policy_version, version_changed_note
from app.domain.results import (
    ChartCitation,
    CriterionResult,
    PolicyCitation,
    VerifiedResult,
)
from app.domain.routing import DrugInputs, Outcome, drug_outcome
from app.logging_setup import get_logger
from app.ports.chart import FhirBundle
from app.ports.llm import ChatBackend, FailureKind, LlmSuccess
from app.ports.policy import PolicyChunk, PolicyDocumentInfo, PolicyRetriever
from app.prompts import PromptError, load_prompt
from app.workflow.chart_view import case_facts, render_chart
from app.workflow.deps import WorkflowDeps
from app.workflow.recorder import StepRecord

Kind = Literal["criterion", "exclusion", "product"]
log = get_logger()

# The note on a drug for each answer to a rule that isn't on its reviewed list. The eval counts it.
INVENTED_NOTE = "the AI answered a rule that isn't on the reviewed list; that answer was ignored"
PROMPT_ID, PROMPT_VERSION = "criterion_eval", 3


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
    # Only meaningful for a criterion with a policy exception (`human_review_if`).
    exception_applies: bool = False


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


@dataclass
class DrugResult:
    drug_id: str | None  # None: a code the catalog doesn't support (Task 28)
    hcpcs: str
    product: str
    role: str
    pa: PaDecision | None
    outcome: Outcome | None = None  # None: part of a regimen request decided by its target drug
    results: list[VerifiedResult] = field(default_factory=list)
    kinds: dict[str, Kind] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    # product rule id → the products it names as preferred (Task 33: named in the care-team note)
    preferred: dict[str, tuple[str, ...]] = field(default_factory=dict)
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


class _Sources:
    """The cited documents' chunks and register rows, read once per drug through the port."""

    def __init__(self, retriever: PolicyRetriever, case_id: str) -> None:
        self._retriever = retriever
        self._case_id = case_id
        self._chunks: dict[str, list[PolicyChunk]] = {}
        self._info: dict[str, PolicyDocumentInfo | None] = {}

    def chunks(self, document_id: str) -> list[PolicyChunk]:
        if document_id not in self._chunks:
            self._chunks[document_id] = self._retriever.document_chunks(document_id)
            if not self._chunks[document_id]:
                # Every criterion citing it will be Unknown; usually a missing or failed ingest.
                log.warning(
                    "policy_document_has_no_chunks",
                    case_id=self._case_id,
                    document_id=document_id,
                )
        return self._chunks[document_id]

    def info(self, document_id: str) -> PolicyDocumentInfo | None:
        if document_id not in self._info:
            self._info[document_id] = self._retriever.document_info(document_id)
        return self._info[document_id]

    def chunks_for(
        self, text: str, document_id: str, section: str, criterion_id: str
    ) -> tuple[str, ...]:
        """The chunks a criterion is cited from (chosen once, by code). Logs when none hold it."""
        chunks = self.chunks(document_id)
        found = citing_chunks(text, chunks, section=section)
        if chunks and not found:
            log.warning(
                "criterion_text_not_in_chunks",
                case_id=self._case_id,
                document_id=document_id,
                criterion_id=criterion_id,
            )
        return found

    def cite(
        self,
        quote: str,
        document_id: str,
        section: str,
        page: int | None,
        chunk_ids: tuple[str, ...],
    ) -> PolicyCitation:
        """A citation of `document_id` on the given chunks, with details from its register row."""
        info = self.info(document_id)
        return PolicyCitation(
            quote=quote,
            document_id=document_id,
            section=section,
            page=page,
            version=info.version if info else None,
            as_of=info.retrieved if info else None,
            url=info.url if info else None,
            chunk_ids=chunk_ids,
        )


@dataclass(frozen=True)
class _Item:
    criterion: Criterion
    kind: Kind
    text: str  # what the model judges and the policy quote is verified against
    stand_in: bool  # defers to NCCN → judged against the FDA label (FR-4a)
    source_doc: str  # the criterion's own `document`, the file's policy, or the FDA label
    section: str  # the reviewed label, never a chunk heading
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
                doc = c.document or criteria.policy_id
                items.append(_Item(c, kind, c.text, False, doc, c.section, c.page))
    return items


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
        if item.criterion.human_review_if:
            lines.append(f'  exception: "{item.criterion.human_review_if}"')
    return "\n".join(lines)


def _to_result(
    verdict: LlmVerdict, item: _Item, sources: _Sources, chunk_ids: tuple[str, ...]
) -> CriterionResult:
    """The model's verdict as a claim to verify. Its citation's document, section, page and
    chunks are set by code; only the quote and the chart evidence come from the model."""
    policy = None
    if verdict.policy_quote.strip():
        policy = sources.cite(
            verdict.policy_quote, item.source_doc, item.section, item.page, chunk_ids
        )
    return CriterionResult(
        criterion_id=item.criterion.id,  # the reviewed id, never the model's spelling of it
        status=verdict.status,
        policy=policy,
        charts=tuple(ChartCitation(c.resource, c.path, c.quote) for c in verdict.chart_evidence),
        reasons=verdict.reasons,
        exception_reported=verdict.exception_applies,
    )


def _unknown(item: _Item, note: str) -> VerifiedResult:
    return VerifiedResult(
        item.criterion.id, "unknown", False, False, None, (), "", note, item.criterion.caution
    )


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


def _criteria_error_note(exc: CriteriaError) -> str:
    """Task 24 AC11/AC14: why a drug's rules can't be used, in plain words with no file or policy
    ID and no drug name (the drug card and the header label name it). The raw error is logged."""
    if isinstance(exc, CriteriaNotFound):
        return "no reviewed rules are on file"
    if isinstance(exc, InvalidCriteria):
        return "the rules file failed its integrity check"
    if isinstance(exc, UnreviewedCriteria):
        return "the rules haven't been reviewed by a person yet"
    if isinstance(exc, IncompleteReview):
        return "the rules review is incomplete: it needs both a reviewer and a date"
    if isinstance(exc, NoMatchingIndication):
        return "none of the uses the policy covers matches this patient"
    if isinstance(exc, AmbiguousIndication):
        return "more than one use the policy covers could match; a person must choose"
    return "the rules couldn't be used"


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
        result.notes.append("no policy for this plan covers this drug")
        return
    try:
        loaded = deps.criteria.load(doc, drug.drug_id)
        indication = select_indication(loaded.criteria, case_facts(bundle, regimen, drug.drug_id))
    except CriteriaError as exc:
        result.outcome = "NEEDS_HUMAN_REVIEW"
        result.notes.append(_criteria_error_note(exc))
        log.warning("criteria_unusable", case_id=case_id, error=type(exc).__name__, detail=str(exc))
        return
    criteria = loaded.criteria
    result.policy_id, result.criteria_sha256 = criteria.policy_id, loaded.file_sha256
    result.unreviewed_criteria = loaded.unreviewed

    sources = _Sources(deps.retriever, case_id)
    _check_policy_version(deps, case_id, criteria, sources, result)
    note = criteria.preferred_product_note(drug.hcpcs, drug.product)
    if note:
        result.notes.append(note)
        log.info("preferred_product_note", case_id=case_id, hcpcs=drug.hcpcs)
    items = _items(criteria, indication, drug)
    item_chunks = {
        i.criterion.id: sources.chunks_for(i.text, i.source_doc, i.section, i.criterion.id)
        for i in items
    }
    ctx = _Context(deps, case_id, drug, indication, bundle, sources, item_chunks)
    cascade = deps.fast_llm_backend is not None
    first = _call_model(
        ctx, deps.fast_llm_backend or deps.llm_backend, items, "fast" if cascade else None
    )
    if items:  # as before: a drug with no criteria to ask about records no model step
        deps.recorder.step(case_id, first.step)
    if first.note:
        result.notes.append(first.note)

    final: dict[str, VerifiedResult] = {}
    for item in items:
        cid = item.criterion.id
        result.kinds[cid], result.texts[cid] = item.kind, item.text
        if isinstance(item.criterion, ProductCriterion):
            result.preferred[cid] = item.criterion.preferred_products
        missing = _missing_note(first)
        final[cid] = _verify_item(ctx, item, first.verdicts.get(cid), missing)
    _drop_invented(result, case_id, first.verdicts, {i.criterion.id for i in items})

    kept, parse_failure = [first], first.failed
    # A refused prompt (chart text with a data delimiter) would be refused again for each re-check.
    if cascade and first.step.validation != "prompt_refused":
        kept, parse_failure = _cascade(ctx, result, items, first, final)
    if parse_failure and first.note is None:  # a refused prompt already says why
        result.notes.append(_no_answer_note(first.step.validation))
    checked = [final[i.criterion.id] for i in items]
    adjusted = attestation_missing(
        checked, {i.criterion.id: i.criterion.evidence_needed for i in items}
    )
    for old, new in zip(checked, adjusted, strict=True):
        if new is not old:  # Task 29: the model's "not met" on absence became missing evidence
            log.info("attestation_missing", case_id=case_id, criterion_id=new.criterion_id)
    result.results += adjusted
    retry = any(c.retried for c in kept)
    self_rating = _lowest(c.self_rating for c in kept)

    conflicts = find_conflicts(bundle, {m for i in items for m in i.criterion.biomarkers})
    if conflicts:
        _apply_conflicts(ctx, result, items, conflicts)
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


def _apply_conflicts(
    ctx: "_Context",
    result: DrugResult,
    items: list[_Item],
    conflicts: list[Conflict],
) -> None:
    """Task 26: the rules a conflict touches become Unknown. The drug note is plain words; the
    Observation references and what each rule said before go in an audit step only, never on
    screen or in the log."""
    ruled = {i.criterion.id: i.criterion.biomarkers for i in items if i.kind != "product"}
    original = result.results
    result.results = force_unknown_on_conflicts(original, ruled, conflicts)
    forced = {
        new.criterion_id: {"status": old.status, "note": old.verification_note}
        for old, new in zip(original, result.results, strict=True)
        if new is not old
    }
    ctx.deps.recorder.step(
        ctx.case_id,
        StepRecord(
            node="conflict_check",
            inputs={"drug": ctx.drug.drug_id, "hcpcs": ctx.drug.hcpcs},
            output={
                "conflicts": [
                    {"biomarker": c.biomarker, "resources": list(c.resources)} for c in conflicts
                ],
                "forced_unknown": forced,
            },
        ),
    )
    for c in conflicts:
        result.notes.append(f"the chart has results for {c.biomarker} that disagree")
        log.warning(
            "conflicting_results",
            case_id=ctx.case_id,
            drug=ctx.drug.drug_id,
            biomarker=c.biomarker,
        )


def _check_policy_version(
    deps: WorkflowDeps,
    case_id: str,
    criteria: CriteriaSet,
    sources: "_Sources",
    result: DrugResult,
) -> None:
    """Task 35 (warn only): the criteria file's own policy, never a document cited from it, is
    compared with the version the registry holds now. A change adds a note, an audit step and a
    warning; the case carries on as normal."""
    doc = criteria.policy_id
    info = sources.info(doc)
    if info is None or not info.version:
        log.info("policy_version_missing", case_id=case_id, document_id=doc)
        return
    if same_policy_version(criteria.policy_version, info.version):
        return
    result.notes.append(version_changed_note(criteria.policy_version, info.version))
    versions = {"reviewed": criteria.policy_version, "now": info.version}
    deps.recorder.step(
        case_id,
        StepRecord(node="policy_version_check", inputs={"document_id": doc}, output=versions),
    )
    log.warning("policy_version_changed", case_id=case_id, document_id=doc, **versions)


UNREACHABLE = "the model couldn't be reached"
_UNREACHABLE_KINDS: frozenset[FailureKind] = frozenset({"provider_error", "provider_unavailable"})


def _missing_note(call: "_Call") -> str:
    """Why a criterion has no answer. A failed call is "parse failure" only when the answer was
    unreadable (or the prompt refused, as before); a timeout or provider error says so (Task 33)."""
    if not call.failed:
        return "the model gave no result"
    return UNREACHABLE if call.step.validation in _UNREACHABLE_KINDS else "parse failure"


def _no_answer_note(validation: str | None) -> str:
    """Why a drug's criteria call gave no usable answer, so the case header can say so."""
    if validation == "parse_failure":
        return (
            "the model's answer couldn't be read, even after a retry;"
            " its criteria are marked unknown"
        )
    if validation in ("provider_error", "provider_unavailable"):
        return "the model couldn't be reached; its criteria are marked unknown"
    return f"the model gave no usable answer ({validation}); its criteria are marked unknown"


def _chunk_ids(items: list[_Item], item_chunks: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    """The chunks the criteria are cited from, in criterion order and once each (audit step)."""
    seen: dict[str, None] = {}
    for item in items:
        for cid in item_chunks[item.criterion.id]:
            seen.setdefault(cid, None)
    return tuple(seen)


def _bare_id(criterion_id: str) -> str:
    return criterion_id.strip().strip("[]").strip()


_RATING_ORDER: dict[SelfRating, int] = {"low": 0, "medium": 1, "high": 2}


@dataclass(frozen=True)
class _Context:
    """What every model call and verification for one target drug shares."""

    deps: WorkflowDeps
    case_id: str
    drug: OrderedDrug
    indication: Indication
    bundle: FhirBundle
    sources: _Sources
    item_chunks: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class _Call:
    """One model call's answers. `step` is recorded by the caller, in a fixed order, so calls can
    run on worker threads without touching the recorder."""

    verdicts: dict[str, LlmVerdict]
    failed: bool  # no usable answer: prompt refused, provider error or parse failure
    retried: bool
    self_rating: SelfRating | None
    note: str | None
    step: StepRecord


def _call_model(
    ctx: _Context,
    backend: ChatBackend,
    items: list[_Item],
    pass_name: str | None,
    rule: Rule | None = None,
) -> _Call:
    """One call covering `items`. Never raises. `pass_name` (cascade only) and `rule` (careful
    pass only) go in the audit step's inputs."""
    drug = ctx.drug
    chunk_ids = _chunk_ids(items, ctx.item_chunks)
    criteria = [i.criterion.id for i in items]
    inputs: dict[str, object] = {"drug": drug.drug_id, "hcpcs": drug.hcpcs}
    if pass_name is not None:
        inputs |= {"criteria": criteria, "pass": pass_name}
        if rule is not None:
            inputs["rule"] = rule
    step = StepRecord(
        node="evaluate_criteria",
        inputs=inputs,
        prompt_id=PROMPT_ID,
        prompt_version=PROMPT_VERSION,
        retrieved_chunk_ids=chunk_ids,
    )
    if not items:
        return _Call({}, False, False, None, None, step)
    try:
        prompt = load_prompt(PROMPT_ID, PROMPT_VERSION).render(
            drug=f"{drug.product} ({drug.drug_id}, {drug.hcpcs})",
            indication=ctx.indication.label,
            criteria=_criteria_block(items),
            chart=render_chart(ctx.bundle),
        )
    except PromptError as exc:  # e.g. chart text containing a data delimiter (injection)
        refused = replace(step, validation="prompt_refused")
        return _Call({}, True, False, None, f"not sent to the model: {exc}", refused)
    started = time.monotonic()
    outcome = StructuredLlm(backend).complete(prompt, LlmEvaluation)
    latency = int((time.monotonic() - started) * 1000)
    if isinstance(outcome, LlmSuccess):
        # Models sometimes echo the list formatting ("[II.U.1-stage]"); match on the bare id.
        verdicts = {_bare_id(v.criterion_id): v for v in outcome.value.results}
        done = replace(
            step,
            # With the cascade off, only a successful call lists its criteria (the audit shape
            # before Task 19); with it on, every step does.
            inputs={**inputs, "criteria": criteria},
            output=outcome.value.model_dump(),
            provider=outcome.provider,
            model=outcome.model,
            raw_output=outcome.raw_outputs[-1],
            validation="ok" if outcome.attempts == 1 else "ok_after_retry",
            latency_ms=latency,
        )
        retried = outcome.attempts > 1
        return _Call(verdicts, False, retried, outcome.value.self_confidence, None, done)
    failed = replace(
        step,
        provider=outcome.provider,
        model=outcome.model,
        raw_output="\n---\n".join(outcome.raw_outputs) or None,
        validation=outcome.kind,
        latency_ms=latency,
        output={"reason": outcome.reason},
    )
    return _Call({}, True, False, None, None, failed)


def _verify_item(
    ctx: _Context, item: _Item, verdict: LlmVerdict | None, missing_note: str
) -> VerifiedResult:
    """One criterion's answer, checked by code (FR-4/FR-5)."""
    chunks = ctx.item_chunks[item.criterion.id]
    if not chunks:
        # The reviewed text isn't in the ingested document, so nothing the model says about
        # it can be checked, even a verdict with no quote (missing evidence, absence). The
        # model's reasons are kept so the Unknown can be explained afterwards.
        unknown = _unknown(item, f"criterion text not found in the chunks of {item.source_doc}")
        return replace(unknown, reasons=verdict.reasons) if verdict else unknown
    if verdict is None:
        return _unknown(item, missing_note)
    verified = verify_criterion_result(
        _to_result(verdict, item, ctx.sources, chunks),
        ctx.bundle,
        item.text,
        item.criterion.evidence_groups,
        not_met_by_absence=item.kind in ("exclusion", "product"),
        document_chunks=ctx.sources.chunks(item.source_doc),
        human_review_if=item.criterion.human_review_if,
        caution=item.criterion.caution,
    )
    return _adjust_stand_in(verified) if item.stand_in else verified


def _drop_invented(
    result: DrugResult, case_id: str, verdicts: dict[str, LlmVerdict], asked: set[str]
) -> None:
    """Answers for ids that aren't reviewed criteria of this drug are invented: drop and note."""
    for extra in [k for k in verdicts if k not in asked]:  # the model's order, stable
        result.notes.append(INVENTED_NOTE)
        log.warning("invented_criterion_dropped", case_id=case_id, criterion_id=extra)


def _risk_input(
    item: _Item, verified: VerifiedResult, item_chunks: dict[str, tuple[str, ...]], first: _Call
) -> RiskInput:
    verdict = first.verdicts.get(item.criterion.id)
    return RiskInput(
        criterion_id=item.criterion.id,
        kind=item.kind,
        status=verified.status,
        evidence_groups=item.criterion.evidence_groups,
        in_policy_chunks=bool(item_chunks[item.criterion.id]),
        exception_reported=bool(
            verdict and verdict.exception_applies and item.criterion.human_review_if
        ),
    )


def _cascade(
    ctx: _Context,
    result: DrugResult,
    items: list[_Item],
    first: _Call,
    final: dict[str, VerifiedResult],
) -> tuple[list[_Call], bool]:
    """Task 19: code picks the risky fast answers and the careful pass replaces them in `final`.

    Returns (kept calls, parse failure), the AC6 rule for confidence and routing:
    - Confidence (retries, self-rating) uses only the calls whose answers were kept. The fast
      call counts only if some criterion still holds its answer. A criterion whose text isn't in
      the policy chunks never does: it is Unknown whatever the model said.
    - A fast parse failure counts only if a criterion that could be answered (its text is in the
      chunks) got no careful answer. A careful answer that then fails its citation check is
      Unknown on its own, so it still repairs the parse failure.
    """
    risk = risky(
        [_risk_input(i, final[i.criterion.id], ctx.item_chunks, first) for i in items],
        ctx.bundle,
        fast_self_rating=first.self_rating,
    )
    repaired = _careful_pass(ctx, result, items, risk, final)
    answered = {cid for cid, _ in repaired}
    answerable = {i.criterion.id for i in items if ctx.item_chunks[i.criterion.id]}
    fast_used = any(cid not in risk and cid in first.verdicts for cid in answerable)
    kept = ([first] if fast_used else []) + [call for _, call in repaired]
    return kept, first.failed and bool(answerable - answered)


def _careful_pass(
    ctx: _Context,
    result: DrugResult,
    items: list[_Item],
    risk: dict[str, Rule],
    final: dict[str, VerifiedResult],
) -> list[tuple[str, _Call]]:
    """Re-check each risky criterion alone on the normal chain (thinking on), in parallel. The
    careful answer replaces the fast one in `final`; a failed re-check is Unknown, never the fast
    answer. Returns the re-checks whose answers were kept, in criterion order."""
    risky_items = [i for i in items if i.criterion.id in risk]
    if not risky_items:
        return []
    workers = min(ctx.deps.settings.llm.cascade.max_parallel, len(risky_items))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="careful") as pool:
        futures = [
            pool.submit(
                _call_model, ctx, ctx.deps.llm_backend, [i], "careful", risk[i.criterion.id]
            )
            for i in risky_items
        ]
        calls = [f.result() for f in futures]  # criterion order, whatever order they finished
    kept = []
    for item, call in zip(risky_items, calls, strict=True):
        cid = item.criterion.id
        ctx.deps.recorder.step(ctx.case_id, call.step)
        verdict = call.verdicts.get(cid)
        if call.failed:
            reason = call.step.validation or "error"
            final[cid] = _unknown(item, f"careful re-check failed: {reason}")
            log.warning(
                "careful_recheck_failed", case_id=ctx.case_id, criterion_id=cid, validation=reason
            )
        elif verdict is None:
            final[cid] = _unknown(item, "careful re-check gave no result")
        else:
            final[cid] = _verify_item(ctx, item, verdict, "careful re-check gave no result")
            kept.append((cid, call))
        # An answer for another reviewed criterion is out of scope here: ignored, not invented.
        _drop_invented(result, ctx.case_id, call.verdicts, {i.criterion.id for i in items})
    log.info(
        "cascade_rechecked",
        case_id=ctx.case_id,
        drug=ctx.drug.drug_id,
        rechecked=len(risky_items),
        kept=len(kept),
        rules={rule: list(risk.values()).count(rule) for rule in sorted(set(risk.values()))},
    )
    return kept


def _lowest(ratings: Iterable[SelfRating | None]) -> SelfRating | None:
    lowest: SelfRating | None = None
    for rating in ratings:
        if rating is not None and (lowest is None or _RATING_ORDER[rating] < _RATING_ORDER[lowest]):
            lowest = rating
    return lowest
