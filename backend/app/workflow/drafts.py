"""Draft the document request (NEEDS_DOCS) and the care-team note (NOT_MET), saved unsent in the
outbox for the coordinator (PRD FR-10, FR-11). The recipient is chosen by rule; the model writes
only the wording. If the model fails, a plain template is used and marked as such."""

from pydantic import BaseModel, Field

from app.adapters.llm.structured import StructuredLlm
from app.domain.doc_requests import choose_recipient
from app.ports.chart import EligibilityResult, FhirBundle
from app.ports.llm import LlmSuccess
from app.prompts import PromptError, load_prompt
from app.registry.catalog import Catalog
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import DrugResult
from app.workflow.recorder import OutboxDraft, StepRecord

ALTERNATIVES = (
    "Consider the insurer's preferred product if one applies, or request a peer-to-peer "
    "review with the insurer's medical director."
)
_NAMED_ALTERNATIVES = (
    "Consider the insurer's preferred product, {products}, or request a peer-to-peer review"
    " with the insurer's medical director."
)


def alternatives(result: DrugResult, catalog: Catalog) -> str:
    """Task 33: name the preferred products of the drug's unmet ("not met") product rules, in
    catalog order, with their codes; a code missing from the catalog is named by its code."""
    codes = {
        code
        for r in result.results
        if r.status == "not_met"
        for code in result.preferred.get(r.criterion_id, ())
    }
    if not codes:
        return ALTERNATIVES
    known = [p for d in catalog.drugs for p in d.products if p.hcpcs in codes]
    names = [f"{p.name} ({p.hcpcs})" for p in known]
    names += sorted(codes - {p.hcpcs for p in known})
    return _NAMED_ALTERNATIVES.format(products=" or ".join(names))


class DraftText(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=3000)


def _write(
    deps: WorkflowDeps, case_id: str, prompt_id: str, values: dict[str, str]
) -> tuple[DraftText | None, StepRecord]:
    try:
        rendered = load_prompt(prompt_id, 1).render(**values)
    except PromptError:
        return None, StepRecord(node=f"draft_{prompt_id}", validation="prompt_refused")
    outcome = StructuredLlm(deps.llm_backend).complete(rendered, DraftText)
    ok = isinstance(outcome, LlmSuccess)
    record = StepRecord(
        node=f"draft_{prompt_id}",
        inputs={k: v for k, v in values.items() if k in ("drug", "recipient")},  # no member id
        provider=outcome.provider,
        model=outcome.model,
        prompt_id=prompt_id,
        prompt_version=1,
        raw_output=outcome.raw_outputs[-1] if outcome.raw_outputs else None,
        validation="ok" if ok else getattr(outcome, "kind", "failure"),
    )
    return (outcome.value if isinstance(outcome, LlmSuccess) else None), record


def _line(result: DrugResult, criterion_id: str, status: str) -> str:
    text = result.texts.get(criterion_id, "")[:300]
    return f"- {criterion_id}: {text} ({status.replace('_', ' ')})"


def _lines(result: DrugResult, statuses: tuple[str, ...]) -> str:
    return "\n".join(
        _line(result, r.criterion_id, r.status) for r in result.results if r.status in statuses
    )


def draft_messages(
    deps: WorkflowDeps,
    case_id: str,
    eligibility: EligibilityResult,
    bundle: FhirBundle,
    results: list[DrugResult],
) -> None:
    for result in results:
        if result.drug_id is None:
            # Unreachable today (such cases skip `drafts`); it states the rule and narrows the
            # type: an unsupported code's row is never evaluated, so it never gets a draft.
            continue
        if result.outcome == "NEEDS_DOCS":
            missing = [r for r in result.results if r.status == "missing_evidence"]
            cited = [c.resource for r in missing for c in r.charts]
            choice = choose_recipient(bundle, cited)
            values = {
                "recipient": choice.recipient.replace("_", " "),
                "drug": result.product,
                "member_id": eligibility.member_id,
                "missing": _lines(result, ("missing_evidence",)),
            }
            text, record = _write(deps, case_id, "doc_request", values)
            deps.recorder.step(case_id, record)
            deps.recorder.add_outbox(
                case_id,
                OutboxDraft(
                    kind="document_request",
                    recipient=choice.recipient,
                    subject=text.subject
                    if text
                    else f"Documents needed for {result.product} prior authorization",
                    body=text.body
                    if text
                    else f"Please send the following for member {eligibility.member_id}:\n"
                    f"{values['missing']}",
                    drug_id=result.drug_id,
                    generated_by="llm" if text else "template",
                ),
            )
        elif result.outcome == "NOT_MET":
            values = {
                "drug": result.product,
                "member_id": eligibility.member_id,
                "reasons": _lines(result, ("not_met", "met")),
                "alternatives": alternatives(result, deps.catalog),
            }
            text, record = _write(deps, case_id, "care_team_note", values)
            deps.recorder.step(case_id, record)
            deps.recorder.add_outbox(
                case_id,
                OutboxDraft(
                    kind="care_team_note",
                    recipient="care_team",
                    subject=text.subject if text else f"{result.product}: policy criteria not met",
                    body=text.body
                    if text
                    else f"Criteria not met for member {eligibility.member_id}:\n"
                    f"{values['reasons']}\n{values['alternatives']}",
                    drug_id=result.drug_id,
                    generated_by="llm" if text else "template",
                ),
            )
