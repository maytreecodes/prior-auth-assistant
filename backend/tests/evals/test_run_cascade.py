"""Task 19 AC7: `evals.run --cascade` runs the golden set with the cascade on, without editing
config. Offline: chains are built from settings (no calls), the database wiring and the case runs
are replaced by stand-ins, and results go to a temp dir."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

import evals.run as run_module
from app.adapters.llm.factory import BuiltChain, build_chain
from app.adapters.llm.fake import FakeLlm
from app.config import REPO_ROOT, LlmSettings, ProviderConfig, Settings
from app.workflow.recorder import InMemoryRecorder
from evals.golden import load_golden
from evals.run import results_payload
from evals.scoring import CaseOutcome, score
from tests.workflow.conftest import Harness

GOLDEN = {c.id: c for c in load_golden(REPO_ROOT / "evals" / "golden")}
NIM = ProviderConfig(
    name="nim",
    base_url="https://integrate.api.nvidia.com/v1",
    model="nim-model",
    api_key_env="NVIDIA_API_KEY",
    requests_per_minute=40,
)


@pytest.fixture
def settings(make_settings) -> Settings:  # type: ignore[no-untyped-def]
    s: Settings = make_settings(
        llm=LlmSettings(providers=[NIM]), nvidia_api_key=SecretStr("test-key-not-real")
    )
    return s


class _Main:
    """Stand-ins for main()'s outside world, recording what main asked for."""

    def __init__(self, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.settings = settings
        self.chain = build_chain(settings)
        self.fast_chain = build_chain(settings, reasoning_effort="none")
        self.fast_calls: list[tuple[Any, Any]] = []
        self.deps_calls: list[dict[str, Any]] = []
        self.results_dir = tmp_path / "results"
        monkeypatch.setattr(run_module, "load_settings", lambda *a, **k: settings)
        monkeypatch.setattr(run_module, "create_engine", lambda url: "engine")
        monkeypatch.setattr(run_module, "build_chain", self._build_chain)
        monkeypatch.setattr(run_module, "build_fast_chain", self._build_fast_chain)
        monkeypatch.setattr(run_module, "_deps", self._deps)
        monkeypatch.setattr(run_module, "run_all", lambda cases, run: ([], {}))
        monkeypatch.setattr(run_module, "_commit", lambda: "abc1234")
        monkeypatch.setattr(run_module, "RESULTS_DIR", self.results_dir)

    def _build_chain(self, settings: Settings, only: Any = None, **kw: Any) -> BuiltChain:
        assert only == ["nim"]
        assert kw.get("reasoning_effort") is None  # the careful chain keeps its own setting
        return self.chain

    def _build_fast_chain(self, settings: Settings, only: Any = None) -> BuiltChain:
        self.fast_calls.append((settings, only))
        return self.fast_chain

    def _deps(
        self, settings: Settings, engine: Any, chain: BuiltChain, fast_chain: Any = None
    ) -> str:
        self.deps_calls.append({"chain": chain, "fast_chain": fast_chain})
        return "deps"


def test_ac7_cascade_flag_builds_the_fast_chain_and_records_it(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub = _Main(settings, tmp_path, monkeypatch)
    out = run_module.main(["--provider", "nim", "--only", "G01", "--cascade"])
    assert stub.fast_calls == [(settings, ["nim"])]
    assert stub.deps_calls == [{"chain": stub.chain, "fast_chain": stub.fast_chain}]
    assert out.parent == stub.results_dir
    assert out.name.startswith("golden-nim-cascade-") and out.suffix == ".json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["cascade"] is True
    assert payload["fast_reasoning_effort"] == settings.llm.cascade.fast_reasoning_effort
    assert settings.llm.cascade.enabled is False  # the run never needed the config switch


def test_ac7_without_the_flag_the_run_is_unchanged(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub = _Main(settings, tmp_path, monkeypatch)
    out = run_module.main(["--provider", "nim", "--only", "G01"])
    assert stub.fast_calls == []
    assert [c["fast_chain"] for c in stub.deps_calls] == [None]
    assert "cascade" not in out.name
    assert out.name.startswith("golden-nim-")
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["cascade"] is False
    assert payload["fast_reasoning_effort"] is None


def test_ac7_the_eval_deps_carry_the_fast_chain(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = Harness(FakeLlm({})).deps()  # type: ignore[arg-type]
    monkeypatch.setattr(run_module, "build_deps", lambda s, engine: base)
    chain = build_chain(settings)
    fast = build_chain(settings, reasoning_effort="none")
    deps = run_module._deps(settings, "engine", chain, fast_chain=fast)  # type: ignore[arg-type]
    assert deps.llm_backend is chain
    assert deps.fast_llm_backend is fast
    assert isinstance(deps.recorder, InMemoryRecorder)


def test_ac7_the_eval_deps_without_a_fast_chain_have_the_cascade_off(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = Harness(FakeLlm({})).deps()  # type: ignore[arg-type]
    monkeypatch.setattr(run_module, "build_deps", lambda s, engine: base)
    deps = run_module._deps(settings, "engine", build_chain(settings))  # type: ignore[arg-type]
    assert deps.fast_llm_backend is None


def _payload(**kw: Any) -> dict[str, Any]:
    outcomes = [CaseOutcome("G01", "READY_FOR_REVIEW", [], 0, 1.0)]
    cases = [GOLDEN["G01"]]
    return results_payload(
        "nim", cases, score(cases, outcomes), outcomes, {}, ["m"], "criterion_eval v3", "abc", **kw
    )


@pytest.mark.parametrize("fast", ["none", "low"])
def test_ac7_results_payload_records_the_cascade_and_its_fast_setting(fast: str) -> None:
    payload = _payload(cascade=True, fast_reasoning_effort=fast)
    assert payload["cascade"] is True
    assert payload["fast_reasoning_effort"] == fast
    json.dumps(payload)


def test_ac7_results_payload_defaults_to_no_cascade() -> None:
    payload = _payload()
    assert payload["cascade"] is False
    assert payload["fast_reasoning_effort"] is None
    assert payload["provider"] == "nim"


def test_ac7_cascade_payload_fields_are_keyword_only() -> None:
    outcomes = [CaseOutcome("G01", "READY_FOR_REVIEW", [], 0, 1.0)]
    cases = [GOLDEN["G01"]]
    card = score(cases, outcomes)
    with pytest.raises(TypeError):
        results_payload("nim", cases, card, outcomes, {}, ["m"], "v3", "abc", True, "none")  # type: ignore[misc]
