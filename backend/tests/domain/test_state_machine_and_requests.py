import base64

import pytest

from app.domain.doc_requests import choose_recipient
from app.domain.state_machine import (
    ALLOWED,
    CaseStatus,
    HandoffBlocked,
    HandoffGuard,
    InvalidTransition,
    transition,
)

S = CaseStatus

VALID = [
    (None, S.NEW),
    (S.NEW, S.CHECKING),
    (S.CHECKING, S.NO_PA_REQUIRED),
    (S.CHECKING, S.READY_FOR_REVIEW),
    (S.CHECKING, S.NEEDS_DOCS),
    (S.CHECKING, S.NOT_MET),
    (S.CHECKING, S.NEEDS_HUMAN_REVIEW),
    (S.SUBMITTED, S.APPROVED),
    (S.SUBMITTED, S.DENIED),
    (S.SUBMITTED, S.PENDED),
    (S.APPROVED, S.DRIFT_DETECTED),
]
# Transitions only a person may make (design §8: the coordinator resolves these).
HUMAN_ONLY = [
    (S.NEEDS_DOCS, S.CHECKING),
    (S.NEEDS_HUMAN_REVIEW, S.CHECKING),
    (S.NEEDS_HUMAN_REVIEW, S.READY_FOR_REVIEW),
    (S.NEEDS_HUMAN_REVIEW, S.NOT_MET),
]


@pytest.mark.parametrize(("current", "target"), VALID)
def test_allowed_transitions(current: CaseStatus | None, target: CaseStatus) -> None:
    t = transition(current, target, actor="agent", reason="r")
    assert (t.from_status, t.to_status, t.actor) == (current, target, "agent")


def test_transitions_record_actor_reason_and_time() -> None:
    t = transition(S.NEW, S.CHECKING, actor="agent", reason="worker picked up the job")
    assert t.reason == "worker picked up the job"
    assert t.at.tzinfo is not None


@pytest.mark.parametrize(("current", "target"), HUMAN_ONLY)
def test_human_only_transitions(current: CaseStatus, target: CaseStatus) -> None:
    assert transition(current, target, actor="maitri", reason="r").to_status == target
    for actor in ("agent", "system", "", "  "):
        with pytest.raises(InvalidTransition, match="person"):
            transition(current, target, actor=actor, reason="r")


@pytest.mark.parametrize("actor", ["system", "", "  "])
def test_reserved_or_blank_actors_cannot_hand_off(actor: str) -> None:
    with pytest.raises(HandoffBlocked):
        transition(S.READY_FOR_REVIEW, S.SUBMITTED, actor=actor, reason="r", guard=HandoffGuard())


@pytest.mark.parametrize(
    "guard",
    [None, HandoffGuard(unconfirmed_stand_ins=1), HandoffGuard(used_unreviewed_criteria=True)],
)
def test_resubmitting_a_pended_case_has_the_same_guards(guard: HandoffGuard | None) -> None:
    with pytest.raises(HandoffBlocked):
        transition(S.PENDED, S.SUBMITTED, actor="maitri", reason="resubmit", guard=guard)
    with pytest.raises(HandoffBlocked):
        transition(S.PENDED, S.SUBMITTED, actor="agent", reason="resubmit", guard=HandoffGuard())
    assert (
        transition(
            S.PENDED, S.SUBMITTED, actor="maitri", reason="resubmit", guard=HandoffGuard()
        ).to_status
        == S.SUBMITTED
    )


def test_handoff_is_allowed_when_guard_is_clear() -> None:
    t = transition(
        S.READY_FOR_REVIEW, S.SUBMITTED, actor="maitri", reason="approved", guard=HandoffGuard()
    )
    assert t.to_status == S.SUBMITTED


def test_every_other_transition_is_rejected() -> None:
    allowed = {(a, b) for a, b in VALID + HUMAN_ONLY} | {
        (S.READY_FOR_REVIEW, S.SUBMITTED),
        (S.PENDED, S.SUBMITTED),
    }
    for current in [None, *S]:
        for target in S:
            if (current, target) in allowed:
                continue
            with pytest.raises(InvalidTransition):
                transition(current, target, actor="maitri", reason="r", guard=HandoffGuard())


def test_handoff_needs_a_guard() -> None:
    with pytest.raises(HandoffBlocked, match="guard"):
        transition(S.READY_FOR_REVIEW, S.SUBMITTED, actor="maitri", reason="approve")


def test_handoff_blocked_until_every_stand_in_is_confirmed_fr4a() -> None:
    with pytest.raises(HandoffBlocked, match="NCCN"):
        transition(
            S.READY_FOR_REVIEW,
            S.SUBMITTED,
            actor="maitri",
            reason="approve",
            guard=HandoffGuard(unconfirmed_stand_ins=1),
        )


def test_handoff_blocked_for_unreviewed_criteria_d14() -> None:
    with pytest.raises(HandoffBlocked, match="unreviewed"):
        transition(
            S.READY_FOR_REVIEW,
            S.SUBMITTED,
            actor="maitri",
            reason="approve",
            guard=HandoffGuard(used_unreviewed_criteria=True),
        )


def test_agent_cannot_hand_off_auto_submit_is_off() -> None:
    with pytest.raises(HandoffBlocked, match="human"):
        transition(
            S.READY_FOR_REVIEW, S.SUBMITTED, actor="agent", reason="auto", guard=HandoffGuard()
        )


def test_allowed_table_matches_the_design() -> None:
    assert ALLOWED[S.READY_FOR_REVIEW] == {S.SUBMITTED}
    assert ALLOWED[S.DENIED] == set()


# ---- document-request recipient (FR-10)


def _bundle(*notes: str) -> dict:  # type: ignore[type-arg]
    return {
        "entry": [
            {
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": f"d{i}",
                    "content": [{"attachment": {"data": base64.b64encode(n.encode()).decode()}}],
                }
            }
            for i, n in enumerate(notes)
        ]
    }


def test_pending_outside_lab_result_goes_to_the_outside_lab_demo_2() -> None:
    r = choose_recipient(
        _bundle("MSI/MMR testing sent to outside lab on 11/20/2026; result pending.")
    )
    assert r.recipient == "outside_lab"
    assert r.evidence_resource == "DocumentReference/d0"


def test_outside_records_go_to_the_referring_provider() -> None:
    r = choose_recipient(
        _bundle(
            "Biopsy performed at referring practice; awaiting outside records from the referring provider."
        )
    )
    assert r.recipient == "referring_provider"


@pytest.mark.parametrize("notes", [(), ("Routine follow-up visit.",)])
def test_otherwise_internal_staff(notes: tuple[str, ...]) -> None:
    assert choose_recipient(_bundle(*notes)).recipient == "internal_staff"


def test_the_note_the_missing_result_cites_decides_the_recipient() -> None:
    bundle = _bundle(
        "2025: old CT sent to outside lab for second read; result pending.",
        "Biopsy done at the referring practice; awaiting outside records.",
    )
    assert choose_recipient(bundle).recipient == "outside_lab"  # chart-wide fallback
    cited = choose_recipient(bundle, cited=["DocumentReference/d1"])
    assert cited.recipient == "referring_provider"
    assert cited.evidence_resource == "DocumentReference/d1"
