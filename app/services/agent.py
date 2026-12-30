"""LangGraph supervisor workflow for the Context Memory Agent."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.conversation import conversation_agent
from app.agents.memory_admin import memory_admin_agent
from app.agents.memory_manager import memory_manager_agent
from app.agents.retrieval import retrieval_agent
from app.agents.state import AgentState
from app.agents.supervisor import supervisor_agent

logger = logging.getLogger(__name__)


def _after_supervisor(state: AgentState) -> str:
    if state.get("orchestration_route") == "memory_admin":
        return "memory_admin_agent"
    plan = state.get("plan", {})
    if plan.get("should_retrieve"):
        return "retrieval_agent"
    if plan.get("should_store"):
        return "memory_manager_agent"
    return "conversation_agent"


def _after_retrieval(state: AgentState) -> str:
    plan = state.get("plan", {})
    return "memory_manager_agent" if plan.get("should_store") else "conversation_agent"


def build_agent_graph():
    """Create a stateful, conditional multi-agent workflow.

    The supervisor chooses the path. Retrieval and memory management are separate
    specialists, and the conversation specialist is responsible for the final reply.
    """
    workflow = StateGraph(AgentState)
    workflow.add_node("supervisor", supervisor_agent)
    workflow.add_node("retrieval_agent", retrieval_agent)
    workflow.add_node("memory_manager_agent", memory_manager_agent)
    workflow.add_node("memory_admin_agent", memory_admin_agent)
    workflow.add_node("conversation_agent", conversation_agent)

    workflow.add_edge(START, "supervisor")
    workflow.add_conditional_edges(
        "supervisor",
        _after_supervisor,
        {
            "retrieval_agent": "retrieval_agent",
            "memory_manager_agent": "memory_manager_agent",
            "memory_admin_agent": "memory_admin_agent",
            "conversation_agent": "conversation_agent",
        },
    )
    workflow.add_conditional_edges(
        "retrieval_agent",
        _after_retrieval,
        {
            "memory_manager_agent": "memory_manager_agent",
            "conversation_agent": "conversation_agent",
        },
    )
    workflow.add_edge("memory_manager_agent", "conversation_agent")
    workflow.add_edge("memory_admin_agent", "conversation_agent")
    workflow.add_edge("conversation_agent", END)
    return workflow.compile()


AGENT_GRAPH = build_agent_graph()


def run_agent(
    db: Session,
    owner_id: str,
    conversation_id: str,
    user_message: str,
    source_message_id: int,
) -> dict[str, Any]:
    result = AGENT_GRAPH.invoke({
        "db": db,
        "owner_id": owner_id,
        "conversation_id": conversation_id,
        "user_message": user_message,
        "source_message_id": source_message_id,
    })
    return {
        "answer": result.get("answer", "I couldn't generate a response."),
        "memories_added": result.get("memories_added", 0),
        "memories_updated": result.get("memories_updated", 0),
        "retrieved_memories": [item["memory"] for item in result.get("retrieved", [])],
        "agents_invoked": result.get("agents_invoked", []),
        "orchestration_route": result.get("orchestration_route", "chat"),
        "routing_reason": result.get("plan", {}).get("reason", ""),
        "memory_error": result.get("memory_error"),
    }
