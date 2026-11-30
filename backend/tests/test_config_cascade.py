"""Task 19 AC2 (and the committed default of AC1): the `llm.cascade` config block."""

from pathlib import Path

import pytest
import yaml

from app.config import DEFAULT_SETTINGS_PATH, CascadeSettings, ConfigError, load_settings

BASE = "confidence: {high: 0.85, medium: 0.6}\n"


def _load(tmp_path: Path, cascade_yaml: str | None) -> object:
    text = BASE if cascade_yaml is None else BASE + "llm:\n  cascade:\n" + cascade_yaml
    path = tmp_path / "settings.yaml"
    path.write_text(text, encoding="utf-8")
    return load_settings(path, env={})


def test_ac2_defaults_when_the_block_is_left_out(tmp_path: Path) -> None:
    cascade = _load(tmp_path, None).llm.cascade  # type: ignore[attr-defined]
    assert cascade.enabled is False
    assert cascade.fast_reasoning_effort == "none"
    assert cascade.max_parallel == 4


def test_ac2_defaults_of_the_model_itself() -> None:
    c = CascadeSettings()
    assert (c.enabled, c.fast_reasoning_effort, c.max_parallel) == (False, "none", 4)


def test_ac2_every_field_can_be_set(tmp_path: Path) -> None:
    yaml_block = "    enabled: true\n    fast_reasoning_effort: low\n    max_parallel: 8\n"
    cascade = _load(tmp_path, yaml_block).llm.cascade  # type: ignore[attr-defined]
    assert (cascade.enabled, cascade.fast_reasoning_effort, cascade.max_parallel) == (
        True,
        "low",
        8,
    )


@pytest.mark.parametrize("value", [1, 8])
def test_ac2_max_parallel_boundaries_are_accepted(tmp_path: Path, value: int) -> None:
    cascade = _load(tmp_path, f"    max_parallel: {value}\n").llm.cascade  # type: ignore[attr-defined]
    assert cascade.max_parallel == value


@pytest.mark.parametrize("value", [0, 9, -1])
def test_ac2_max_parallel_outside_1_to_8_is_a_config_error(tmp_path: Path, value: int) -> None:
    with pytest.raises(ConfigError, match="max_parallel"):
        _load(tmp_path, f"    max_parallel: {value}\n")


@pytest.mark.parametrize("value", ["high", "medium", "off", "''"])
def test_ac2_fast_reasoning_effort_other_than_none_or_low_is_a_config_error(
    tmp_path: Path, value: str
) -> None:
    with pytest.raises(ConfigError, match="fast_reasoning_effort"):
        _load(tmp_path, f"    fast_reasoning_effort: {value}\n")


@pytest.mark.parametrize("value", ["none", "low"])
def test_ac2_fast_reasoning_effort_none_or_low_is_accepted(tmp_path: Path, value: str) -> None:
    cascade = _load(tmp_path, f"    fast_reasoning_effort: {value}\n").llm.cascade  # type: ignore[attr-defined]
    assert cascade.fast_reasoning_effort == value


def test_ac2_an_unknown_key_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cascade"):
        _load(tmp_path, "    enabled: false\n    max_paralel: 2\n")


@pytest.mark.parametrize("value", ['"yes"', '"on"', "1", "'true'"])  # bare yes/on are YAML booleans
def test_ac2_enabled_must_be_a_real_boolean(tmp_path: Path, value: str) -> None:
    with pytest.raises(ConfigError, match="enabled"):
        _load(tmp_path, f"    enabled: {value}\n")


def test_ac2_cascade_must_be_a_mapping(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(BASE + "llm:\n  cascade: true\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="cascade"):
        load_settings(path, env={})


def test_ac1_committed_settings_turn_the_cascade_on() -> None:
    # Maitri's decision after the AC8 run (2026-11-30, REVIEW_QUEUE 2p); the code default stays off.
    assert load_settings(env={}).llm.cascade.enabled is True
    raw = yaml.safe_load(DEFAULT_SETTINGS_PATH.read_text(encoding="utf-8"))
    assert raw["llm"]["cascade"]["enabled"] is True  # written down, not just a default
