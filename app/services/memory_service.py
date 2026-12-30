
"""Memory extraction, ranking, deduplication, and lifecycle operations."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Memory, utc_now
from app.services.llm_service import generate_text, is_configured, create_embedding

logger = logging.getLogger(__name__)

VALID_CATEGORIES = {
    "preference", "profile", "goal", "project",
    "work", "education", "general"
}


def cosine_similarity(
    a: list[float] | None,
    b: list[float] | None
) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0

    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5

    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


def lexical_similarity(query: str, content: str) -> float:
    tokens_a = {
        t for t in re.findall(r"[a-z0-9]+", query.lower())
        if len(t) > 2
    }
    tokens_b = {
        t for t in re.findall(r"[a-z0-9]+", content.lower())
        if len(t) > 2
    }

    if not tokens_a or not tokens_b:
        return 0.0

    return len(tokens_a & tokens_b) / max(
        1, len(tokens_a | tokens_b)
    )


def _heuristic_extract(text: str) -> list[dict[str, Any]]:
    """Fallback for explicit memory statements when no API key is set."""

    cleaned = text.strip()

    patterns = [
        r"^(?:please\s+)?remember(?:\s+that)?\s+(.+)$",
        r"^(?:note\s+that)\s+(.+)$",
    ]

    for pattern in patterns:
        match = re.match(pattern, cleaned, flags=re.IGNORECASE)

        if match:
            candidate = match.group(1).strip().rstrip(". ")

            if candidate:
                return [{
                    "content": candidate,
                    "category": "general",
                    "confidence": 0.75,
                    "importance": 3,
                }]

    return []


def extract_memory_candidates(text: str, existing: list[Memory]) -> list[dict[str, Any]]:
    # Preserve the user's exact wording for explicit memory instructions.
    explicit_candidates = _heuristic_extract(text)
    if explicit_candidates:
        return explicit_candidates

    if not is_configured():
        return []

    current = [
        {
            "id": memory.id,
            "category": memory.category,
            "content": memory.content,
        }
        for memory in existing[:40]
    ]

    prompt = f"""Analyze the user's latest message and identify durable information worth remembering.

Return ONLY valid JSON in this exact shape:
{{"memories": [{{"content": "short atomic fact", "category": "preference|profile|goal|project|work|education|general", "confidence": 0.0, "importance": 1, "supersedes_id": null}}]}}

Rules:
- Extract only stable preferences, user profile facts, goals, ongoing projects, work or education facts.
- Do not store one-off questions, temporary facts, guesses, secrets, passwords, API keys, or sensitive personal data.
- Return an empty memories array when there is nothing durable to remember.
- Keep each memory atomic and concise; do not copy the full conversation.
- If a new fact clearly replaces an existing fact, set supersedes_id to that existing numeric id. Otherwise use null.
- confidence must be between 0 and 1; importance must be an integer from 1 to 5.

Existing active memories:
{json.dumps(current, ensure_ascii=False)}

Latest user message:
{text}
"""

    try:
        raw = generate_text(
            "You extract durable user memories conservatively. Never infer facts that the user did not state.",
            prompt,
            max_output_tokens=500,
        )

        parsed = _parse_json(raw)
        candidates = parsed.get("memories", []) if isinstance(parsed, dict) else []

        result: list[dict[str, Any]] = []

        for item in candidates:
            if not isinstance(item, dict):
                continue

            content = str(item.get("content", "")).strip()

            if len(content) < 4 or len(content) > 500:
                continue

            category = str(item.get("category", "general")).lower()

            result.append({
                "content": content,
                "category": category if category in VALID_CATEGORIES else "general",
                "confidence": max(
                    0.0, min(1.0, float(item.get("confidence", 0.8)))
                ),
                "importance": max(
                    1, min(5, int(item.get("importance", 3)))
                ),
                "supersedes_id": item.get("supersedes_id"),
            })

        return result[:5]

    except Exception as exc:
        logger.warning(
            "Memory extraction failed; using explicit-memory fallback: %s",
            exc,
        )
        return _heuristic_extract(text)


def _parse_json(raw: str) -> Any:
    raw = raw.strip()

    if raw.startswith("```"):
        raw = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw,
            flags=re.IGNORECASE,
        )

    try:
        return json.loads(raw)

    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")

        if start >= 0 and end > start:
            return json.loads(raw[start:end + 1])

        raise


def _is_global_instruction(memory: Memory) -> bool:
    """Identify instructions that apply across different conversation topics."""

    if memory.category == "preference":
        return True

    content = memory.content.casefold().strip()

    instruction_markers = (
        "when answering",
        "while answering",
        "when responding",
        "while responding",
        "give ",
        "prefer ",
        "always ",
        "never ",
        "answer in",
        "use a ",
        "explain using",
        "explain with",
        "go to the deepest",
        "keep answers",
    )

    return any(marker in content for marker in instruction_markers)


def retrieve_memories(
    db: Session,
    owner_id: str,
    query: str,
    limit: int = 5,
) -> list[tuple[Memory, float]]:
    """Retrieve relevant memories, prioritising global response instructions."""

    memories = db.scalars(
        select(Memory).where(
            Memory.owner_id == owner_id,
            Memory.is_active.is_(True),
        )
    ).all()

    if not memories:
        return []

    query_embedding = create_embedding(query)
    now = datetime.now(timezone.utc)

    ranked = []
    global_instructions = []

    for memory in memories:

        semantic = (
            cosine_similarity(query_embedding, memory.embedding)
            if query_embedding and memory.embedding
            else 0.0
        )

        lexical = lexical_similarity(query, memory.content)

        relevance = (
            semantic
            if query_embedding and memory.embedding
            else lexical
        )

        updated_at = memory.updated_at or now

        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)

        age_days = max(
            0.0,
            (now - updated_at).total_seconds() / 86400,
        )

        recency = math.exp(-age_days / 90.0)

        score = (
            0.82 * relevance
            + 0.10 * (memory.importance / 5)
            + 0.08 * recency
        )

        if _is_global_instruction(memory):
            global_instructions.append((memory, max(score, 0.50)))
        else:
            ranked.append((memory, score))

    global_instructions.sort(key=lambda x: x[1], reverse=True)
    ranked.sort(key=lambda x: x[1], reverse=True)

    # Always prioritise global response instructions.
    selected = global_instructions[:limit]

    # Fill remaining slots with relevant topic-specific memories.
    remaining = max(0, limit - len(selected))

    relevant_memories = [
        pair for pair in ranked
        if pair[1] >= 0.21
    ]

    selected.extend(relevant_memories[:remaining])

    return selected


def apply_memory_candidates(
    db: Session,
    owner_id: str,
    candidates: list[dict[str, Any]],
    source_message_id: int | None = None,
) -> tuple[int, int]:

    added = updated = 0

    for candidate in candidates:
        content = str(candidate["content"]).strip()
        embedding = create_embedding(content)

        existing = db.scalars(
            select(Memory).where(
                Memory.owner_id == owner_id,
                Memory.is_active.is_(True),
            )
        ).all()

        target: Memory | None = None
        supersedes_id = candidate.get("supersedes_id")

        if supersedes_id is not None:
            try:
                possible = db.get(Memory, int(supersedes_id))

                if (
                    possible
                    and possible.owner_id == owner_id
                    and possible.is_active
                ):
                    target = possible

            except (TypeError, ValueError):
                target = None

        if target is None:
            best_score = 0.0

            for memory in existing:
                score = (
                    cosine_similarity(embedding, memory.embedding)
                    if embedding and memory.embedding
                    else lexical_similarity(content, memory.content)
                )

                if score > best_score:
                    best_score, target = score, memory

            if best_score < 0.90 and (
                not target
                or content.casefold() != target.content.casefold()
            ):
                target = None

        if target:
            target.content = content
            target.category = candidate.get("category", target.category)
            target.confidence = float(
                candidate.get("confidence", target.confidence)
            )
            target.importance = int(
                candidate.get("importance", target.importance)
            )
            target.embedding = embedding or target.embedding
            target.source_message_id = source_message_id
            target.updated_at = utc_now()

            updated += 1

        elif len(existing) < settings.max_memories_per_session:
            db.add(Memory(
                owner_id=owner_id,
                content=content,
                category=candidate.get("category", "general"),
                confidence=float(candidate.get("confidence", 0.8)),
                importance=int(candidate.get("importance", 3)),
                embedding=embedding,
                source_message_id=source_message_id,
            ))

            added += 1

    db.commit()

    return added, updated


def create_manual_memory(
    db: Session,
    owner_id: str,
    content: str,
    category: str,
    importance: int,
) -> Memory:

    memory = Memory(
        owner_id=owner_id,
        content=content.strip(),
        category=category if category in VALID_CATEGORIES else "general",
        importance=importance,
        confidence=1.0,
        embedding=create_embedding(content),
    )

    db.add(memory)
    db.commit()
    db.refresh(memory)

    return memory


def memory_to_dict(
    memory: Memory,
    score: float | None = None
) -> dict[str, Any]:

    return {
        "id": memory.id,
        "content": memory.content,
        "category": memory.category,
        "confidence": memory.confidence,
        "importance": memory.importance,
        "is_active": memory.is_active,
        "created_at": memory.created_at.isoformat() if memory.created_at else None,
        "updated_at": memory.updated_at.isoformat() if memory.updated_at else None,
        "score": round(score, 3) if score is not None else None,
    }
