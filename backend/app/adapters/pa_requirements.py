"""`FilePaRequirements`: per-plan PA lists in `data/pa-requirements/<plan>.yaml` (design §5).

Production: payer APIs (Da Vinci CRD-style) or a clearinghouse behind the same interface.
"""

from collections.abc import Collection
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.domain.pa_requirements import (
    InvalidPaList,
    PaListNotActive,
    PaRequirementList,
    UnsupportedPlan,
)

DEFAULT_DIR = REPO_ROOT / "data" / "pa-requirements"


def load_pa_list(path: Path) -> PaRequirementList:
    try:
        pa_list = PaRequirementList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        raise InvalidPaList(f"{path.name}: {exc}") from None
    if pa_list.plan != path.stem:
        raise InvalidPaList(f"{path.name}: plan is {pa_list.plan!r}")
    return pa_list


class FilePaRequirements:
    """`active_plans` comes from the registry (`pa_requirement_sets.status == 'active'`).
    When given, a list the sync refused is never used to decide a case."""

    def __init__(
        self, directory: Path = DEFAULT_DIR, *, active_plans: Collection[str] | None = None
    ) -> None:
        self._dir = directory
        self._active = active_plans

    def for_plan(self, plan_id: str) -> PaRequirementList:
        path = self._dir / f"{plan_id}.yaml"
        if not path.is_file():
            raise UnsupportedPlan(f"no PA requirement list for plan {plan_id!r}")
        if self._active is not None and plan_id not in self._active:
            raise PaListNotActive(f"PA list for {plan_id!r} was not approved by the sync")
        return load_pa_list(path)
