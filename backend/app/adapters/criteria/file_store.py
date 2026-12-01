"""`FileCriteriaStore`: reviewed criteria YAML in `data/criteria/` (design §5, D5, D14).

Refuses a file until Maitri has signed it off (`reviewed_by` and `reviewed_on`). The only way
past that is her demo switch, which loads it tagged `unreviewed` so the UI shows the red banner
and handoff is blocked. A half-filled review is refused even with the switch on.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.domain.criteria import (
    CriteriaNotFound,
    CriteriaSet,
    CriterionKind,
    IncompleteReview,
    InvalidCriteria,
    UnreviewedCriteria,
    criteria_file_name,
    criteria_set_id,
    review_state,
)


@dataclass(frozen=True)
class LoadedCriteria:
    criteria: CriteriaSet
    unreviewed: bool
    file_sha256: str


class FileCriteriaStore:
    """`approved_hashes` (criteria-set id → SHA-256) comes from the registry's active
    `criteria_sets` rows. When given, a file is used only if it is byte-for-byte the one the
    sync verified (schema + verbatim quotes), so an edit after the sync can't slip through."""

    def __init__(
        self,
        criteria_dir: Path,
        *,
        demo_allow_unreviewed: bool,
        approved_hashes: Mapping[str, str] | None = None,
    ) -> None:
        self._dir = criteria_dir
        self._demo = demo_allow_unreviewed
        self._approved = approved_hashes

    def load(self, policy_id: str, drug: str) -> LoadedCriteria:
        """Criteria for one drug under one policy document: `<policy_id>--<drug>.yaml`."""
        path = self._dir / criteria_file_name(policy_id, drug)
        if not path.is_file():
            raise CriteriaNotFound(f"no criteria file for {policy_id} / {drug}")
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        set_id = criteria_set_id(policy_id, drug)
        if self._approved is not None and self._approved.get(set_id) != sha:
            raise InvalidCriteria(
                f"{path.name}: not the version approved by the last registry sync"
            )
        try:
            criteria = CriteriaSet.model_validate(yaml.safe_load(raw))
        except (yaml.YAMLError, ValidationError) as exc:
            raise InvalidCriteria(f"{path.name}: {exc}") from None
        if criteria.policy_id != policy_id:
            raise InvalidCriteria(f"{path.name}: policy_id is {criteria.policy_id!r}")
        if criteria.drug != drug:
            raise InvalidCriteria(f"{path.name}: drug is {criteria.drug!r}")
        state = review_state(criteria.reviewed_by, criteria.reviewed_on)
        if state == "incomplete":
            raise IncompleteReview(f"{policy_id}: needs both reviewed_by and reviewed_on")
        if state == "unreviewed" and not self._demo:
            raise UnreviewedCriteria(f"{policy_id}: not yet reviewed by Maitri")
        return LoadedCriteria(criteria, state == "unreviewed", sha)


def read_criterion_kinds(criteria_dir: Path, policy_id: str, drug: str) -> dict[str, CriterionKind]:
    """Display only, never used for a decision: each rule's kind from the criteria file as it is
    now, without the review gate or the sync's hash check (Task 34 AC4, the Sent packet tab).
    A file that is gone or doesn't parse gives none."""
    path = criteria_dir / criteria_file_name(policy_id, drug)
    try:
        return CriteriaSet.model_validate(yaml.safe_load(path.read_bytes())).kinds()
    except (OSError, yaml.YAMLError, ValidationError):
        return {}
