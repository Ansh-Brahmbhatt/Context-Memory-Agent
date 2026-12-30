"""Retrieval specialist: fetches relevant memories and recent conversation history."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.agents.state import AgentState
from app.config import settings
from app.models import Message
from app.services.memory_service import memory_to_dict, retrieve_memories

logger = logging.getLogger(__name__)


def retrieval_agent(state: AgentState) -> dict[str, Any]:
    db = state["db"]
    owner_id = state["owner_id"]
    try:
        selected = retrieve_memories(db, owner_id, state["user_message"], limit=5)
        messages = db.scalars(
            select(Message)
            .where(
                Message.owner_id == owner_id,
                Message.conversation_id == state["conversation_id"],
                Message.id != state["source_message_id"],
            )
            .order_by(Message.created_at.desc())
            .limit(settings.max_history_messages)
        ).all()
        history = [{"role": item.role, "content": item.content} for item in reversed(messages)]
        retrieved = [
            {"memory": memory_to_dict(memory, score), "score": score}
            for memory, score in selected
        ]
    except Exception:
        logger.exception("Retrieval agent failed")
        raise

    return {
        "retrieved": retrieved,
        "history": history,
        "agents_invoked": state.get("agents_invoked", []) + ["retrieval"],
    }
