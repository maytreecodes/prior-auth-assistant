"""The PA case state machine (design §8). Every transition is checked here and persisted by the
caller with its actor and reason.

Every move into SUBMITTED (first handoff, or resubmitting a PENDED case) is guarded: it needs a
person (auto-submit is off in v1), every "Met (FDA-label stand-in)" must have its NCCN box
ticked (FR-4a), and a case that used unreviewed criteria under the demo switch can never be
handed off (D14). Resolving NEEDS_HUMAN_REVIEW and marking documents received are also a
person's actions (design §8).
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal


class CaseStatus(StrEnum):
    NEW = "NEW"
    CHECKING = "CHECKING"
    NO_PA_REQUIRED = "NO_PA_REQUIRED"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    NEEDS_DOCS = "NEEDS_DOCS"
    NOT_MET = "NOT_MET"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    PENDED = "PENDED"
    DRIFT_DETECTED = "DRIFT_DETECTED"


S = CaseStatus
START: frozenset[CaseStatus] = frozenset({S.NEW})
ALLOWED: dict[CaseStatus, set[CaseStatus]] = {
    S.NEW: {S.CHECKING},
    S.CHECKING: {
        S.NO_PA_REQUIRED,
        S.READY_FOR_REVIEW,
        S.NEEDS_DOCS,
        S.NOT_MET,
        S.NEEDS_HUMAN_REVIEW,
    },
    S.NEEDS_DOCS: {S.CHECKING},
    S.NEEDS_HUMAN_REVIEW: {S.CHECKING, S.READY_FOR_REVIEW, S.NOT_MET},
    S.READY_FOR_REVIEW: {S.SUBMITTED},
    S.SUBMITTED: {S.APPROVED, S.DENIED, S.PENDED},
    S.PENDED: {S.SUBMITTED},
    S.APPROVED: {S.DRIFT_DETECTED},
    S.NO_PA_REQUIRED: set(),
    S.NOT_MET: set(),
    S.DENIED: set(),
    S.DRIFT_DETECTED: set(),
}
AGENT = "agent"
RESERVED_ACTORS = frozenset({AGENT, "system"})
HUMAN_ONLY_FROM: frozenset[CaseStatus] = frozenset({S.NEEDS_HUMAN_REVIEW, S.NEEDS_DOCS})


class InvalidTransition(Exception):
    pass


HandoffReason = Literal[
    "handoff_blocked",
    "handoff_needs_guard",
    "nccn_unconfirmed",
    "needs_human_approver",
    "unreviewed_criteria",
]


class HandoffBlocked(InvalidTransition):
    """A hand-off guard refused it. `reason_code` names which one, for the log (Task 33)."""

    def __init__(self, message: str, reason_code: HandoffReason = "handoff_blocked") -> None:
        super().__init__(message)
        self.reason_code = reason_code


@dataclass(frozen=True)
class HandoffGuard:
    unconfirmed_stand_ins: int = 0
    used_unreviewed_criteria: bool = False


@dataclass(frozen=True)
class Transition:
    from_status: CaseStatus | None
    to_status: CaseStatus
    actor: str
    reason: str
    at: datetime


def is_person(actor: str) -> bool:
    return bool(actor.strip()) and actor.strip().lower() not in RESERVED_ACTORS


def _check_handoff(actor: str, guard: HandoffGuard | None) -> None:
    if guard is None:
        raise HandoffBlocked(
            "handoff needs a guard (stand-in and review checks)", "handoff_needs_guard"
        )
    if not is_person(actor):
        raise HandoffBlocked(
            "handoff needs a human approver (auto-submit is off in v1)", "needs_human_approver"
        )
    if guard.unconfirmed_stand_ins:
        raise HandoffBlocked(
            f"{guard.unconfirmed_stand_ins} FDA-label stand-in(s) still need the NCCN confirmation",
            "nccn_unconfirmed",
        )
    if guard.used_unreviewed_criteria:
        raise HandoffBlocked(
            "this case used unreviewed criteria (demo switch): handoff blocked",
            "unreviewed_criteria",
        )


def transition(
    current: CaseStatus | None,
    target: CaseStatus,
    *,
    actor: str,
    reason: str,
    guard: HandoffGuard | None = None,
) -> Transition:
    allowed = START if current is None else ALLOWED[current]
    if target not in allowed:
        raise InvalidTransition(f"{current} → {target} is not allowed")
    if target == S.SUBMITTED:
        _check_handoff(actor, guard)
    elif current in HUMAN_ONLY_FROM and not is_person(actor):
        raise InvalidTransition(f"{current} → {target} must be done by a person, not {actor!r}")
    return Transition(current, target, actor, reason, datetime.now(UTC))
