"""Small wrapper around the OpenAI Responses and Embeddings APIs."""

from __future__ import annotations

import logging
from functools import lru_cache

from openai import OpenAI

from app.config import settings

logger = logging.getLogger(__name__)


class OpenAIConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    if not settings.openai_api_key:
        raise OpenAIConfigurationError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=settings.openai_api_key, timeout=45.0, max_retries=2)


def is_configured() -> bool:
    return bool(settings.openai_api_key)


def generate_text(instructions: str, prompt: str, *, max_output_tokens: int = 700) -> str:
    client = get_client()
    response = client.responses.create(
        model=settings.openai_model,
        instructions=instructions,
        input=prompt,
        max_output_tokens=max_output_tokens,
    )
    text = getattr(response, "output_text", None)
    if not text:
        raise RuntimeError("The OpenAI response did not contain text output.")
    return text.strip()


def create_embedding(text: str) -> list[float] | None:
    if not is_configured():
        return None
    try:
        response = get_client().embeddings.create(
            model=settings.embedding_model,
            input=text[:8000],
        )
        return list(response.data[0].embedding)
    except Exception as exc:  # Semantic retrieval has a lexical fallback.
        logger.warning("Embedding request failed; using lexical retrieval: %s", exc)
        return None
