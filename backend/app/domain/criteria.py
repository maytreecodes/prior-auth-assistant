"""Reviewed coverage criteria (design §6.3): schema, indication matching, verbatim-quote checks.

A criteria file is extracted by the `policy-analyst` and must be signed off by Maitri
(`reviewed_by` + `reviewed_on`) before the agent uses it. Every `text` is a verbatim quote from
the policy; "…" may shorten it, but the remaining fragments must appear in order.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Cancer = Literal["nsclc", "crc"]
Histology = Literal["nonsquamous", "squamous"]
# e.g. histology, regimen, prior_therapy, biomarker:EGFR, intolerance:preferred_product
_EVIDENCE_TAG = re.compile(r"^[a-z_]+(:[A-Za-z0-9_\-]+)?$")
_HCPCS = re.compile(r"^[JQ]\d{4}$")
_ELLIPSIS = re.compile(r"…|\.\.\.")
# A quote shortened with "…" must still be a real quote, not words stitched from anywhere:
MIN_FRAGMENT_CHARS = 8  # every fragment at least this long
MIN_ANCHOR_CHARS = 20  # at least one fragment this long
# and consecutive fragments at most this far apart. Policies quote a list lead-in plus one item
# further down (measured on the real files: up to ~1,400 chars), so the cap is 1,500.
MAX_GAP_CHARS = 1500
_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\ufeff"), None)
_QUOTES = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'}
_LINE_BREAK_HYPHEN = re.compile(r"(\w)-\s*\n\s*(\w)")


class CriteriaError(Exception):
    """Base class: the criteria can't be used, so the case goes to human review."""


class CriteriaNotFound(CriteriaError):
    pass


class InvalidCriteria(CriteriaError):
    pass


class UnreviewedCriteria(CriteriaError):
    pass


class IncompleteReview(CriteriaError):
    pass


class NoMatchingIndication(CriteriaError):
    pass


class AmbiguousIndication(CriteriaError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FdaLabelRef(_Strict):
    """The NCCN stand-in (PRD FR-4a): the FDA label section that supports the indication."""

    document: str
    section: str
    text: str


class Criterion(_Strict):
    id: str
    text: str = Field(min_length=1)
    section: str = Field(min_length=1)
    page: int | None = None
    # Every entry is required. An entry may list alternatives joined by "|" where the policy says
    # "or": [diagnosis, "biomarker:MSI|biomarker:MMR"] = diagnosis AND (MSI-H OR dMMR evidence).
    evidence_needed: tuple[str, ...] = Field(min_length=1)
    defers_to: Literal["nccn"] | None = None
    fda_label_ref: FdaLabelRef | None = None
    # The catalog document `text` and `human_review_if` quote; None = the file's policy_id.
    document: str | None = Field(default=None, min_length=1)
    # A verbatim policy exception: if the chart shows it, the criterion is Unknown (human review).
    human_review_if: str | None = None
    # A reviewer's note shown with the result. Not a policy quote, so never quote-checked.
    caution: str | None = None

    @field_validator("human_review_if", "caution")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be empty; leave the field out instead")
        return value

    @field_validator("evidence_needed")
    @classmethod
    def _tags(cls, entries: tuple[str, ...]) -> tuple[str, ...]:
        for entry in entries:
            for tag in entry.split("|"):
                if not _EVIDENCE_TAG.match(tag):
                    raise ValueError(
                        f"evidence tag {tag!r} must look like 'histology' or 'biomarker:EGFR'"
                    )
        return entries

    @property
    def evidence_groups(self) -> tuple[tuple[str, ...], ...]:
        """All-of groups; within a group any one tag is enough."""
        return tuple(tuple(entry.split("|")) for entry in self.evidence_needed)

    @property
    def biomarkers(self) -> frozenset[str]:
        """The biomarkers `evidence_needed` names, every member of an `a|b` group included."""
        return frozenset(
            tag.split(":", 1)[1]
            for group in self.evidence_groups
            for tag in group
            if tag.startswith("biomarker:")
        )

    @model_validator(mode="after")
    def _stand_in(self) -> Self:
        if self.fda_label_ref is not None and self.defers_to is None:
            raise ValueError(f"{self.id}: fda_label_ref is only for criteria with defers_to")
        return self


class ProductCriterion(Criterion):
    """A preferred-product rule (e.g. UHC: Avastin is non-preferred, Mvasi is preferred)."""

    applies_to_products: tuple[str, ...] = Field(min_length=1)
    preferred_products: tuple[str, ...] = ()


class AppliesWhen(_Strict):
    cancer: Cancer
    histology: Histology | None = None
    regimen_all: tuple[str, ...] = ()  # every one of these drug ids is in the regimen
    regimen_any: tuple[tuple[str, ...], ...] = ()  # each group: at least one is in the regimen
    single_agent: bool | None = None  # true: the target drug is the only drug ordered

    @property
    def specificity(self) -> int:
        return (
            1
            + (self.histology is not None)
            + len(self.regimen_all)
            + len(self.regimen_any)
            + (self.single_agent is not None)
        )


class Indication(_Strict):
    id: str
    label: str
    applies_when: AppliesWhen
    criteria: tuple[Criterion, ...] = Field(min_length=1)


class CriteriaSet(_Strict):
    policy_id: str
    payer: str
    plan_types: tuple[str, ...]
    drug: str
    hcpcs: tuple[str, ...] = Field(min_length=1)
    policy_version: str
    as_of: date
    source_url: str
    reviewed_by: str | None = Field(default=None, min_length=1)
    reviewed_on: date | None = None
    indications: tuple[Indication, ...] = Field(min_length=1)
    exclusions: tuple[Criterion, ...] = ()
    product_criteria: tuple[ProductCriterion, ...] = ()
    continuation: tuple[Criterion, ...] = ()
    open_questions: tuple[str, ...] = ()

    @field_validator("reviewed_by", mode="before")
    @classmethod
    def _strip_reviewer(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value  # "  " is not a reviewer

    @field_validator("hcpcs")
    @classmethod
    def _codes(cls, codes: tuple[str, ...]) -> tuple[str, ...]:
        for code in codes:
            if not _HCPCS.match(code):
                raise ValueError(f"malformed HCPCS code {code!r}")
        return codes

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [c.id for c in self.all_criteria()]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate criterion ids: {dupes}")
        return self

    def all_criteria(self) -> list[Criterion]:
        return [
            *(c for ind in self.indications for c in ind.criteria),
            *self.exclusions,
            *self.product_criteria,
            *self.continuation,
        ]

    def kinds(self) -> dict[str, "CriterionKind"]:
        """Each evaluated rule's kind: an indication criterion, an exclusion or a product rule."""
        kinds: dict[str, CriterionKind] = {
            c.id: "criterion" for ind in self.indications for c in ind.criteria
        }
        kinds |= {c.id: "exclusion" for c in self.exclusions}
        kinds |= {c.id: "product" for c in self.product_criteria}
        return kinds

    def preferred_product_note(self, hcpcs: str, product: str) -> str | None:
        """Task 27: the product rules are written about the non-preferred products. An order for
        a product they only name as preferred gets this note instead of rules; a product a rule
        applies to is judged by that rule, and one no rule mentions gets nothing."""
        rules = self.product_criteria
        if any(hcpcs in r.applies_to_products for r in rules):
            return None
        if not any(hcpcs in r.preferred_products for r in rules):
            return None
        return (
            f"{product} is the insurer's preferred product, so the preferred-product rules"
            " don't apply"
        )


def criteria_set_id(policy_id: str, drug: str | None) -> str:
    """One policy document can cover several drugs (UHC), so a criteria set is document + drug."""
    return f"{policy_id}--{drug}" if drug else policy_id


CriterionKind = Literal["criterion", "exclusion", "product"]


def criteria_file_name(policy_id: str, drug: str) -> str:
    return f"{criteria_set_id(policy_id, drug)}.yaml"


@dataclass(frozen=True)
class CaseFacts:
    """What the chart and order say, used only to pick the policy indication."""

    cancer: str | None
    histology: str | None
    # Antineoplastic drug ids from the treatment plan only (catalog drugs). Supportive drugs
    # (antiemetics, steroids) are not part of the regimen, or "single agent" would never match.
    regimen: frozenset[str]
    target_drug: str


def _matches(when: AppliesWhen, facts: CaseFacts) -> bool:
    if facts.cancer != when.cancer:
        return False
    if when.histology is not None and facts.histology != when.histology:
        return False
    if not set(when.regimen_all) <= facts.regimen:
        return False
    if any(not set(group) & facts.regimen for group in when.regimen_any):
        return False
    if when.single_agent is not None:
        alone = facts.regimen == frozenset({facts.target_drug})
        if alone != when.single_agent:
            return False
    return True


def select_indication(criteria: CriteriaSet, facts: CaseFacts) -> Indication:
    """The most specific matching indication. None or a tie → an explicit error, never a guess."""
    matches = [i for i in criteria.indications if _matches(i.applies_when, facts)]
    if not matches:
        raise NoMatchingIndication(f"{criteria.policy_id}: no indication matches this case")
    best = max(m.applies_when.specificity for m in matches)
    top = [m for m in matches if m.applies_when.specificity == best]
    if len(top) > 1:
        raise AmbiguousIndication(
            f"{criteria.policy_id}: indications {[m.id for m in top]} match equally"
        )
    return top[0]


def normalise(text: str) -> str:
    """Case, whitespace, unicode dashes/quotes, invisible characters, PDF line-break hyphens."""
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    text = text.translate(_DASHES).translate(_QUOTES)
    text = _LINE_BREAK_HYPHEN.sub(r"\1\2", text)
    return " ".join(text.lower().split())


def quote_found(quote: str, document_text: str) -> bool:
    """True if every "…"-separated fragment of `quote` appears in the document, in order."""
    fragments = [normalise(f) for f in _ELLIPSIS.split(quote)]
    fragments = [f for f in fragments if f]
    if not fragments or any(len(f) < MIN_FRAGMENT_CHARS for f in fragments):
        return False
    if max(len(f) for f in fragments) < MIN_ANCHOR_CHARS:
        return False
    haystack = normalise(document_text)
    return _fragments_in_order(haystack, fragments)


def _fragments_in_order(haystack: str, fragments: list[str]) -> bool:
    """Every occurrence of the first fragment is tried, with each later fragment starting
    within MAX_GAP_CHARS of the previous one's end."""
    first, rest = fragments[0], fragments[1:]
    start = haystack.find(first)
    while start != -1:
        position = start + len(first)
        for fragment in rest:
            found = haystack.find(fragment, position, position + MAX_GAP_CHARS + len(fragment))
            if found == -1:
                break
            position = found + len(fragment)
        else:
            return True
        start = haystack.find(first, start + 1)
    return False


def review_state(reviewed_by: str | None, reviewed_on: object) -> str:
    """'reviewed', 'unreviewed' or 'incomplete'. The single rule both the store and sync use."""
    has_by = bool(reviewed_by and str(reviewed_by).strip())
    has_on = reviewed_on is not None and str(reviewed_on).strip() not in ("", "None")
    if has_by and has_on:
        return "reviewed"
    if not has_by and not has_on:
        return "unreviewed"
    return "incomplete"


@dataclass(frozen=True)
class QuoteCheck:
    """One quote in a criteria file and the catalog document it must appear in verbatim."""

    criterion_id: str
    document_id: str
    text: str
    field: Literal["text", "human_review_if", "fda_label_ref"]


def quote_checks(criteria: CriteriaSet) -> list[QuoteCheck]:
    """Every quote to verify: each `text` and `human_review_if` (in the criterion's document,
    default the file's policy) and each FDA-label stand-in quote (in its label)."""
    checks: list[QuoteCheck] = []
    for c in criteria.all_criteria():
        document = c.document or criteria.policy_id
        checks.append(QuoteCheck(c.id, document, c.text, "text"))
        if c.human_review_if is not None:
            checks.append(QuoteCheck(c.id, document, c.human_review_if, "human_review_if"))
        ref = c.fda_label_ref
        if ref is not None:
            checks.append(QuoteCheck(c.id, ref.document, ref.text, "fda_label_ref"))
    return checks


def unverified_quotes(
    criteria: CriteriaSet, document_text: Callable[[str], str | None]
) -> list[QuoteCheck]:
    """Quotes not found verbatim. `document_text` returns a document's full text, or None when
    the document is unknown or not usable, which fails every quote that cites it."""
    failed = []
    for check in quote_checks(criteria):
        text = document_text(check.document_id)
        if text is None or not quote_found(check.text, text):
            failed.append(check)
    return failed
