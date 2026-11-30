"""Build the recordings the Playwright smoke test replays (Task 14 AC6). No live model calls.

    uv run python ../scripts/record_e2e_llm.py        (from backend/)

Runs the real workflow for each smoke-test case with `FakeLlm` answering from the same reviewed
verdict scripts the workflow tests use (tests/workflow), captures every prompt and reply, and
writes `data/recorded-llm/e2e.json` keyed by `MockRecordedLlm.key`. Drafts (document request,
care-team note) aren't recorded: the workflow then uses its plain template, as it would if the
model failed. Rerun this after any change to a prompt, the chart rendering or the criteria;
`tests/llm/test_e2e_recordings.py` fails in CI when the committed file is stale.
"""

import json
import sys
from collections.abc import Sequence
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.adapters.llm.fake import FakeLlm  # noqa: E402
from app.adapters.llm.recorded import MockRecordedLlm  # noqa: E402
from app.config import REPO_ROOT  # noqa: E402
from app.db.seeds import load_seed_file  # noqa: E402
from app.ports.llm import ChatMessage, ChatReply  # noqa: E402
from app.workflow.events import EhrOrderEvent, OrderedItem  # noqa: E402
from app.workflow.graph import run_case  # noqa: E402
from tests.workflow.conftest import Harness, Verdict, order, verdicts  # noqa: E402

OUT = REPO_ROOT / "data" / "recorded-llm" / "e2e.json"
STAGE = ("dx-nsclc", "stage[0].summary.text")
HISTOLOGY = ("dx-nsclc", "extension[0].valueCodeableConcept.text")
DRIVERS = [(m, "valueCodeableConcept.text") for m in ("egfr", "alk", "ros1", "ret")]
PEMETREXED = ("mr-pemetrexed", "medicationCodeableConcept.text")
CRC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}

# case → (the order, the reviewed verdicts for its target drug)
CASES: dict[str, tuple[str, list[str] | None, dict[str, Verdict]]] = {
    "demo-1": (
        "demo-1",
        None,
        {
            "II.U.1-stage": Verdict("met", [STAGE]),
            "II.U.1-drivers": Verdict("met", DRIVERS),
            "II.U.1.c": Verdict("met", [HISTOLOGY, PEMETREXED]),
            "I.B": Verdict("not_met"),
        },
    ),
    "demo-2": (
        "demo-2",
        None,
        {
            "II.H": Verdict("missing_evidence", [("lab-pending", "content[0].attachment.data")]),
            "I.B": Verdict("not_met"),
        },
    ),
    "demo-3": (
        "demo-3",
        None,
        {
            **CRC,
            "PPC-intolerance": Verdict("not_met"),
            "PPC-attestation": Verdict("not_met"),
        },
    ),
    "g14-uhc-mvasi": ("g14-uhc-mvasi", None, CRC),
}


def _regimen_change(scenario: str) -> list[str]:
    """The seeded approval's regimen with its preset applied, as "Simulate regimen change" does."""
    seeds = load_seed_file()
    approved = next(a for a in seeds["approvals"] if a["scenario"] == scenario)
    change = seeds["regimen_changes"][scenario]
    codes = [d["hcpcs"] for d in approved["drugs"] if d["hcpcs"] not in change["remove"]]
    return codes + list(change["add"])


# demo-5's regimen change: FOLFOX + Mvasi → FOLFIRI + Mvasi
CASES["demo-5 regimen change"] = ("demo-5", _regimen_change("demo-5"), CRC)


class _Capture:
    """Answers through FakeLlm and keeps every prompt → reply pair."""

    def __init__(self, inner: FakeLlm) -> None:
        self.inner = inner
        self.name, self.model = inner.name, inner.model
        self.recorded: dict[str, str] = {}

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        reply = self.inner.chat(messages, json_mode=json_mode, prompt_id=prompt_id)
        self.recorded[MockRecordedLlm.key(prompt_id, messages)] = reply.text
        return reply


def _event(scenario: str, codes: list[str] | None) -> EhrOrderEvent:
    event = EhrOrderEvent.model_validate(order(scenario))
    if codes is None:
        return event
    return event.model_copy(update={"drugs": tuple(OrderedItem(hcpcs=c) for c in codes)})


def build_recordings(verbose: bool = False) -> dict[str, str]:
    """Every smoke-test prompt → its reply, from the reviewed verdict scripts (no network)."""
    recordings: dict[str, str] = {}
    for label, (scenario, codes, spec) in CASES.items():
        capture = _Capture(FakeLlm({"criterion_eval": [verdicts(spec)]}))
        # demo switch off, as in the e2e run: unreviewed criteria would stop the case here too
        harness = Harness(capture, demo=False)  # type: ignore[arg-type]
        result = run_case(harness.deps(), f"record-{scenario}", _event(scenario, codes))
        recordings.update(capture.recorded)
        if verbose:
            print(f"{label:24} {result.status:20} {len(capture.recorded)} prompt(s) recorded")
    return recordings


def main() -> None:
    recordings = build_recordings(verbose=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(recordings, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Saved {len(recordings)} recordings to {OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
