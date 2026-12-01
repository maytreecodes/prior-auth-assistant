"""Typed settings: `config/settings.yaml` for behaviour, environment variables for secrets.

Precedence: real environment variables > the local `.env` file > `settings.yaml` > defaults.
"""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    ValidationError,
    model_validator,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CRITERIA_DIR = REPO_ROOT / "data" / "criteria"  # the reviewed criteria files
DEFAULT_SETTINGS_PATH = REPO_ROOT / "config" / "settings.yaml"
DEFAULT_DOTENV_PATH = REPO_ROOT / ".env"
DEFAULT_CRITERIA_LABELS_PATH = REPO_ROOT / "config" / "criteria-labels.yaml"
DEFAULT_DATABASE_URL = "postgresql+psycopg://priorauth:priorauth@127.0.0.1:5432/priorauth"

_TRUE = {"true", "1"}
_FALSE = {"false", "0", ""}


class ConfigError(Exception):
    """Configuration is missing or invalid. The message never contains secret values."""


class Thresholds(BaseModel):
    """Numeric-score cut-offs for High / Medium confidence (design §9)."""

    model_config = ConfigDict(extra="forbid")

    high: float = Field(ge=0.0, le=1.0)
    medium: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.high < self.medium:
            raise ValueError("confidence.high must be >= confidence.medium")
        return self


# Env var -> Settings field for every provider API key. The single list of allowed key names.
API_KEY_FIELDS = {"NVIDIA_API_KEY": "nvidia_api_key", "OPENROUTER_API_KEY": "openrouter_api_key"}
API_KEY_ENVS = tuple(API_KEY_FIELDS)


class ProviderConfig(BaseModel):
    """One OpenAI-compatible provider. Order in the list is the failover order (design §10)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    model: str
    requests_per_minute: int = Field(gt=0)
    # None only for Ollama, which then uses the OLLAMA_BASE_URL setting.
    base_url: str | None = None
    # Name of the env var holding the key; None for providers that need no key (Ollama).
    api_key_env: str | None = None
    # Sent as `reasoning_effort` when set. "none" turns off qwen3's slow thinking on Ollama.
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.base_url is None and self.name != "ollama":
            raise ValueError(f"provider {self.name!r} needs a base_url")
        if self.api_key_env is not None and self.api_key_env not in API_KEY_ENVS:
            raise ValueError(f"api_key_env must be one of {API_KEY_ENVS}")
        return self


class CascadeSettings(BaseModel):
    """Speed cascade (Task 19): a fast pass with thinking off, then code-picked risky answers are
    re-checked one criterion per call on the normal chain. Off by default; Maitri decides."""

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool = False
    # Sent as `reasoning_effort` to every provider on the fast pass.
    fast_reasoning_effort: Literal["none", "low"] = "none"
    # Re-checks running at once. Each provider's rate limiter still applies.
    max_parallel: int = Field(default=4, ge=1, le=8)


class LlmSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_seconds: float = Field(default=60.0, gt=0)
    backoff_seconds: float = Field(default=2.0, ge=0)
    providers: list[ProviderConfig] = Field(default_factory=list)
    cascade: CascadeSettings = Field(default_factory=CascadeSettings)
    # Test-only: answer model calls from this recordings file (env PRIOR_AUTH_RECORDED_LLM), for
    # the Playwright smoke test. None in normal use.
    recorded_responses: Path | None = None


class EmbeddingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = "BAAI/bge-small-en-v1.5"
    dim: int = Field(default=384, gt=0)


# Policy citations join neighbouring chunks by finding the text they share
# (app/domain/citations.py). A smaller overlap than this can't be told apart from a coincidence.
MIN_OVERLAP_CHARS = 20


class RetrievalSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_chars: int = Field(default=1200, gt=0)
    chunk_overlap: int = Field(default=200, ge=0)
    candidates: int = Field(default=20, gt=0)
    min_similarity: float = Field(default=0.6, gt=0, lt=1)

    @model_validator(mode="after")
    def _overlap(self) -> Self:
        if self.chunk_overlap >= self.chunk_chars:
            raise ValueError("chunk_overlap must be smaller than chunk_chars")
        if 0 < self.chunk_overlap < MIN_OVERLAP_CHARS:
            raise ValueError(f"chunk_overlap must be 0 or at least {MIN_OVERLAP_CHARS}")
        return self


class WorkerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poll_seconds: float = Field(default=1.0, gt=0)
    max_attempts: int = Field(default=3, ge=1)
    # A running job older than this is assumed to belong to a dead worker and is reclaimed.
    stale_after_seconds: float = Field(default=600.0, gt=0)


HYPHEN_KEEP_PREFIXES = ("non", "first", "second", "third", "anti")


class IngestSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # PDF lines split as "<prefix>-" / "<word>" keep their hyphen ("non-small"), Task 35.
    hyphen_keep_prefixes: tuple[str, ...] = HYPHEN_KEEP_PREFIXES


class DemoUser(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9\-]+$")
    name: str
    role: Literal["coordinator", "oncologist", "nurse", "admin"]


class Settings(BaseModel):
    # Unknown keys are errors, so a misspelt flag can't silently fall back to its default.
    model_config = ConfigDict(extra="forbid")

    database_url: str = Field(default=DEFAULT_DATABASE_URL, repr=False, exclude=True)
    nvidia_api_key: SecretStr | None = Field(default=None, exclude=True)
    openrouter_api_key: SecretStr | None = Field(default=None, exclude=True)
    ollama_base_url: str = "http://localhost:11434/v1"

    # Strict: YAML "yes"/"on"/1 are rejected rather than read as true.
    demo_allow_unreviewed_criteria: StrictBool = False
    auto_submit: StrictBool = False
    expose_logs_api: StrictBool = True
    log_file: Path = REPO_ROOT / "logs" / "app.jsonl"
    criteria_labels_file: Path = DEFAULT_CRITERIA_LABELS_PATH
    confidence: Thresholds
    llm: LlmSettings = Field(default_factory=LlmSettings)
    embeddings: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    retrieval: RetrievalSettings = Field(default_factory=RetrievalSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    ingest: IngestSettings = Field(default_factory=IngestSettings)
    demo_users: tuple[DemoUser, ...] = ()

    def api_key(self, env_name: str) -> SecretStr | None:
        field = API_KEY_FIELDS.get(env_name)
        value: SecretStr | None = getattr(self, field) if field else None
        return value


def _parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be true/false or 1/0")


def _read_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"settings file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ConfigError(f"settings file is not valid YAML: {path}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"settings file is empty or not a mapping: {path}")
    return data


CriteriaLabels = dict[str, dict[str, str]]


def load_criteria_labels(path: Path) -> CriteriaLabels:
    """Plain rule names for the case screen (Task 21): policy_id -> criterion_id -> label.
    Display text only; a bad file is a startup error, never a per-request one."""
    if not path.is_file():
        raise ConfigError(f"criteria-labels file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ConfigError(f"criteria-labels file is not valid YAML: {path}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"criteria-labels file is empty or not a mapping: {path}")
    labels: CriteriaLabels = {}
    for policy_id, by_id in data.items():
        if not isinstance(by_id, dict):
            raise ConfigError(f"criteria-labels: {policy_id!r} is not a mapping ({path})")
        for criterion_id, label in by_id.items():
            if not isinstance(label, str) or not label.strip():
                raise ConfigError(
                    f"criteria-labels: {policy_id} {criterion_id} needs a non-blank label ({path})"
                )
        labels[str(policy_id)] = {str(k): v.strip() for k, v in by_id.items()}
    return labels


def load_settings(
    path: Path | None = None,
    env: Mapping[str, str] | None = None,
    dotenv_path: Path | None = None,
) -> Settings:
    """Load settings. With `env=None` the process environment and the repo's `.env` are used;
    with an explicit `env` (tests), only `dotenv_path` is read, never the developer's own `.env`.
    """
    values = _read_yaml(path or DEFAULT_SETTINGS_PATH)
    if env is None:
        merged_env = _read_dotenv(dotenv_path or DEFAULT_DOTENV_PATH)
        merged_env.update(os.environ)
    else:
        merged_env = _read_dotenv(dotenv_path) if dotenv_path else {}
        merged_env.update(env)

    if "DATABASE_URL" in merged_env:
        values["database_url"] = merged_env["DATABASE_URL"]
    if "OLLAMA_BASE_URL" in merged_env:
        values["ollama_base_url"] = merged_env["OLLAMA_BASE_URL"]
    for key, field in API_KEY_FIELDS.items():
        if merged_env.get(key):
            values[field] = merged_env[key]
    if merged_env.get("PRIOR_AUTH_RECORDED_LLM"):
        recorded = Path(merged_env["PRIOR_AUTH_RECORDED_LLM"])
        llm = dict(values.get("llm") or {})
        llm["recorded_responses"] = recorded if recorded.is_absolute() else REPO_ROOT / recorded
        values["llm"] = llm
    if "DEMO_ALLOW_UNREVIEWED_CRITERIA" in merged_env:
        values["demo_allow_unreviewed_criteria"] = _parse_bool(
            "DEMO_ALLOW_UNREVIEWED_CRITERIA", merged_env["DEMO_ALLOW_UNREVIEWED_CRITERIA"]
        )

    if "log_file" in values:
        log_file = Path(values["log_file"])
        values["log_file"] = log_file if log_file.is_absolute() else REPO_ROOT / log_file

    try:
        return Settings(**values)
    except ValidationError as exc:
        # loc + message only; pydantic's `input` (which could hold a secret) is never included.
        fields = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigError(f"invalid settings: {fields}") from None
