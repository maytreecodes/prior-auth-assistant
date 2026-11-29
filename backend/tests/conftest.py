from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings, Thresholds


@pytest.fixture
def make_settings(tmp_path: Path) -> Callable[..., Settings]:
    """Settings for unit tests: logs go to a temp dir, no secrets, demo switch off."""

    def _make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "database_url": "postgresql+psycopg://x:y@127.0.0.1:1/none",
            "log_file": tmp_path / "logs" / "app.jsonl",
            "confidence": Thresholds(high=0.85, medium=0.6),
        }
        values.update(overrides)
        return Settings(**values)

    return _make
