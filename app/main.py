"""FastAPI application for the Context Memory Agent demo."""

from __future__ import annotations

import logging
import time
import uuid
import hmac
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db, init_db
from app.models import Conversation, Memory, Message, utc_now
from app.schemas import ChatRequest, MemoryCreateRequest, MemoryUpdateRequest
from app.services.agent import run_agent
from app.services.memory_service import create_manual_memory, memory_to_dict, retrieve_memories
from app.services.llm_service import is_configured, usage_context

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Context Memory Agent",
    description="A context-aware assistant with supervisor-led multi-agent orchestration, persistent memory, and MCP tools.",
    version="1.1.0",
)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def optional_demo_password(request: Request, call_next):
    """Protect a shared hosted demo with an optional passphrase.

    Set APP_ACCESS_PASSWORD in the hosting dashboard and the browser UI will
    ask for it once per tab. Keep the password out of the repository.
    """
    protected = request.url.path.startswith("/api/") and request.url.path not in {
        "/api/status", "/api/unlock"
    }
    if settings.app_access_password and protected:
        supplied = request.headers.get("x-app-password", "")
        if not hmac.compare_digest(supplied, settings.app_access_password):
            return JSONResponse(
                status_code=401,
                content={"detail": "This demo is password-protected. Unlock it to continue."},
            )
    return await call_next(request)


@app.on_event("startup")
def startup() -> None:
    init_db()


def resolve_owner(request: Request, response: Response) -> str:
    owner_id = request.cookies.get(settings.cookie_name, "")
    try:
        owner_id = str(uuid.UUID(owner_id))
    except (ValueError, TypeError, AttributeError):
        owner_id = str(uuid.uuid4())
        response.set_cookie(
            key=settings.cookie_name,
            value=owner_id,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            max_age=60 * 60 * 24 * 180,
            path="/",
        )
    return owner_id


def _conversation_or_404(db: Session, conversation_id: str, owner_id: str) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == owner_id,
        )
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/status")
def status(request: Request, response: Response) -> dict[str, object]:
    resolve_owner(request, response)
    return {
        "llm_configured": is_configured(),
        "provider": settings.llm_provider,
        "access_required": bool(settings.app_access_password),
        "model": settings.llm_model,
        "embedding_model": settings.embedding_model,
        "environment": settings.app_env,
    }


@app.post("/api/unlock")
def unlock(payload: dict[str, str]) -> dict[str, bool]:
    if not settings.app_access_password:
        return {"valid": True}
    supplied = str(payload.get("password", ""))
    return {"valid": hmac.compare_digest(supplied, settings.app_access_password)}


@app.get("/api/conversations")
def list_conversations(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    owner_id = resolve_owner(request, response)
    conversations = db.scalars(
        select(Conversation).where(Conversation.owner_id == owner_id)
        .order_by(Conversation.updated_at.desc()).limit(50)
    ).all()
    return [{
        "id": item.id,
        "title": item.title,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    } for item in conversations]


@app.post("/api/conversations")
def create_conversation(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    owner_id = resolve_owner(request, response)
    conversation = Conversation(id=str(uuid.uuid4()), owner_id=owner_id, title="New conversation")
    db.add(conversation)
    db.commit()
    return {"id": conversation.id, "title": conversation.title}


@app.get("/api/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    owner_id = resolve_owner(request, response)
    _conversation_or_404(db, conversation_id, owner_id)
    messages = db.scalars(
        select(Message).where(
            Message.owner_id == owner_id,
            Message.conversation_id == conversation_id,
        ).order_by(Message.created_at.asc())
    ).all()
    return [{
        "id": item.id,
        "role": item.role,
        "content": item.content,
        "created_at": item.created_at.isoformat(),
    } for item in messages]


@app.post("/api/chat")
def chat(
    payload: ChatRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    owner_id = resolve_owner(request, response)
    message_text = payload.message.strip()
    if not message_text:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    if payload.conversation_id:
        conversation = _conversation_or_404(db, payload.conversation_id, owner_id)
    else:
        conversation = Conversation(id=str(uuid.uuid4()), owner_id=owner_id, title=message_text[:55])
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    user_message = Message(
        owner_id=owner_id,
        conversation_id=conversation.id,
        role="user",
        content=message_text,
    )
    db.add(user_message)
    db.commit()
    db.refresh(user_message)

    started_at = time.perf_counter()
    usage_context.set({})
    try:
        result = run_agent(
            db=db,
            owner_id=owner_id,
            conversation_id=conversation.id,
            user_message=message_text,
            source_message_id=user_message.id,
        )
    except Exception as exc:
        logger.exception("Agent workflow failed")
        raise HTTPException(status_code=500, detail="The agent workflow failed. Check server logs.") from exc

    assistant_message = Message(
        owner_id=owner_id,
        conversation_id=conversation.id,
        role="assistant",
        content=result["answer"],
    )
    db.add(assistant_message)
    conversation.updated_at = utc_now()
    if conversation.title == "New conversation":
        conversation.title = message_text[:55]
    db.commit()
    return {
        "conversation_id": conversation.id,
        "answer": result["answer"],
        "memories_added": result["memories_added"],
        "memories_updated": result["memories_updated"],
        "retrieved_memories": result["retrieved_memories"],
        "stats": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "latency_ms": round((time.perf_counter() - started_at) * 1000),
            "prompt_tokens": usage_context.get().get("prompt_tokens"),
            "completion_tokens": usage_context.get().get("completion_tokens"),
            "memories_retrieved": len(result["retrieved_memories"]),
            "memories_added": result["memories_added"],
            "memories_updated": result["memories_updated"],
            "agents_invoked": result.get("agents_invoked", []),
            "orchestration_route": result.get("orchestration_route", "chat"),
            "routing_reason": result.get("routing_reason", ""),
            "memory_error": result.get("memory_error"),
        },
    }


@app.get("/api/memories")
def list_memories(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    include_archived: bool = False,
) -> list[dict[str, object]]:
    owner_id = resolve_owner(request, response)
    query = select(Memory).where(Memory.owner_id == owner_id)
    if not include_archived:
        query = query.where(Memory.is_active.is_(True))
    memories = db.scalars(query.order_by(Memory.updated_at.desc()).limit(200)).all()
    return [memory_to_dict(item) for item in memories]


@app.post("/api/memories")
def add_memory(
    payload: MemoryCreateRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    owner_id = resolve_owner(request, response)
    active_count = db.scalar(
        select(Memory.id).where(Memory.owner_id == owner_id, Memory.is_active.is_(True)).limit(1)
    )
    if active_count is not None:
        count = len(db.scalars(select(Memory.id).where(Memory.owner_id == owner_id, Memory.is_active.is_(True))).all())
    else:
        count = 0
    if count >= settings.max_memories_per_session:
        raise HTTPException(status_code=409, detail="Memory limit reached for this browser session")
    memory = create_manual_memory(db, owner_id, payload.content, payload.category, payload.importance)
    return memory_to_dict(memory)


@app.patch("/api/memories/{memory_id}")
def update_memory(
    memory_id: int,
    payload: MemoryUpdateRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    owner_id = resolve_owner(request, response)
    memory = db.scalar(select(Memory).where(Memory.id == memory_id, Memory.owner_id == owner_id))
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    if payload.content is not None:
        memory.content = payload.content.strip()
        from app.services.llm_service import create_embedding
        memory.embedding = create_embedding(memory.content)
    if payload.category is not None:
        memory.category = payload.category
    if payload.importance is not None:
        memory.importance = payload.importance
    memory.updated_at = utc_now()
    db.commit()
    db.refresh(memory)
    return memory_to_dict(memory)


@app.post("/api/memories/{memory_id}/archive")
def archive_memory(
    memory_id: int,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    owner_id = resolve_owner(request, response)
    memory = db.scalar(select(Memory).where(Memory.id == memory_id, Memory.owner_id == owner_id))
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    memory.is_active = False
    memory.updated_at = utc_now()
    db.commit()
    return {"status": "archived", "id": memory_id}


@app.delete("/api/data")
def delete_all_data(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    owner_id = resolve_owner(request, response)
    db.execute(delete(Message).where(Message.owner_id == owner_id))
    db.execute(delete(Conversation).where(Conversation.owner_id == owner_id))
    db.execute(delete(Memory).where(Memory.owner_id == owner_id))
    db.commit()
    return {"status": "deleted"}
