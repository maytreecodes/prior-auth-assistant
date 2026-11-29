"""PA requirement source port (design §5). Prototype: `FilePaRequirements` (public lists as YAML).
Production: payer APIs (Da Vinci CRD-style) or a clearinghouse."""

from typing import Protocol

from app.domain.pa_requirements import PaRequirementList


class PaRequirementSource(Protocol):
    def for_plan(self, plan_id: str) -> PaRequirementList:
        """The plan's list. Raises UnsupportedPlan (incl. PaListNotActive) → human review."""
        ...
