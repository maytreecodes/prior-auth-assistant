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
    # Optional: links each criterion to its policy chunk for display (RAG job (a), design §6.2).
    retriever: PolicyRetriever | None = None
