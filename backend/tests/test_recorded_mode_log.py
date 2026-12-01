"""Task 33 AC5: when recorded LLM responses are configured (`PRIOR_AUTH_RECORDED_LLM`), the API and
the worker each log one `recorded_llm_mode_on` WARNING at startup naming the recordings file.
Nothing is logged when it's off. No database and no model calls are needed: the worker loop is
stopped before its first job."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.worker.__main__ as worker_main
from app.config import Settings, load_settings
from app.main import create_app

RECORDINGS = "t33-synthetic-recordings.json"
NO_DB = "postgresql+psycopg://x:y@127.0.0.1:1/none"


class _StopWorker(Exception):
    """Raised in place of the first job poll, so `main()` returns to the test."""


def _settings(tmp_path: Path, *, recorded: bool) -> Settings:
    env = {"DATABASE_URL": NO_DB}
    if recorded:
        path = tmp_path / RECORDINGS
        path.write_text("{}", encoding="utf-8")
        env["PRIOR_AUTH_RECORDED_LLM"] = str(path)
    base = load_settings(env=env)
    return Settings(**{**base.__dict__, "log_file": tmp_path / "logs" / "app.jsonl"})


def _lines(settings: Settings) -> list[dict[str, object]]:
    if not settings.log_file.exists():
        return []
    text = settings.log_file.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line]


def _recorded_lines(settings: Settings) -> list[dict[str, object]]:
    return [line for line in _lines(settings) if line.get("event") == "recorded_llm_mode_on"]


def _start_api(settings: Settings) -> None:
    with TestClient(create_app(settings)):  # runs the startup (lifespan) and shutdown
        pass


def _start_worker(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(*_: object, **__: object) -> bool:
        raise _StopWorker

    monkeypatch.setattr(worker_main, "load_settings", lambda *a, **k: settings)
    monkeypatch.setattr(worker_main, "process_next_job", stop)
    with pytest.raises(_StopWorker):
        worker_main.main()


def _assert_one_warning_naming_the_file(settings: Settings, started: str) -> None:
    lines = _lines(settings)
    assert any(line.get("event") == started for line in lines), f"{started} not logged"
    (line,) = _recorded_lines(settings)
    assert line["level"] == "warning"
    # The file name must be readable in the line (a key containing "name" would be redacted).
    assert any(RECORDINGS in str(value) for value in line.values()), line


def test_ac5_api_logs_one_recorded_mode_warning_at_startup(tmp_path: Path) -> None:
    settings = _settings(tmp_path, recorded=True)
    assert settings.llm.recorded_responses is not None
    _start_api(settings)
    _assert_one_warning_naming_the_file(settings, "api_started")


def test_ac5_worker_logs_one_recorded_mode_warning_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path, recorded=True)
    _start_worker(settings, monkeypatch)
    _assert_one_warning_naming_the_file(settings, "worker_started")


def test_ac5_api_logs_nothing_about_recorded_mode_when_it_is_off(tmp_path: Path) -> None:
    settings = _settings(tmp_path, recorded=False)
    assert settings.llm.recorded_responses is None
    _start_api(settings)
    assert any(line.get("event") == "api_started" for line in _lines(settings))
    assert _recorded_lines(settings) == []


def test_ac5_worker_logs_nothing_about_recorded_mode_when_it_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path, recorded=False)
    _start_worker(settings, monkeypatch)
    assert any(line.get("event") == "worker_started" for line in _lines(settings))
    assert _recorded_lines(settings) == []
