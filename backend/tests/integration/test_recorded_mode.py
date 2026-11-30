"""Task 14 AC6: the setting selects recorded mode in the production wiring (`build_deps`)."""

import json
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.adapters.llm.recorded import MockRecordedLlm
from app.config import load_settings
from app.ports.llm import ChatMessage
from app.workflow.factory import build_deps

pytestmark = pytest.mark.integration


def test_build_deps_uses_the_recordings_file_when_set(engine: Engine, tmp_path: Path) -> None:
    messages = (ChatMessage("user", "synthetic prompt"),)
    path = tmp_path / "recordings.json"
    path.write_text(
        json.dumps({MockRecordedLlm.key("criterion_eval", messages): "recorded reply"}),
        encoding="utf-8",
    )
    deps = build_deps(load_settings(env={"PRIOR_AUTH_RECORDED_LLM": str(path)}), engine)
    assert isinstance(deps.llm_backend, MockRecordedLlm)
    reply = deps.llm_backend.chat(messages, json_mode=False, prompt_id="criterion_eval")
    assert reply.text == "recorded reply"  # loaded from that file


def test_build_deps_uses_the_provider_chain_otherwise(engine: Engine) -> None:
    deps = build_deps(load_settings(env={}), engine)
    assert not isinstance(deps.llm_backend, MockRecordedLlm)
