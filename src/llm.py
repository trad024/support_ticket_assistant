"""The only place a chat model is built. Model IDs come from config/models.yaml, never from code."""
from langchain_core.language_models import BaseChatModel

from src.config import get_settings, load_models


def model_for(step: str, provider: str | None = None, tier: str | None = None) -> dict:
    """Resolve step -> tier -> pinned model entry. Pass `tier` to override (Task 6 replays)."""
    cfg = load_models()
    provider = provider or cfg["default_provider"]
    tier = tier or cfg["steps"][step]
    return {"provider": provider, "tier": tier, **cfg["providers"][provider]["tiers"][tier]}


def get_llm(step: str, provider: str | None = None, tier: str | None = None, temperature: float = 0) -> BaseChatModel:
    m = model_for(step, provider, tier)
    s = get_settings()
    if m["provider"] == "groq":
        from langchain_groq import ChatGroq
        # free tier: 8k tokens/min. The SDK retries 429s honouring Retry-After; we add no retry layer on top.
        return ChatGroq(model=m["model_id"], temperature=temperature, api_key=s.groq_api_key, max_retries=6)
    if m["provider"] == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(model=m["model_id"], temperature=temperature, base_url=s.ollama_url)
    raise ValueError(f"unknown provider: {m['provider']}")
