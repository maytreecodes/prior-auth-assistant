import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _write(path: Path, lines: list[dict[str, object] | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = [line if isinstance(line, str) else json.dumps(line) for line in lines]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


LINES: list[dict[str, object] | str] = [
    {"event": "a", "case_id": "c1", "level": "info", "timestamp": "2026-11-29T10:00:00Z"},
    {"event": "b", "case_id": "c2", "level": "error", "timestamp": "2026-11-29T11:00:00Z"},
    "this is not json",
    {"event": "c", "case_id": "c1", "level": "warning", "timestamp": "2026-11-29T12:00:00Z"},
    {"event": "d", "case_id": "c1", "level": "debug", "timestamp": "2026-11-29T13:00:00Z"},
]


def test_filters_by_case_id(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    events = [x["event"] for x in _client(s).get("/logs", params={"case_id": "c1"}).json()]
    assert events == ["a", "c", "d"]


def test_filters_by_minimum_level(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    events = [x["event"] for x in _client(s).get("/logs", params={"level": "warning"}).json()]
    assert events == ["b", "c"]


def test_filters_by_since(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    resp = _client(s).get("/logs", params={"since": "2026-11-29T11:30:00Z"})
    assert [x["event"] for x in resp.json()] == ["c", "d"]


def test_malformed_line_is_skipped(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    resp = _client(s).get("/logs")
    assert resp.status_code == 200
    assert len(resp.json()) == 4


def test_missing_log_file_returns_empty_list(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    assert not s.log_file.exists()
    resp = _client(s).get("/logs")
    assert resp.status_code == 200
    assert resp.json() == []


def test_invalid_level_is_422(make_settings) -> None:  # type: ignore[no-untyped-def]
    resp = _client(make_settings()).get("/logs", params={"level": "loud"})
    assert resp.status_code == 422


def test_invalid_since_is_422(make_settings) -> None:  # type: ignore[no-untyped-def]
    resp = _client(make_settings()).get("/logs", params={"since": "yesterday-ish"})
    assert resp.status_code == 422


def test_limit_returns_most_recent(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    resp = _client(s).get("/logs", params={"limit": 2})
    assert [x["event"] for x in resp.json()] == ["c", "d"]


def test_logs_api_disabled_returns_404(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(expose_logs_api=False)
    _write(s.log_file, LINES)
    assert _client(s).get("/logs").status_code == 404


def test_since_without_timezone_is_treated_as_utc(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings()
    _write(s.log_file, LINES)
    resp = _client(s).get("/logs", params={"since": "2026-11-29T11:30:00"})
    assert resp.status_code == 200
    assert [x["event"] for x in resp.json()] == ["c", "d"]
