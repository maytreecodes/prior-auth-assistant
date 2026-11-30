"""Task 19 AC1/AC3: the production wiring (`build_deps`) builds the fast chain only when the cascade
is enabled and the recorded-LLM test mode is off. Building chains makes no network calls."""

import json
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.adapters.llm.factory import BuiltChain
from app.adapters.llm.recorded import MockRecordedLlm
from app.config import CascadeSettings, Settings, load_settings
from app.ports.llm import ChatMessage
from app.workflow.factory import build_deps

pytestmark = pytest.mark.integration

KEYS = {"NVIDIA_API_KEY": "test-key-a", "OPENROUTER_API_KEY": "test-key-b"}


def _with_cascade(settings: Settings, **cascade: object) -> Settings:
    llm = settings.llm.model_copy(update={"cascade": CascadeSettings(**cascade)})  # type: ignore[arg-type]
    return settings.model_copy(update={"llm": llm})


def _recordings(tmp_path: Path) -> Path:
    path = tmp_path / "recordings.json"
    key = MockRecordedLlm.key("criterion_eval", (ChatMessage("user", "synthetic prompt"),))
    path.write_text(json.dumps({key: "recorded reply"}), encoding="utf-8")
    return path


def test_ac1_committed_settings_build_the_fast_chain(engine: Engine) -> None:
    # The committed config turns the cascade on (Maitri, 2026-11-30, REVIEW_QUEUE 2p).
    deps = build_deps(load_settings(env=KEYS), engine)
    assert isinstance(deps.fast_llm_backend, BuiltChain)


@pytest.mark.parametrize("fast", ["none", "low"])
def test_ac3_enabled_builds_the_fast_chain_over_the_same_providers(
    engine: Engine, fast: str
) -> None:
    settings = _with_cascade(load_settings(env=KEYS), enabled=True, fast_reasoning_effort=fast)
    deps = build_deps(settings, engine)
    normal, quick = deps.llm_backend, deps.fast_llm_backend
    assert isinstance(normal, BuiltChain) and isinstance(quick, BuiltChain)
    assert quick.provider_names == normal.provider_names == ["nim", "openrouter", "ollama"]
    assert quick.models == normal.models
    assert quick.reasoning_efforts == [fast] * 3
    assert normal.reasoning_efforts == [p.reasoning_effort for p in settings.llm.providers]


def test_ac3_disabled_builds_no_fast_chain(engine: Engine) -> None:
    settings = _with_cascade(load_settings(env=KEYS), enabled=False, fast_reasoning_effort="low")
    assert build_deps(settings, engine).fast_llm_backend is None


def test_ac3_recorded_mode_builds_no_fast_chain_even_when_enabled(
    engine: Engine, tmp_path: Path
) -> None:
    env = {**KEYS, "PRIOR_AUTH_RECORDED_LLM": str(_recordings(tmp_path))}
    settings = _with_cascade(load_settings(env=env), enabled=True)
    deps = build_deps(settings, engine)
    assert isinstance(deps.llm_backend, MockRecordedLlm)
    assert deps.fast_llm_backend is None
