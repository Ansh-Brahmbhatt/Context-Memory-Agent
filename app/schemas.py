"""API request and response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=4000)


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=3, max_length=1000)
    category: str = Field(default="general", max_length=40)
    importance: int = Field(default=3, ge=1, le=5)


class MemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=1000)
    category: str | None = Field(default=None, max_length=40)
    importance: int | None = Field(default=None, ge=1, le=5)
