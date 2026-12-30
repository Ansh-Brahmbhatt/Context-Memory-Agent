"""Memory librarian specialist for safe, read-only memory administration."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.agents.state import AgentState
from app.models import Memory
from app.services.memory_service import memory_to_dict, retrieve_memories


def memory_admin_agent(state: AgentState) -> dict[str, Any]:
    db = state["db"]
    owner_id = state["owner_id"]
    action = state.get("admin_action", "")

    if action == "list_memories":
        memories = db.scalars(
            select(Memory)
            .where(Memory.owner_id == owner_id, Memory.is_active.is_(True))
            .order_by(Memory.updated_at.desc())
            .limit(100)
        ).all()
        result = [memory_to_dict(memory) for memory in memories]
    elif action == "archive_request":
        query = state.get("admin_query", "").strip()
        matches = retrieve_memories(db, owner_id, query, limit=5) if query else []
        result = [memory_to_dict(memory, score) for memory, score in matches]
    else:
        result = []

    return {
        "admin_memories": result,
        "agents_invoked": state.get("agents_invoked", []) + ["memory_admin"],
    }
