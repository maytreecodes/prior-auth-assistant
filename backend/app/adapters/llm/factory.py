"""Build the provider chain and structured client from settings."""

from collections.abc import Sequence

from app.adapters.llm.chain import ProviderChain
from app.adapters.llm.openai_compatible import OpenAICompatibleChat
from app.adapters.llm.rate_limiter import RateLimiter
from app.adapters.llm.structured import StructuredLlm
from app.config import ProviderConfig, Settings
from app.logging_setup import get_logger

log = get_logger()

# Ollama ignores the key, but the OpenAI client requires a non-empty one.
_OLLAMA_PLACEHOLDER_KEY = "ollama"


class BuiltChain(ProviderChain):
    @property
    def provider_names(self) -> list[str]:
        return [b.name for b in self._typed_backends()]

    @property
    def models(self) -> list[str]:
        return [b.model for b in self._typed_backends()]

    @property
    def reasoning_efforts(self) -> list[str | None]:
        return [b.reasoning_effort for b in self._typed_backends()]

    @property
    def base_urls(self) -> list[str]:
        return [b.base_url for b in self._typed_backends()]

    def _typed_backends(self) -> list[OpenAICompatibleChat]:
        return [b for b in self.backends if isinstance(b, OpenAICompatibleChat)]


def make_backend(
    settings: Settings, provider: ProviderConfig, model: str | None = None
) -> OpenAICompatibleChat | None:
    """One provider's backend, or None when its API key isn't configured."""
    if provider.api_key_env:
        key = settings.api_key(provider.api_key_env)
        if key is None:
            log.warning("llm_provider_skipped_no_key", provider=provider.name)
            return None
        api_key = key.get_secret_value()
    else:
        api_key = _OLLAMA_PLACEHOLDER_KEY
    return OpenAICompatibleChat(
        name=provider.name,
        base_url=provider.base_url or settings.ollama_base_url,
        api_key=api_key,
        model=model or provider.model,
        timeout_seconds=settings.llm.timeout_seconds,
        reasoning_effort=provider.reasoning_effort,
    )


def build_chain(settings: Settings, only: Sequence[str] | None = None) -> BuiltChain:
    known = {p.name for p in settings.llm.providers}
    unknown = set(only or ()) - known
    if unknown:
        raise ValueError(f"unknown provider(s) {sorted(unknown)}; configured: {sorted(known)}")
    backends: list[tuple[OpenAICompatibleChat, RateLimiter]] = []
    for provider in settings.llm.providers:
        if only is not None and provider.name not in only:
            continue
        backend = make_backend(settings, provider)
        if backend is not None:
            backends.append((backend, RateLimiter(provider.requests_per_minute)))
    return BuiltChain(backends, backoff_seconds=settings.llm.backoff_seconds)


def build_llm(settings: Settings, only: Sequence[str] | None = None) -> StructuredLlm:
    return StructuredLlm(build_chain(settings, only))
