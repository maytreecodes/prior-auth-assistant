from pathlib import Path

import pytest
from pydantic import SecretStr

from app.adapters.llm.factory import build_chain
from app.config import ConfigError, LlmSettings, ProviderConfig, load_settings

PROVIDERS = [
    ProviderConfig(
        name="nim",
        base_url="https://integrate.api.nvidia.com/v1",
        model="nim-model",
        api_key_env="NVIDIA_API_KEY",
        requests_per_minute=40,
    ),
    ProviderConfig(
        name="openrouter",
        base_url="https://openrouter.ai/api/v1",
        model="or-model",
        api_key_env="OPENROUTER_API_KEY",
        requests_per_minute=20,
    ),
    ProviderConfig(name="ollama", model="qwen3:4b", requests_per_minute=30),
]


def test_order_is_kept_and_provider_without_key_is_skipped(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(llm=LlmSettings(providers=PROVIDERS), nvidia_api_key=SecretStr("nvapi-x"))
    chain = build_chain(s)
    assert chain.provider_names == ["nim", "ollama"]  # openrouter skipped: no key


def test_ollama_uses_the_ollama_base_url_setting(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(llm=LlmSettings(providers=PROVIDERS[2:]), ollama_base_url="http://x:1/v1")
    chain = build_chain(s)
    assert chain.base_urls == ["http://x:1/v1"]


def test_provider_names_can_be_restricted(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(
        llm=LlmSettings(providers=PROVIDERS),
        nvidia_api_key=SecretStr("a"),
        openrouter_api_key=SecretStr("b"),
    )
    assert build_chain(s, only=["openrouter"]).provider_names == ["openrouter"]


def test_unknown_api_key_env_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\n"
        "llm:\n  providers:\n"
        "    - {name: x, base_url: 'https://x', model: m, api_key_env: SOME_KEY,"
        " requests_per_minute: 1}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="api_key_env"):
        load_settings(tmp_path / "settings.yaml", env={})


def test_non_ollama_provider_needs_a_base_url() -> None:
    with pytest.raises(ValueError, match="base_url"):
        ProviderConfig(name="nim", model="m", api_key_env="NVIDIA_API_KEY", requests_per_minute=1)


def test_committed_settings_list_nim_then_openrouter_then_ollama() -> None:
    names = [p.name for p in load_settings(env={}).llm.providers]
    assert names == ["nim", "openrouter", "ollama"]


def test_unknown_provider_name_in_only_is_an_error(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(llm=LlmSettings(providers=PROVIDERS))
    with pytest.raises(ValueError, match="typo"):
        build_chain(s, only=["typo"])


def test_reasoning_effort_flows_from_config(make_settings) -> None:  # type: ignore[no-untyped-def]
    provider = ProviderConfig(
        name="ollama", model="qwen3:4b", requests_per_minute=30, reasoning_effort="none"
    )
    chain = build_chain(make_settings(llm=LlmSettings(providers=[provider])))
    assert chain.reasoning_efforts == ["none"]


def test_committed_ollama_config_turns_thinking_off() -> None:
    ollama = next(p for p in load_settings(env={}).llm.providers if p.name == "ollama")
    assert ollama.reasoning_effort == "none"
