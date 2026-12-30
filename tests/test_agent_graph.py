import pytest

pytest.importorskip("langgraph")

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Conversation, Memory, Message
from app.services.agent import build_agent_graph


@pytest.fixture

def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def seed_conversation(db: Session, owner_id: str = "owner-1") -> tuple[str, int]:
    conversation_id = "conversation-1"
    conversation = Conversation(id=conversation_id, owner_id=owner_id, title="Test")
    db.add(conversation)
    db.flush()
    user_message = Message(
        owner_id=owner_id,
        conversation_id=conversation_id,
        role="user",
        content="test request",
    )
    db.add(user_message)
    db.commit()
    db.refresh(user_message)
    return conversation_id, user_message.id


def run_graph(db: Session, message: str):
    conversation_id, source_message_id = seed_conversation(db)
    return build_agent_graph().invoke({
        "db": db,
        "owner_id": "owner-1",
        "conversation_id": conversation_id,
        "user_message": message,
        "source_message_id": source_message_id,
    })


def test_normal_chat_invokes_retrieval_and_conversation_agents(db_session):
    result = run_graph(db_session, "What is semantic retrieval?")

    assert result["agents_invoked"] == ["supervisor", "retrieval", "conversation"]
    assert result["admin_action"] == "chat"
    assert result["memories_added"] == 0


def test_explicit_memory_instruction_invokes_memory_manager(db_session):
    result = run_graph(db_session, "Remember that I prefer concise explanations.")

    assert result["agents_invoked"] == ["supervisor", "memory_manager", "conversation"]
    assert result["memories_added"] == 1
    saved = db_session.scalars(select(Memory)).all()
    assert len(saved) == 1
    assert saved[0].content == "I prefer concise explanations"


def test_memory_library_request_uses_read_only_librarian(db_session):
    db_session.add(Memory(owner_id="owner-1", content="Prefers concise answers", category="preference"))
    db_session.commit()

    result = run_graph(db_session, "Show all my saved memories")

    assert result["agents_invoked"] == ["supervisor", "memory_admin", "conversation"]
    assert "Prefers concise answers" in result["answer"]
