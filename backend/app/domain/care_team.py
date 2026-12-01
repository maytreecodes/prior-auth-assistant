"""The care-team note's suggested alternatives (PRD FR-11, Task 33)."""

from collections.abc import Mapping, Sequence

from app.domain.results import VerifiedResult

ALTERNATIVES = (
    "Consider the insurer's preferred product if one applies, or request a peer-to-peer "
    "review with the insurer's medical director."
)
_NAMED_ALTERNATIVES = (
    "Consider the insurer's preferred product, {products}, or request a peer-to-peer review"
    " with the insurer's medical director."
)


def alternatives(
    results: Sequence[VerifiedResult],
    preferred: Mapping[str, tuple[str, ...]],
    products: Mapping[str, str],
) -> str:
    """Name the preferred products of the unmet ("not met") product rules, in catalog order
    (`products`: HCPCS → name), with their codes; a code missing from the catalog is named by its
    code, after the others."""
    codes = {
        code for r in results if r.status == "not_met" for code in preferred.get(r.criterion_id, ())
    }
    if not codes:
        return ALTERNATIVES
    names = [f"{name} ({code})" for code, name in products.items() if code in codes]
    names += sorted(codes - products.keys())
    return _NAMED_ALTERNATIVES.format(products=" or ".join(names))
