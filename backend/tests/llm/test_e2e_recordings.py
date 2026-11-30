"""Task 14 AC6: the committed e2e recordings are exactly what the recording script builds now.
A prompt, chart, criteria or verdict change makes them stale, and this test says so (no DB, no
network: the script runs the workflow with FakeLlm and the committed-criteria retriever)."""

import importlib.util
import json
from types import ModuleType

from app.config import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "record_e2e_llm.py"
COMMITTED = REPO_ROOT / "data" / "recorded-llm" / "e2e.json"
RERUN = (
    "data/recorded-llm/e2e.json is stale: a prompt, chart, criteria or verdict change altered "
    "the recorded prompts. Rerun `uv run python ../scripts/record_e2e_llm.py` (from backend/) "
    "and commit the result."
)


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("record_e2e_llm", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_recordings_match_what_the_script_builds() -> None:
    built = _script().build_recordings()
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))
    assert built == committed, RERUN


def test_there_is_one_recording_per_recorded_prompt() -> None:
    built = _script().build_recordings()
    assert len(built) == 5, sorted(built)
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in built.items())
