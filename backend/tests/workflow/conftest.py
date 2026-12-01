"""Helpers for workflow tests: a scripted FakeLlm that answers like a model would, citing the real
resource ids it sees in the prompt's chart block."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from app.adapters.chart.mock import MockChart, MockEligibility
from app.adapters.criteria.file_store import FileCriteriaStore
from app.adapters.llm.fake import FakeLlm
from app.adapters.pa_requirements import FilePaRequirements
from app.adapters.rag.mock import MockPolicyRetriever
from app.config import REPO_ROOT, load_settings
from app.domain.criteria import CriteriaSet
from app.ports.llm import ChatMessage
from app.ports.policy import PolicyChunk, PolicyDocumentInfo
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
    exception_applies: bool | None = None  # None → the key is left out of the reply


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
            item: dict[str, object] = {
                "criterion_id": cid,
                "status": v.status,
                "policy_quote": policy,
                "chart_evidence": charts,
                "reasons": f"scripted {v.status}",
            }
            if v.exception_applies is not None:
                item["exception_applies"] = v.exception_applies
            results.append(item)
        return json.dumps({"results": results, "self_confidence": self_confidence})

    return reply


CRITERIA_DIR = REPO_ROOT / "data" / "criteria"


def committed_criteria() -> dict[str, CriteriaSet]:
    """Every committed criteria file, by file stem, in file-name order."""
    return {
        path.stem: CriteriaSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(CRITERIA_DIR.glob("*.yaml"))
    }


@dataclass(frozen=True)
class CitationTarget:
    """Where a criterion must be cited from: its document, section label, page and text."""

    document: str
    section: str
    page: int | None
    text: str


def citation_targets(criteria: CriteriaSet) -> dict[str, CitationTarget]:
    """Criterion id → the text the workflow verifies (the FDA label text for an NCCN stand-in)."""
    targets = {}
    for c in criteria.all_criteria():
        ref = c.fda_label_ref
        if c.defers_to == "nccn" and ref is not None:
            targets[c.id] = CitationTarget(ref.document, ref.section, None, ref.text)
        else:
            targets[c.id] = CitationTarget(
                c.document or criteria.policy_id, c.section, c.page, c.text
            )
    return targets


def unsigned_criteria_dir(directory: Path) -> Path:
    """Copies of the committed criteria files with the sign-off (`reviewed_by` / `reviewed_on`)
    removed, so the unreviewed-criteria paths stay tested after Maitri signed the files off."""
    directory.mkdir(parents=True, exist_ok=True)
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [ln for ln in lines if not ln.startswith(("reviewed_by:", "reviewed_on:"))]
        assert len(kept) == len(lines) - 2, f"{path.name}: expected a sign-off to remove"
        (directory / path.name).write_text("".join(kept), encoding="utf-8")
    return directory


def reviewed_versions() -> dict[str, str]:
    """Each criteria file's own policy document → the `policy_version` its rules were reviewed
    against (every file of one policy records the same version)."""
    return {c.policy_id: c.policy_version for c in committed_criteria().values()}


def register_row(document_id: str) -> PolicyDocumentInfo:
    """A synthetic source-register row; its URL and date are deliberately unlike the criteria
    files' own values.

    The version is "register version of <id>", except for a criteria file's own policy: there it
    is the reviewed `policy_version` with every space doubled. That is textually different from
    the file's value (so a citation's version provably comes from this row), yet the same version
    once whitespace is collapsed (Task 35 AC6), so a default run gets no "policy has changed"
    note."""
    reviewed = reviewed_versions().get(document_id)
    version = (
        "  ".join(reviewed.split())
        if reviewed is not None
        else f"register version of {document_id}"
    )
    return PolicyDocumentInfo(
        id=document_id,
        version=version,
        url=f"https://policies.example.test/{document_id}",
        retrieved="2026-11-20",
    )


def committed_retriever(
    *,
    without: Sequence[str] = (),
    extra: Sequence[PolicyChunk] = (),
    adjust: Callable[[PolicyChunk], PolicyChunk | None] | None = None,
    versions: Mapping[str, str | None] | None = None,
) -> MockPolicyRetriever:
    """Policy chunks built from the committed criteria files: one chunk per criterion text (and
    per FDA-label stand-in text), in the criterion's own document, section and page, in
    file-name order. `without` drops documents (not ingested); `extra` chunks go first;
    `adjust` may change a built chunk or drop it (return None); `versions` overrides the
    register version of the documents it names (None: the register has no version)."""
    chunks: list[PolicyChunk] = list(extra)
    seen: set[tuple[str, str, str]] = set()
    for criteria in committed_criteria().values():
        for target in citation_targets(criteria).values():
            key = (target.document, target.section, target.text)
            if target.document in without or key in seen:
                continue
            seen.add(key)
            n = sum(c.document_id == target.document for c in chunks)
            chunks.append(
                PolicyChunk(
                    f"{target.document}#chunk-{n}",
                    target.document,
                    target.section,
                    target.page,
                    target.text,
                )
            )
    if adjust is not None:
        chunks = [a for a in (adjust(c) for c in chunks) if a is not None]
    documents = sorted({c.document_id for c in chunks} | {d.id for d in load_catalog().documents})
    rows = [register_row(d) for d in documents]
    if versions:
        rows = [replace(r, version=versions[r.id]) if r.id in versions else r for r in rows]
    return MockPolicyRetriever(chunks=chunks, documents=rows)


@dataclass
class Harness:
    llm: FakeLlm
    recorder: InMemoryRecorder = field(default_factory=InMemoryRecorder)
    demo: bool = True
    retriever: MockPolicyRetriever = field(default_factory=committed_retriever)
    criteria_dir: Path = CRITERIA_DIR

    def deps(self) -> WorkflowDeps:
        settings = load_settings(env={})
        chart = MockChart()
        return WorkflowDeps(
            settings=settings,
            catalog=load_catalog(),
            chart=chart,
            eligibility=MockEligibility(chart),
            pa_lists=FilePaRequirements(),
            criteria=FileCriteriaStore(self.criteria_dir, demo_allow_unreviewed=self.demo),
            llm_backend=self.llm,
            recorder=self.recorder,
            retriever=self.retriever,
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
