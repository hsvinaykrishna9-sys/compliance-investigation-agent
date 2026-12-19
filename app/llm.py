"""Chat model factory. The API key always comes from the environment, never from code."""
from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from .config import Settings, get_settings


class MissingAPIKey(RuntimeError):
    pass


def _rate_limiter():
    """Free-tier Gemini keys allow only a few requests per minute; LLM_RPM keeps us under it."""
    import os

    rpm = float(os.getenv("LLM_RPM", "0") or 0)
    if rpm <= 0:
        return None
    from langchain_core.rate_limiters import InMemoryRateLimiter

    return InMemoryRateLimiter(requests_per_second=rpm / 60, check_every_n_seconds=0.5, max_bucket_size=1)


def get_chat_model(settings: Settings | None = None) -> BaseChatModel:
    s = settings or get_settings()
    if s.llm_provider == "gemini":
        import os

        if not os.getenv("GOOGLE_API_KEY"):
            raise MissingAPIKey("Set GOOGLE_API_KEY (or GEMINI_API_KEY) to use Gemini.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=s.llm_model, temperature=0, rate_limiter=_rate_limiter())
    if s.llm_provider == "openai":
        import os

        if not os.getenv("OPENAI_API_KEY"):
            raise MissingAPIKey("Set OPENAI_API_KEY to use OpenAI.")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=s.llm_model, temperature=0, rate_limiter=_rate_limiter())
    raise ValueError(f"Unknown LLM_PROVIDER {s.llm_provider!r}; use 'gemini' or 'openai'.")
