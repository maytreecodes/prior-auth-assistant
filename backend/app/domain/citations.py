"""Strict citation verification (design D10, PRD FR-4/FR-5).

Chart quotes:
- the resource must exist and the field path must hold a value;
- a coded/structured field (allow-listed below) must be quoted **whole**: a fragment like
  "detected" out of "EGFR exon 19 deletion detected" proves nothing;
- free text (notes, anything not allow-listed) needs a substantial quote on word boundaries.
Policy quotes must be a real quote (Task 4 rules) of the reviewed criterion's own text, found in
the 1–3 consecutive chunks of one section that the citation names (Task 7 AC8).
For biomarker criteria, a Met needs a verified citation for every biomarker group, each from an
Observation of that biomarker. Anything that fails becomes **Unknown**, with the reason.
"""

import base64
import binascii
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.config import MIN_OVERLAP_CHARS
from app.domain.criteria import normalise, quote_found
from app.domain.results import (
    ChartCitation,
    CriterionResult,
    PolicyCitation,
    VerifiedResult,
)
from app.ports.chart import FhirBundle
from app.ports.policy import PolicyChunk

_REF = re.compile(r"^([A-Za-z]+)/([A-Za-z0-9\-.]+)$")
_STEP = re.compile(r"^([A-Za-z]+)(?:\[(\d+)\])?$")
_CODED = r"(text|coding\[\d+\]\.(code|display))"
# Fields whose value is coded or short structured data, per resource type (an allow-list:
# anything else, e.g. DiagnosticReport.conclusion or a note, counts as free text).
_STRUCTURED: dict[str, re.Pattern[str]] = {
    "Observation": re.compile(
        rf"^(valueCodeableConcept\.{_CODED}|code\.{_CODED}|valueQuantity\.(value|unit))$"
    ),
    "Condition": re.compile(
        rf"^(code\.{_CODED}|stage\[\d+\]\.summary\.text"
        r"|extension\[\d+\]\.valueCodeableConcept\.text)$"
    ),
    "MedicationRequest": re.compile(
        rf"^(medicationCodeableConcept\.{_CODED}|dosageInstruction\[\d+\]\.text)$"
    ),
    "MedicationStatement": re.compile(rf"^(medicationCodeableConcept\.{_CODED}|status)$"),
    "Coverage": re.compile(r"^(class\[\d+\]\.value|payor\[\d+\]\.display)$"),
}
MIN_FREE_TEXT_QUOTE = 15
MAX_CITED_CHUNKS = 3
# Neighbouring chunks repeat the end of the previous one (app/ingest/chunking.py); the config
# refuses a chunk overlap below MIN_OVERLAP_CHARS. A shared run shorter than the detection limit
# is treated as coincidence. It sits below MIN_OVERLAP_CHARS because normalising can shorten an
# overlap (e.g. a leading space is dropped). With chunk_overlap 0, a coincidental repeat of 10+
# characters between neighbours is still cut; that can only fail a quote (Unknown), never pass one.
_MIN_DETECTED_OVERLAP = MIN_OVERLAP_CHARS // 2


@dataclass(frozen=True)
class Verification:
    ok: bool
    reason: str = ""
    structured: bool = False
    biomarker: str | None = None
    policy: PolicyCitation | None = None  # a verified policy citation, metadata from its chunks


def resolve_path(resource: dict[str, Any], path: str) -> str | None:
    """Follow `a.b[0].c`. An `attachment.data` value is base64-decoded to text. None if absent."""
    value: Any = resource
    for step in path.split("."):
        match = _STEP.match(step)
        if match is None or not isinstance(value, dict):
            return None
        value = value.get(match.group(1))
        if match.group(2) is not None:
            index = int(match.group(2))
            if not isinstance(value, list) or index >= len(value):
                return None
            value = value[index]
    if path.endswith("attachment.data") and isinstance(value, str):
        try:
            return base64.b64decode(value, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    return value if isinstance(value, str) else None


def _find(bundle: FhirBundle, kind: str, rid: str) -> dict[str, Any] | None:
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") == kind and r.get("id") == rid:
            found: dict[str, Any] = r
            return found
    return None


def biomarker_code(resource: dict[str, Any]) -> str | None:
    """The marker an Observation reports (its first code), as Rule B and citations read it."""
    if resource.get("resourceType") != "Observation":
        return None
    codings = resource.get("code", {}).get("coding", [])
    code = codings[0].get("code") if codings else None
    return str(code) if code else None


def _free_text_match(quote: str, value: str) -> bool:
    q, v = normalise(quote), normalise(value)
    if len(q) < MIN_FREE_TEXT_QUOTE:
        return False
    return re.search(rf"(?<!\w){re.escape(q)}(?!\w)", v) is not None


def verify_chart_citation(bundle: FhirBundle, citation: ChartCitation) -> Verification:
    if not normalise(citation.quote):
        return Verification(False, "empty chart quote")
    match = _REF.match(citation.resource)
    if match is None:
        return Verification(False, f"bad resource reference {citation.resource!r}")
    kind = match.group(1)
    resource = _find(bundle, kind, match.group(2))
    if resource is None:
        return Verification(False, f"no resource {citation.resource} in the chart")
    value = resolve_path(resource, citation.path)
    if value is None:
        return Verification(False, f"path {citation.path!r} has no value in {citation.resource}")
    pattern = _STRUCTURED.get(kind)
    if pattern is not None and pattern.match(citation.path):
        if normalise(citation.quote) != normalise(value):
            return Verification(
                False, f"quote not found as the whole value of {citation.resource} {citation.path}"
            )
        return Verification(True, structured=True, biomarker=biomarker_code(resource))
    if not _free_text_match(citation.quote, value):
        return Verification(False, f"quote not found in {citation.resource} {citation.path}")
    return Verification(True, structured=False, biomarker=biomarker_code(resource))


def _overlap(left: str, right: str) -> int:
    """Length of the longest end of `left` that `right` starts with (0 if too short to count).

    Longest wins, so if the text right after a real overlap repeats it, a little too much may be
    cut. That can only make a quote fail (Unknown), never pass: the quote must also be in the
    reviewed criterion text.
    """
    for size in range(min(len(left), len(right)), _MIN_DETECTED_OVERLAP - 1, -1):
        if left.endswith(right[:size]):
            return size
    return 0


def _append(joined: str, text: str) -> str:
    """Add one normalised chunk, dropping the overlap it repeats, as often as it repeats it.

    The chunker can repeat it twice (a long sentence is split with overlap, then the window adds
    its tail again). After an overlap that ends mid-word the rest is glued on without a space.
    """
    rest, glue = text, " "
    while joined and rest:
        cut = _overlap(joined, rest)
        if not cut:
            break
        glue = " " if rest[cut:].startswith(" ") else ""
        rest = rest[cut:].lstrip()
    return f"{joined}{glue}{rest}".strip() if rest else joined


def _join_normalised(texts: Sequence[str]) -> str:
    joined = ""
    for text in texts:
        joined = _append(joined, text)
    return joined


def join_chunks(chunks: Sequence[PolicyChunk]) -> str:
    """The normalised text of consecutive chunks, with each repeated overlap kept once."""
    return _join_normalised([normalise(c.text) for c in chunks])


def _one_section(run: Sequence[PolicyChunk]) -> bool:
    return len({(c.document_id, c.section) for c in run}) == 1


def _heading_starts(section: str, heading: str) -> bool:
    """True if the chunk heading is the start of the criterion's section, on a boundary."""
    full, head = normalise(section), normalise(heading)
    return full == head or (full.startswith(head) and full[len(head)] in " ,>;")


def _shortest_run(criterion_text: str, chunks: Sequence[PolicyChunk]) -> tuple[str, ...]:
    texts = [normalise(c.text) for c in chunks]  # once per document, not once per run
    for size in range(1, MAX_CITED_CHUNKS + 1):
        for start in range(len(chunks) - size + 1):
            run = chunks[start : start + size]
            joined = _join_normalised(texts[start : start + size])
            if _one_section(run) and quote_found(criterion_text, joined):
                return tuple(c.id for c in run)
    return ()


def citing_chunks(
    criterion_text: str, chunks: Sequence[PolicyChunk], *, section: str | None = None
) -> tuple[str, ...]:
    """The shortest run of 1–3 consecutive same-section chunks holding the criterion text.

    `chunks` is the document's chunks in order. Runs in the criterion's own `section` (a chunk
    heading that starts it) are preferred, because a policy can repeat the same wording for two
    products. If none holds the text (PDF headings are unreliable), the whole document is
    searched. Ties go to the first run in the document. Empty if no run holds it, which the
    verifier then treats as Unknown.
    """
    if not normalise(criterion_text):
        return ()
    if section:
        own = [c for c in chunks if _heading_starts(section, c.section)]
        found = _shortest_run(criterion_text, own)
        if found:
            return found
    return _shortest_run(criterion_text, chunks)


def _cited_run(
    chunk_ids: Sequence[str], document_chunks: Sequence[PolicyChunk]
) -> tuple[list[PolicyChunk], str]:
    """The cited chunks, or an empty list and the reason they can't be used."""
    if not chunk_ids:
        return [], "policy citation names no chunk"
    if len(chunk_ids) > MAX_CITED_CHUNKS:
        return [], f"policy citation names {len(chunk_ids)} chunks (at most {MAX_CITED_CHUNKS})"
    position = {c.id: i for i, c in enumerate(document_chunks)}
    unknown = next((cid for cid in chunk_ids if cid not in position), None)
    if unknown is not None:
        return [], f"chunk {unknown} is not in the cited document"
    first = position[chunk_ids[0]]
    if [position[cid] for cid in chunk_ids] != list(range(first, first + len(chunk_ids))):
        return [], "cited chunks are not consecutive in the document"
    run = [document_chunks[position[cid]] for cid in chunk_ids]
    if not _one_section(run):
        return [], "cited chunks span more than one section"
    return run, ""


def verify_policy_citation(
    citation: PolicyCitation, criterion_text: str, document_chunks: Sequence[PolicyChunk]
) -> Verification:
    if not citation.quote.strip():
        return Verification(False, "empty policy quote")
    run, reason = _cited_run(citation.chunk_ids, document_chunks)
    if not run:
        return Verification(False, reason)
    if not quote_found(citation.quote, join_chunks(run)):
        return Verification(False, "policy quote not found in the cited chunks")
    if not quote_found(citation.quote, criterion_text):
        return Verification(False, "policy quote is not a quote of the reviewed criterion text")
    mismatch = _metadata_mismatch(citation, run)
    if mismatch:
        return Verification(False, mismatch)
    first = run[0]
    filled = replace(
        citation,
        document_id=first.document_id,
        page=citation.page if citation.page is not None else first.page,
    )
    return Verification(True, policy=filled)


def _metadata_mismatch(citation: PolicyCitation, run: Sequence[PolicyChunk]) -> str:
    """Why the citation's document or page disagrees with its chunks ("" if it doesn't).

    The page is the first cited chunk's page, compared only when both are known. The section
    label is never compared: it comes from the reviewed criterion, and chunk headings parsed from
    a PDF can be page footers.
    """
    first = run[0]
    if citation.document_id is not None and citation.document_id != first.document_id:
        return (
            f"cited document {citation.document_id!r} does not match the cited chunks"
            f" ({first.document_id!r})"
        )
    if citation.page is not None and first.page is not None and citation.page != first.page:
        return f"cited page {citation.page!r} does not match the cited chunks ({first.page!r})"
    return ""


def _unknown(result: CriterionResult, note: str) -> VerifiedResult:
    return VerifiedResult(
        criterion_id=result.criterion_id,
        status="unknown",
        verified=False,
        structured_evidence=False,
        policy=result.policy,
        charts=result.charts,
        reasons=result.reasons,
        verification_note=note,
    )


def _uncovered_groups(checks: Sequence[Verification], groups: Sequence[Sequence[str]]) -> list[str]:
    """Biomarker groups (e.g. ("biomarker:EGFR",)) with no verified Observation of that marker."""
    cited = {c.biomarker for c in checks if c.biomarker}
    missing = []
    for group in groups:
        markers = {tag.split(":", 1)[1] for tag in group if tag.startswith("biomarker:")}
        if markers and not markers & cited:
            missing.append("|".join(sorted(markers)))
    return missing


def verify_criterion_result(
    result: CriterionResult,
    bundle: FhirBundle,
    criterion_text: str,
    evidence_groups: Sequence[Sequence[str]] = (),
    *,
    not_met_by_absence: bool = False,
    document_chunks: Sequence[PolicyChunk],
    human_review_if: str | None = None,
    caution: str | None = None,
) -> VerifiedResult:
    """Verify one result, then attach the criterion's `caution` (if any) whatever the outcome.

    `document_chunks` is the cited document's chunks in order. It is required on purpose: with
    none, every policy citation fails, and a forgotten argument should be a type error instead.

    A reported `human_review_if` exception makes the result Unknown, so a person decides (AC9).
    """
    if human_review_if and result.exception_reported:
        verified = _unknown(result, f'policy exception may apply: "{human_review_if}"')
    else:
        verified = _verify(
            result, bundle, criterion_text, evidence_groups, not_met_by_absence, document_chunks
        )
    return replace(verified, caution=caution)


def _verify(
    result: CriterionResult,
    bundle: FhirBundle,
    criterion_text: str,
    evidence_groups: Sequence[Sequence[str]],
    not_met_by_absence: bool,
    document_chunks: Sequence[PolicyChunk],
) -> VerifiedResult:
    """The citation rules:
    - Met / Not met need a verified policy citation and at least one verified chart citation;
      a Met also needs one per biomarker group the criterion lists.
    - With `not_met_by_absence` (exclusions, preferred-product rules), "not_met" may rest on
      absence: nothing in the chart shows the exclusion or the intolerance. "met" still needs
      chart evidence.
    - Missing evidence may cite a note (e.g. "result pending"); every citation given must verify,
      and so must a policy citation if one is given.
    """
    if result.status == "unknown":
        return _unknown(result, "model reported unknown")
    absence_allowed = not_met_by_absence and result.status == "not_met"
    policy = result.policy
    if result.policy is not None:
        policy_check = verify_policy_citation(result.policy, criterion_text, document_chunks)
        if not policy_check.ok:
            return _unknown(result, policy_check.reason)
        policy = policy_check.policy
    elif result.status != "missing_evidence" and not absence_allowed:
        return _unknown(result, "no policy citation")
    checks = [verify_chart_citation(bundle, c) for c in result.charts]
    failed = next((c for c in checks if not c.ok), None)
    if failed is not None:
        return _unknown(result, failed.reason)
    absence = absence_allowed and not checks
    if result.status in ("met", "met_fda_stand_in", "not_met") and not checks and not absence:
        return _unknown(result, "no chart citation")
    if result.status in ("met", "met_fda_stand_in") and not not_met_by_absence:
        uncovered = _uncovered_groups(checks, evidence_groups)
        if uncovered:
            return _unknown(result, f"no verified evidence for {', '.join(uncovered)}")
    note = "exclusion not found in the chart (absence)" if absence else "verified"
    return VerifiedResult(
        criterion_id=result.criterion_id,
        status=result.status,
        verified=True,
        structured_evidence=bool(checks) and all(c.structured for c in checks),
        policy=policy,
        charts=result.charts,
        reasons=result.reasons,
        verification_note=note,
    )


NOT_IN_CHUNKS_NOTE = "criterion text not found in the chunks"


def not_in_policy_chunks(
    criterion_id: str, source_doc: str, caution: str | None, model_reasons: str = ""
) -> VerifiedResult:
    """The reviewed text isn't in the ingested document, so nothing the model says about it can
    be checked, even a verdict with no quote (missing evidence, absence): Unknown. The model's
    reasons are kept so the Unknown can be explained afterwards."""
    return VerifiedResult(
        criterion_id=criterion_id,
        status="unknown",
        verified=False,
        structured_evidence=False,
        policy=None,
        charts=(),
        reasons=model_reasons,
        verification_note=f"{NOT_IN_CHUNKS_NOTE} of {source_doc}",
        caution=caution,
    )
