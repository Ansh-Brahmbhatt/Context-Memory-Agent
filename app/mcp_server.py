"""Standalone MCP server exposing the same memory store to external agents.

Run with: python -m app.mcp_server
This local stdio server uses MCP_OWNER_ID as its namespace and is intended for
local development or a trusted MCP client, not direct public internet exposure.
"""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from app.db import SessionLocal, init_db
from app.models import Memory, utc_now
from app.services.memory_service import create_manual_memory, memory_to_dict, retrieve_memories

mcp = FastMCP("context-memory-agent")
OWNER_ID = os.getenv("MCP_OWNER_ID", "local-mcp-user")


@mcp.tool()
def search_memories(query: str, limit: int = 5) -> list[dict]:
    """Find relevant active memories using semantic or lexical similarity."""
    with SessionLocal() as db:
        matches = retrieve_memories(db, OWNER_ID, query, limit=max(1, min(limit, 10)))
        return [memory_to_dict(memory, score) for memory, score in matches]


@mcp.tool()
def list_memories(include_archived: bool = False) -> list[dict]:
    """List memories in the MCP server's configured memory namespace."""
    with SessionLocal() as db:
        query = select(Memory).where(Memory.owner_id == OWNER_ID)
        if not include_archived:
            query = query.where(Memory.is_active.is_(True))
        rows = db.scalars(query.order_by(Memory.updated_at.desc()).limit(100)).all()
        return [memory_to_dict(row) for row in rows]


@mcp.tool()
def save_memory(content: str, category: str = "general", importance: int = 3) -> dict:
    """Save a durable fact or preference to long-term memory."""
    if len(content.strip()) < 3 or len(content) > 1000:
        raise ValueError("content must contain 3 to 1000 characters")
    with SessionLocal() as db:
        memory = create_manual_memory(db, OWNER_ID, content, category, max(1, min(importance, 5)))
        return memory_to_dict(memory)


@mcp.tool()
def archive_memory(memory_id: int) -> dict:
    """Archive a memory so it is no longer included in retrieval."""
    with SessionLocal() as db:
        memory = db.scalar(select(Memory).where(Memory.id == memory_id, Memory.owner_id == OWNER_ID))
        if not memory:
            return {"status": "not_found", "id": memory_id}
        memory.is_active = False
        memory.updated_at = utc_now()
        db.commit()
        return {"status": "archived", "id": memory_id}


if __name__ == "__main__":
    init_db()
    mcp.run(transport="stdio")
