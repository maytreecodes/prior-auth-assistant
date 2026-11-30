"""Task 19 AC3: the fast provider chain — same providers, same failover order, thinking turned
down to the cascade's `fast_reasoning_effort`. No network: building a chain makes no calls."""

from collections.abc import Callable

import pytest
from pydantic import SecretStr

from app.adapters.llm.factory import build_chain, build_fast_chain
from app.config import CascadeSettings, LlmSettings, ProviderConfig, Settings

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
        reasoning_effort="high",
    ),
    ProviderConfig(
        name="ollama", model="qwen3:4b", requests_per_minute=30, reasoning_effort="none"
    ),
]
KEYS = {"nvidia_api_key": SecretStr("test-key-a"), "openrouter_api_key": SecretStr("test-key-b")}


def _settings(make_settings, fast: str = "none"):  # type: ignore[no-untyped-def]
    llm = LlmSettings(providers=PROVIDERS, cascade=CascadeSettings(fast_reasoning_effort=fast))
    return make_settings(llm=llm, **KEYS)


@pytest.mark.parametrize("fast", ["none", "low"])
def test_ac3_fast_chain_has_the_same_providers_in_order_each_with_the_fast_effort(
    make_settings: Callable[..., Settings], fast: str
) -> None:
    s = _settings(make_settings, fast)
    normal = build_chain(s)
    chain = build_fast_chain(s)
    assert chain.provider_names == ["nim", "openrouter", "ollama"] == normal.provider_names
    assert chain.models == normal.models
    assert chain.base_urls == normal.base_urls
    assert chain.reasoning_efforts == [fast, fast, fast]


def test_ac3_the_normal_chain_keeps_each_providers_own_effort(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = _settings(make_settings, "low")
    build_fast_chain(s)  # building the fast chain never changes the configured providers
    assert build_chain(s).reasoning_efforts == [None, "high", "none"]
    assert [p.reasoning_effort for p in s.llm.providers] == [None, "high", "none"]


def test_ac3_build_chain_reasoning_effort_overrides_every_provider(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = _settings(make_settings)
    assert build_chain(s, reasoning_effort="low").reasoning_efforts == ["low", "low", "low"]


def test_ac3_fast_chain_can_be_restricted_to_one_provider(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = _settings(make_settings, "low")
    chain = build_fast_chain(s, only=["openrouter"])
    assert chain.provider_names == ["openrouter"]
    assert chain.reasoning_efforts == ["low"]


def test_ac3_fast_chain_skips_a_provider_without_a_key_like_the_normal_chain(make_settings) -> None:  # type: ignore[no-untyped-def]
    llm = LlmSettings(providers=PROVIDERS, cascade=CascadeSettings())
    s = make_settings(llm=llm, nvidia_api_key=SecretStr("test-key-a"))
    assert build_fast_chain(s).provider_names == ["nim", "ollama"]


def test_ac3_fast_chain_with_an_unknown_provider_name_is_an_error(make_settings) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="typo"):
        build_fast_chain(_settings(make_settings), only=["typo"])
