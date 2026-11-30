from pathlib import Path

import pytest

from app.config import MIN_OVERLAP_CHARS, ConfigError, load_settings

SETTINGS_YAML = """
demo_allow_unreviewed_criteria: false
auto_submit: false
expose_logs_api: true
log_file: logs/app.jsonl
confidence:
  high: 0.85
  medium: 0.6
"""


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    (tmp_path / "settings.yaml").write_text(SETTINGS_YAML, encoding="utf-8")
    return tmp_path


def test_loads_yaml_and_env_into_typed_settings(config_dir: Path) -> None:
    s = load_settings(
        config_dir / "settings.yaml", env={"DATABASE_URL": "postgresql+psycopg://u:p@h/db"}
    )
    assert s.database_url == "postgresql+psycopg://u:p@h/db"
    assert s.confidence.high == 0.85
    assert s.confidence.medium == 0.6
    assert s.expose_logs_api is True


def test_demo_switch_defaults_to_false(config_dir: Path) -> None:
    assert (
        load_settings(config_dir / "settings.yaml", env={}).demo_allow_unreviewed_criteria is False
    )


def test_demo_switch_defaults_to_false_when_yaml_omits_it(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\n", encoding="utf-8"
    )
    assert load_settings(tmp_path / "settings.yaml", env={}).demo_allow_unreviewed_criteria is False


@pytest.mark.parametrize("value", ["true", "TRUE", "1"])
def test_demo_switch_can_be_turned_on_by_env(config_dir: Path, value: str) -> None:
    env = {"DEMO_ALLOW_UNREVIEWED_CRITERIA": value}
    assert (
        load_settings(config_dir / "settings.yaml", env=env).demo_allow_unreviewed_criteria is True
    )


@pytest.mark.parametrize("value", ["false", "0", ""])
def test_demo_switch_env_false_values(config_dir: Path, value: str) -> None:
    env = {"DEMO_ALLOW_UNREVIEWED_CRITERIA": value}
    assert (
        load_settings(config_dir / "settings.yaml", env=env).demo_allow_unreviewed_criteria is False
    )


@pytest.mark.parametrize("value", ["yes please", "maybe", "2"])
def test_demo_switch_garbage_is_rejected(config_dir: Path, value: str) -> None:
    with pytest.raises(ConfigError, match="DEMO_ALLOW_UNREVIEWED_CRITERIA"):
        load_settings(config_dir / "settings.yaml", env={"DEMO_ALLOW_UNREVIEWED_CRITERIA": value})


def test_auto_submit_defaults_to_false(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\n", encoding="utf-8"
    )
    assert load_settings(tmp_path / "settings.yaml", env={}).auto_submit is False


def test_missing_settings_file_gives_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_settings(tmp_path / "nope.yaml", env={})


def test_empty_settings_file_gives_clear_error(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "settings.yaml", env={})


@pytest.mark.parametrize(
    ("high", "medium"),
    [(0.5, 0.6), (1.2, 0.6), (0.9, -0.1)],
)
def test_invalid_thresholds_are_rejected(tmp_path: Path, high: float, medium: float) -> None:
    (tmp_path / "settings.yaml").write_text(
        f"confidence: {{high: {high}, medium: {medium}}}\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "settings.yaml", env={})


def test_api_keys_never_appear_in_repr(config_dir: Path) -> None:
    env = {"NVIDIA_API_KEY": "nvapi-supersecret", "OPENROUTER_API_KEY": "sk-or-supersecret"}
    s = load_settings(config_dir / "settings.yaml", env=env)
    assert "supersecret" not in repr(s)
    assert "supersecret" not in str(s)
    assert "supersecret" not in s.model_dump_json()
    assert s.nvidia_api_key is not None
    assert s.nvidia_api_key.get_secret_value() == "nvapi-supersecret"


def test_database_url_password_not_in_repr(config_dir: Path) -> None:
    s = load_settings(
        config_dir / "settings.yaml", env={"DATABASE_URL": "postgresql://u:hunter2@h/db"}
    )
    assert "hunter2" not in repr(s)


def test_relative_log_file_resolves_against_repo_root(config_dir: Path) -> None:
    s = load_settings(config_dir / "settings.yaml", env={})
    assert s.log_file.is_absolute()
    assert s.log_file.parts[-2:] == ("logs", "app.jsonl")


def test_dotenv_file_is_read_and_real_env_wins(config_dir: Path, tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "# comment\nNVIDIA_API_KEY=nvapi-fromfile\nDEMO_ALLOW_UNREVIEWED_CRITERIA=true\n",
        encoding="utf-8",
    )
    s = load_settings(
        config_dir / "settings.yaml",
        env={"DEMO_ALLOW_UNREVIEWED_CRITERIA": "false"},
        dotenv_path=dotenv,
    )
    assert s.nvidia_api_key is not None
    assert s.nvidia_api_key.get_secret_value() == "nvapi-fromfile"
    assert s.demo_allow_unreviewed_criteria is False


def test_committed_settings_keep_demo_switch_and_auto_submit_off() -> None:
    """Guardrail: the repo's own config must never ship with the demo switch or auto-submit on."""
    s = load_settings(env={})
    assert s.demo_allow_unreviewed_criteria is False
    assert s.auto_submit is False


def test_yaml_syntax_error_is_config_error(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("confidence: {high: 0.9\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "settings.yaml", env={})


def test_unknown_key_is_rejected(config_dir: Path) -> None:
    path = config_dir / "settings.yaml"
    path.write_text(SETTINGS_YAML + "expose_log_api: false\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="expose_log_api"):
        load_settings(path, env={})


@pytest.mark.parametrize("value", ['"yes"', '"on"', "1", '"true"'])
def test_yaml_flags_must_be_real_booleans(tmp_path: Path, value: str) -> None:
    (tmp_path / "settings.yaml").write_text(
        f"demo_allow_unreviewed_criteria: {value}\nconfidence: {{high: 0.9, medium: 0.5}}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="demo_allow_unreviewed_criteria"):
        load_settings(tmp_path / "settings.yaml", env={})


def test_importing_app_main_does_not_load_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    import app.config
    import app.main

    def boom(*_: object, **__: object) -> None:
        raise AssertionError("settings loaded at import")

    monkeypatch.setattr(app.config, "load_settings", boom)
    importlib.reload(app.main)


def test_committed_rag_settings_load() -> None:
    s = load_settings(env={})
    assert s.embeddings.model == "BAAI/bge-small-en-v1.5"
    assert s.embeddings.dim == 384
    assert 0 < s.retrieval.min_similarity < 1
    assert s.retrieval.chunk_overlap < s.retrieval.chunk_chars


def test_overlap_must_be_smaller_than_chunk(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\nretrieval: {chunk_chars: 100, chunk_overlap: 100}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="chunk_overlap"):
        load_settings(tmp_path / "settings.yaml", env={})


def _retrieval_settings(tmp_path: Path, overlap: int) -> Path:
    path = tmp_path / "settings.yaml"
    path.write_text(
        "confidence: {high: 0.9, medium: 0.5}\n"
        f"retrieval: {{chunk_chars: 1200, chunk_overlap: {overlap}}}\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("overlap", range(1, MIN_OVERLAP_CHARS))
def test_overlap_below_the_citation_minimum_is_rejected(tmp_path: Path, overlap: int) -> None:
    # A shorter overlap couldn't be told apart from coincidence when cited chunks are joined.
    with pytest.raises(ConfigError, match="chunk_overlap"):
        load_settings(_retrieval_settings(tmp_path, overlap), env={})


@pytest.mark.parametrize("overlap", [0, MIN_OVERLAP_CHARS, 200])
def test_no_overlap_or_at_least_the_minimum_is_accepted(tmp_path: Path, overlap: int) -> None:
    s = load_settings(_retrieval_settings(tmp_path, overlap), env={})
    assert s.retrieval.chunk_overlap == overlap


def test_the_overlap_minimum_is_twenty_characters() -> None:
    assert MIN_OVERLAP_CHARS == 20
