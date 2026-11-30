"""Helpers for workflow tests: a scripted FakeLlm that answers like a model would, citing the real
resource ids it sees in the prompt's chart block."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.criteria.file_store import FileCriteriaStore
from app.adapters.llm.fake import FakeLlm
from app.adapters.pa_requirements import FilePaRequirements
from app.config import REPO_ROOT, load_settings
from app.ports.llm import ChatMessage
from app.registry.catalog import load_catalog
from app.workflow.deps import WorkflowDeps
from app.workflow.recorder import InMemoryRecorder

INDEX = json.loads((REPO_ROOT / "data/patients/build/index.json").read_text(encoding="utf-8"))
_LINE = re.compile(r'^- (?P<ref>[A-Za-z]+/\S+) · (?P<path>\S+) · "(?P<value>.*)"', re.M)

# A cited piece of evidence: (resource id suffix, field path)
Evidence = tuple[str, str]


@dataclass(frozen=True)
class Verdict:
    status: str
    evidence: Sequence[Evidence] = ()
    policy_quote: str | None = None  # None → the first 60 chars of the criterion text


def _criteria_texts(text: str) -> dict[str, str]:
    return dict(re.findall(r"^- \[(?P<id>[^\]]+)\][^\n]*?: \"(?P<text>[^\"]+)\"", text, re.M))


def verdicts(
    spec: Mapping[str, Verdict], self_confidence: str = "high"
) -> Callable[[Sequence[ChatMessage]], str]:
    """Build a FakeLlm reply from `spec` (criterion id → verdict) using the prompt's chart lines."""

    def reply(messages: Sequence[ChatMessage]) -> str:
        prompt = "\n".join(m.content for m in messages)
        lines = [m.groupdict() for m in _LINE.finditer(prompt)]
        texts = _criteria_texts(prompt)
        results = []
        for cid, v in spec.items():
            charts = []
            for suffix, path in v.evidence:
                line = next(
                    ln for ln in lines if ln["ref"].endswith(f"-{suffix}") and ln["path"] == path
                )
                charts.append(
                    {"resource": line["ref"], "path": line["path"], "quote": line["value"]}
                )
            policy = v.policy_quote if v.policy_quote is not None else texts.get(cid, "")[:60]
            results.append(
                {
                    "criterion_id": cid,
                    "status": v.status,
                    "policy_quote": policy,
                    "chart_evidence": charts,
                    "reasons": f"scripted {v.status}",
                }
            )
        return json.dumps({"results": results, "self_confidence": self_confidence})

    return reply


@dataclass
class Harness:
    llm: FakeLlm
    recorder: InMemoryRecorder = field(default_factory=InMemoryRecorder)
    demo: bool = True
    # Test-only: a temp copy of the committed criteria marked reviewed, so handoff paths can be
    # tested. The committed files stay unreviewed until Maitri signs them off.
    reviewed_dir: Path | None = None

    def deps(self) -> WorkflowDeps:
        settings = load_settings(env={})
        chart = MockChart()
        return WorkflowDeps(
            settings=settings,
            catalog=load_catalog(),
            chart=chart,
            eligibility=MockEligibility(chart),
            pa_lists=FilePaRequirements(),
            criteria=FileCriteriaStore(
                self.reviewed_dir or REPO_ROOT / "data" / "criteria",
                demo_allow_unreviewed=self.demo,
            ),
            llm_backend=self.llm,
            recorder=self.recorder,
        )


def patient(case_id: str) -> str:
    pid: str = INDEX[case_id]["patient_id"]
    return pid


def order(case_id: str) -> dict[str, object]:
    """The case's committed treatment-plan order as an EHR order event."""
    bundle = MockChart().get(patient(case_id))
    drugs = [
        {
            "hcpcs": r["medicationCodeableConcept"]["coding"][0]["code"],
            "dose": r["dosageInstruction"][0]["text"],
        }
        for r in (e["resource"] for e in bundle["entry"])
        if r["resourceType"] == "MedicationRequest"
    ]
    return {
        "event_id": f"evt-{case_id}",
        "kind": "order",
        "patient_id": patient(case_id),
        "ordered_on": INDEX[case_id]["ordered_on"],
        "drugs": drugs,
    }


def reviewed_criteria_copy(target: Path) -> Path:
    """Copy data/criteria into `target`, marked reviewed by a test user (never the real files)."""
    target.mkdir(parents=True, exist_ok=True)
    for src in (REPO_ROOT / "data" / "criteria").glob("*.yaml"):
        text = src.read_text(encoding="utf-8")
        text = text.replace("reviewed_by: null", "reviewed_by: test-fixture")
        text = text.replace("reviewed_on: null", "reviewed_on: 2026-11-29")
        (target / src.name).write_text(text, encoding="utf-8")
    return target
