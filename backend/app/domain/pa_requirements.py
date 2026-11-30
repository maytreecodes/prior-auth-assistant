"""Does this plan require PA for this drug code? (PRD FR-2, design §6.4)

Each plan has a list built from the payer's public PA list. Rules are tried in order of
specificity: a code named explicitly, then a code range (UHC J9000–J9999), then a code prefix
(UHC "Q code"), then the list's default ("not on the list"). Every answer carries a verbatim
citation; the registry sync refuses a list whose quotes aren't in the source document.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_CODE = re.compile(r"^[A-V]\d{4}$")  # HCPCS Level II: a letter A–V and four digits

Basis = Literal["listed", "range", "prefix", "not_listed"]
Bundle = Literal["per_drug", "regimen"]
Confidence = Literal["high", "medium"]


class PaRequirementError(Exception):
    pass


class UnsupportedPlan(PaRequirementError):
    """No PA list for this plan → the case goes to human review (golden case G9)."""


class PaListNotActive(UnsupportedPlan):
    """The plan's list exists but the registry sync refused it (e.g. a quote didn't verify)."""


class InvalidCode(PaRequirementError):
    pass


class InvalidPaList(PaRequirementError):
    pass


def normalise_code(code: str) -> str:
    normalised = code.strip().upper()
    if not _CODE.match(normalised):
        raise InvalidCode(f"not a HCPCS code: {code!r}")
    return normalised


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Cited(_Strict):
    section: str = Field(min_length=1)
    page: int | None = None
    quote: str = Field(min_length=1)


class PaRule(_Cited):
    required: bool
    codes: tuple[str, ...] = ()
    code_range: tuple[str, str] | None = None
    code_prefix: str | None = Field(default=None, pattern=r"^[A-Z]$")
    confidence: Confidence = "high"
    # The rule applies from this date (payer lists announce changes ahead of time).
    effective_from: date | None = None
    # Set when the rule is our reading of the quote rather than codes the payer names
    # (e.g. "drugs that have a Q code"). Such a rule is never High confidence.
    interpretation: str | None = None

    @field_validator("codes")
    @classmethod
    def _codes(cls, codes: tuple[str, ...]) -> tuple[str, ...]:
        try:
            return tuple(normalise_code(c) for c in codes)
        except InvalidCode as exc:
            raise ValueError(str(exc)) from None

    @model_validator(mode="after")
    def _one_matcher(self) -> Self:
        matchers = [bool(self.codes), self.code_range is not None, self.code_prefix is not None]
        if sum(matchers) != 1:
            raise ValueError("a rule needs exactly one of codes, code_range, code_prefix")
        if self.interpretation is not None and self.confidence == "high":
            raise ValueError("a rule that is an interpretation can't be High confidence")
        if self.code_range is not None:
            try:
                low, high = (normalise_code(c) for c in self.code_range)
            except InvalidCode as exc:
                raise ValueError(str(exc)) from None
            if low[0] != high[0] or low > high:
                raise ValueError(f"bad code range {self.code_range}")
        return self

    @property
    def kind(self) -> Basis:
        if self.codes:
            return "listed"
        return "range" if self.code_range is not None else "prefix"

    def in_effect(self, on: date) -> bool:
        return self.effective_from is None or on >= self.effective_from

    def matches(self, code: str) -> bool:
        if self.codes:
            return code in self.codes
        if self.code_range is not None:
            low, high = self.code_range
            return code[0] == low[0] and low <= code <= high
        return self.code_prefix is not None and code.startswith(self.code_prefix)


class PaDefault(_Cited):
    required: bool
    confidence: Confidence
    note: str = Field(min_length=1)


class PaRequirementList(_Strict):
    plan: str
    document: str
    bundle: Bundle
    rules: tuple[PaRule, ...] = ()
    default: PaDefault
    # The payer's own words on when a regimen change needs a new authorization (drift, FR-14).
    drift_rule: _Cited | None = None

    def all_quotes(self) -> list[str]:
        quotes = [r.quote for r in self.rules] + [self.default.quote]
        return quotes + ([self.drift_rule.quote] if self.drift_rule else [])


@dataclass(frozen=True)
class PaCitation:
    document_id: str
    section: str
    page: int | None
    quote: str
    note: str | None = None


@dataclass(frozen=True)
class PaDecision:
    hcpcs: str
    required: bool
    basis: Basis
    bundle: Bundle
    confidence: Confidence
    citation: PaCitation
    as_of: date
    interpretation: str | None = None


_SPECIFICITY: dict[Basis, int] = {"listed": 0, "range": 1, "prefix": 2, "not_listed": 3}


def decide(pa_list: PaRequirementList, code: str, *, on: date) -> PaDecision:
    """The PA answer for one code on one date (the order date), with its citation."""
    hcpcs = normalise_code(code)
    matching = sorted(
        (r for r in pa_list.rules if r.in_effect(on) and r.matches(hcpcs)),
        key=lambda r: _SPECIFICITY[r.kind],
    )
    if matching:
        rule = matching[0]
        return PaDecision(
            hcpcs=hcpcs,
            required=rule.required,
            basis=rule.kind,
            bundle=pa_list.bundle,
            confidence=rule.confidence,
            citation=PaCitation(pa_list.document, rule.section, rule.page, rule.quote),
            as_of=on,
            interpretation=rule.interpretation,
        )
    d = pa_list.default
    return PaDecision(
        hcpcs=hcpcs,
        required=d.required,
        basis="not_listed",
        bundle=pa_list.bundle,
        confidence=d.confidence,
        citation=PaCitation(pa_list.document, d.section, d.page, d.quote, d.note),
        as_of=on,
    )


def matcher_label(rule: PaRule) -> str:
    """A readable, stable description of what a rule matches (stored in the registry)."""
    if rule.codes:
        return "codes:" + ",".join(rule.codes)
    if rule.code_range is not None:
        return f"range:{rule.code_range[0]}-{rule.code_range[1]}"
    return f"prefix:{rule.code_prefix}"


def codes_missing_from_quotes(pa_list: PaRequirementList) -> list[str]:
    """Codes a rule claims but its own quote doesn't name. Interpretations are exempt (their
    codes are our reading, documented in `interpretation`)."""
    missing: list[str] = []
    for rule in pa_list.rules:
        if rule.interpretation is not None:
            continue
        quote = rule.quote.upper()
        named = list(rule.codes) + (list(rule.code_range) if rule.code_range else [])
        missing += [code for code in named if code not in quote]
    return missing
