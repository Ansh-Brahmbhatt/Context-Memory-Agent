"""Memory manager specialist: extracts and persists durable user information."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.agents.state import AgentState
from app.models import Memory
from app.services.memory_service import apply_memory_candidates, extract_memory_candidates

logger = logging.getLogger(__name__)


def memory_manager_agent(state: AgentState) -> dict[str, Any]:
    db = state["db"]
    owner_id = state["owner_id"]
    try:
        existing = db.scalars(
            select(Memory).where(Memory.owner_id == owner_id, Memory.is_active.is_(True))
        ).all()
        candidates = extract_memory_candidates(state["user_message"], existing)
        added, updated = apply_memory_candidates(
            db,
            owner_id,
            candidates,
            state.get("source_message_id"),
        )
        return {
            "candidates": candidates,
            "memories_added": added,
            "memories_updated": updated,
            "agents_invoked": state.get("agents_invoked", []) + ["memory_manager"],
        }
    except Exception as exc:
        db.rollback()
        logger.exception("Memory manager agent failed")
        return {
            "candidates": [],
            "memories_added": 0,
            "memories_updated": 0,
            "memory_error": type(exc).__name__,
            "agents_invoked": state.get("agents_invoked", []) + ["memory_manager"],
        }
