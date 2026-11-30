"""Everything the case workflow needs, injected through ports (design §5)."""

from dataclasses import dataclass
from typing import Protocol

from app.adapters.criteria.file_store import LoadedCriteria
from app.config import Settings
from app.ports.chart import ChartRepository, EligibilityService
from app.ports.llm import ChatBackend
from app.ports.pa_requirements import PaRequirementSource
from app.ports.policy import PolicyRetriever
from app.registry.catalog import Catalog
from app.workflow.recorder import Recorder


class CriteriaSource(Protocol):
    def load(self, policy_id: str, drug: str) -> LoadedCriteria: ...


@dataclass(frozen=True)
class WorkflowDeps:
    settings: Settings
    catalog: Catalog
    chart: ChartRepository
    eligibility: EligibilityService
    pa_lists: PaRequirementSource
    criteria: CriteriaSource
    llm_backend: ChatBackend
    recorder: Recorder
    # Required: every policy citation is checked against its document's chunks (Task 8 AC8).
    retriever: PolicyRetriever
    # The speed cascade's fast pass (Task 19). The cascade runs iff this is set; build_deps sets
    # it only when `llm.cascade.enabled`.
    fast_llm_backend: ChatBackend | None = None
