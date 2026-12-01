"""Chart and eligibility ports (design §5).

Prototype: `MockChart` reads synthetic FHIR R4 bundles; `MockEligibility` reads their Coverage.
Production: a FHIR R4 API (mCODE profiles) and X12 270/271 eligibility via a clearinghouse.
"""

from dataclasses import dataclass
from typing import Any, Protocol

FhirBundle = dict[str, Any]


class PatientNotFound(Exception):
    pass


class UnsupportedCoverage(Exception):
    """No usable active coverage → the case goes to human review. `reason` is logged, so an
    adapter must keep patient details out of it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class EligibilityResult:
    payer: str
    plan_id: str
    plan_type: str
    member_id: str
    # Whether this plan participates in the payer's oncology PA program (PRD FR-12).
    plan_in_program: bool
    coverage_id: str


class ChartRepository(Protocol):
    def get(self, patient_id: str) -> FhirBundle: ...


class EligibilityService(Protocol):
    def check(self, patient_id: str) -> EligibilityResult: ...
