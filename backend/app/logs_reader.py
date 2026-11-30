"""Reads `logs/app.jsonl` for `GET /logs`. Logs carry IDs and statuses only, never PHI."""

import json
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class LogLevel(StrEnum):
    debug = "debug"
    info = "info"
    warning = "warning"
    error = "error"
    critical = "critical"


_RANK = {level: i for i, level in enumerate(LogLevel)}


def _parse_time(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        ts = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return _as_utc(ts)


def _as_utc(ts: datetime) -> datetime:
    """A timestamp without a timezone is read as UTC, matching the log timestamps."""
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _matches(
    line: dict[str, Any], case_id: str | None, level: LogLevel | None, since: datetime | None
) -> bool:
    if case_id is not None and line.get("case_id") != case_id:
        return False
    if level is not None:
        rank = _RANK.get(LogLevel(line["level"])) if line.get("level") in _RANK else None
        if rank is None or rank < _RANK[level]:
            return False
    if since is not None:
        ts = _parse_time(line.get("timestamp"))
        if ts is None or ts < since:
            return False
    return True


def read_logs(
    path: Path,
    *,
    case_id: str | None = None,
    level: LogLevel | None = None,
    since: datetime | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Return the most recent matching lines, oldest first. Malformed lines are skipped."""
    if not path.is_file():
        return []
    since = _as_utc(since) if since is not None else None
    matched: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(line, dict) and _matches(line, case_id, level, since):
            matched.append(line)
    return matched[-limit:]
