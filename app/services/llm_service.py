"""Provider-neutral text generation and embedding adapters.

OpenAI-compatible APIs (including Ollama's compatibility endpoint) use the
OpenAI client. Ollama native mode is supported for local generation/embeddings.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from contextvars import ContextVar

import httpx
from openai import OpenAI

from app.config import settings

logger = logging.getLogger(__name__)
usage_context: ContextVar[dict] = ContextVar("llm_usage", default={})


class ProviderConfigurationError(RuntimeError):
    pass


def _provider() -> str:
    return settings.llm_provider.strip().lower()


def is_configured() -> bool:
    provider = _provider()
    return provider == "ollama" or bool(settings.llm_api_key or settings.llm_base_url)


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    provider = _provider()
    if provider not in {"openai-compatible", "ollama"}:
        raise ProviderConfigurationError(f"Unsupported provider: {provider}")
    if provider == "openai-compatible" and not (settings.llm_api_key or settings.llm_base_url):
        raise ProviderConfigurationError("LLM_API_KEY is not configured")
    return OpenAI(api_key=settings.llm_api_key or "local", base_url=settings.llm_base_url or None,
                  timeout=90.0, max_retries=2)


def _ollama_url() -> str:
    return (settings.llm_base_url or "http://localhost:11434").rstrip("/")


def generate_text(instructions: str, prompt: str, *, max_output_tokens: int = 700) -> str:
    provider = _provider()
    model = settings.ollama_model if provider == "ollama" else settings.llm_model
    if provider == "ollama" and not settings.llm_base_url.endswith("/v1"):
        response = httpx.post(f"{_ollama_url()}/api/chat", json={
            "model": model, "stream": False,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
            "options": {"num_predict": max_output_tokens},
        }, timeout=90.0)
        response.raise_for_status()
        data = response.json()
        usage_context.set({"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")})
        return data["message"]["content"].strip()
    client = get_client()
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
        max_tokens=max_output_tokens,
    )
    text = response.choices[0].message.content
    usage = response.usage
    usage_context.set({"prompt_tokens": getattr(usage, "prompt_tokens", None), "completion_tokens": getattr(usage, "completion_tokens", None)})
    if not text:
        raise RuntimeError("The model response did not contain text output.")
    return text.strip()


def create_embedding(text: str) -> list[float] | None:
    if not is_configured():
        return None
    provider = _provider()
    try:
        if provider == "ollama" and not settings.llm_base_url.endswith("/v1"):
            response = httpx.post(f"{_ollama_url()}/api/embed", json={
                "model": settings.embedding_model, "input": text[:8000],
            }, timeout=90.0)
            response.raise_for_status()
            return list(response.json()["embeddings"][0])
        model = settings.embedding_model
        response = get_client().embeddings.create(model=model, input=text[:8000])
        return list(response.data[0].embedding)
    except Exception as exc:
        logger.warning("Embedding request failed; using lexical retrieval: %s", exc)
        return None
