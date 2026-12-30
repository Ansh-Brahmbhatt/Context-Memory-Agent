"""Shared state contract for the Context Memory Agent graph."""

from __future__ import annotations

from typing import Any, TypedDict

from sqlalchemy.orm import Session


class AgentState(TypedDict, total=False):
    db: Session
    owner_id: str
    conversation_id: str
    user_message: str
    source_message_id: int
    history: list[dict[str, str]]
    plan: dict[str, Any]
    orchestration_route: str
    agents_invoked: list[str]
    retrieved: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    admin_memories: list[dict[str, Any]]
    admin_query: str
    admin_action: str
    memories_added: int
    memories_updated: int
    memory_error: str | None
    answer: str
