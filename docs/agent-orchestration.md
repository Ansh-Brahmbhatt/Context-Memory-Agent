# Multi-agent orchestration

The chat request now runs through a supervisor-led LangGraph workflow. The existing
SQLAlchemy memory model and memory service remain the persistence layer; agents do
not create separate databases or write directly to unrelated storage.

## Agents

- **Supervisor**: classifies the latest message and decides which specialist agents
  should run. When an LLM provider is configured, it requests a constrained JSON
  routing plan. If the provider is unavailable or the output is invalid, deterministic
  routing rules are used.
- **Retrieval**: retrieves relevant active memories and the recent conversation
  history, always scoped to the current browser-session owner and conversation.
- **Memory manager**: extracts durable information and delegates deduplication,
  embeddings and persistence to the existing `memory_service` functions. It is only
  invoked when the supervisor decides that the message may contain durable information.
- **Memory librarian**: lists active memories or finds possible matches for an
  explicit forget request. It is read-only. A forget request does not silently archive
  data; the user reviews and archives the matching item in the memory panel.
- **Conversation**: creates the final reply using retrieved context, recent history,
  and any memory-management result.

## Routing

```mermaid
flowchart TD
    A[Chat request] --> B[Supervisor]
    B -->|Context needed| C[Retrieval agent]
    B -->|Explicit memory write| E[Memory manager]
    B -->|List or forget request| D[Memory librarian]
    B -->|Direct response| F[Conversation agent]
    C -->|Durable fact detected| E
    C -->|No memory update needed| F
    E --> F
    D --> F
    F --> G[FastAPI response]
```

A normal chat request uses retrieval and response generation. The memory manager is
conditional, rather than running on every message. Memory-library requests bypass
normal retrieval. The librarian can list memories and identify archive candidates,
but archival remains an explicit user action in the UI.

## Observability

`POST /api/chat` keeps its existing response fields and adds the following fields to
`stats`:

- `agents_invoked`: ordered list of agents that ran for this request.
- `orchestration_route`: `chat` or `memory_admin`.
- `routing_reason`: short explanation returned by the supervisor.
- `memory_error`: the exception class if a memory update failed without stopping
  response generation; otherwise `null`.

## Operational notes

The supervisor adds a model call when an LLM provider is configured. This is the cost
of model-driven delegation. When no provider is configured, the application uses
simple deterministic routing and preserves its explicit “Remember that …” local
fallback. The memory-admin path intentionally does not perform destructive actions
from an unconfirmed natural-language request.
