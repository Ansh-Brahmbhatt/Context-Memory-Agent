# Context Memory Agent

A context-aware AI assistant that extracts durable facts from conversations, stores them as long-term memories, retrieves relevant context for each new request, and exposes memory operations through MCP tools.

## What it demonstrates

- **Memory extraction:** identifies stable preferences, profile facts, goals, work, education, and project context from a user's latest message.
- **Memory retrieval:** ranks active memories using OpenAI embeddings (`text-embedding-3-small`), lexical fallback, importance, and recency weighting.
- **Memory lifecycle:** deduplicates similar memories, updates replaced facts, and lets users edit or archive memories.
- **Multi-agent orchestration:** uses a LangGraph supervisor to conditionally delegate to retrieval, memory management, memory administration, and conversation specialists.
- **MCP integration:** exposes `search_memories`, `list_memories`, `save_memory`, and `archive_memory` to external MCP-compatible agents.
- **Web application:** a responsive chat interface with a visible memory library and session-level data controls.
- **Deployment:** Docker Compose for local development and a Render Blueprint for hosted deployment.

## Architecture

```mermaid
flowchart TD
    A[Browser chat UI] --> B[FastAPI]
    B --> C[Supervisor agent]
    C -->|Context needed| D[Retrieval agent]
    C -->|Explicit memory write| F[Memory manager]
    C -->|Memory library request| E[Memory librarian]
    D -->|Durable information detected| F[Memory manager]
    D -->|No update needed| G[Conversation agent]
    F --> G
    E --> G
    D <--> H[(SQLite / PostgreSQL)]
    F <--> H
    E --> H
    G --> I[FastAPI response]
    J[MCP client] <--> K[MCP server]
    K <--> H
```

The supervisor chooses a conditional path for each request. Ordinary chat delegates to retrieval and response generation; explicit remember instructions can route directly to the memory manager, while other memory writes are conditional on supervisor classification. Memory-library requests go to a read-only librarian agent. Explicit forget requests produce candidate matches but do not silently archive data; the user confirms by using the archive control in the memory panel. See [the orchestration design](docs/agent-orchestration.md).

The application stores embeddings as JSON vectors in the configured SQL database and ranks them in the application process. Retrieval combines semantic similarity, lexical fallback, importance, and a 90-day exponential recency signal. For very large memory collections, replace this retrieval layer with pgvector or a dedicated vector database and add offline evaluation.

## Requirements

- Python 3.11 or newer
- An OpenAI API key for full LLM responses and semantic embeddings
- Docker and Docker Compose (optional, for the containerised setup)

## Run locally with Python

```bash
git clone https://github.com/YOUR_USERNAME/context-memory-agent.git
cd context-memory-agent
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
cp .env.example .env
```

Add your key to `.env`:

```dotenv
OPENAI_API_KEY=your_openai_api_key
```

Then start the application:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. API documentation is available at <http://127.0.0.1:8000/docs>.

Without an API key the app runs in a limited demo mode: the UI and manual memory controls work, and explicit "Remember that ..." messages can be saved using the local fallback. Full LLM responses and embeddings require the key.

## Run with Docker Compose

```bash
cp .env.example .env
# Add OPENAI_API_KEY to .env
docker compose up --build -d
```

Open <http://localhost:8000>. PostgreSQL is exposed locally on `localhost:5433`; the application connects to the database over the Compose network. Stop the stack with `docker compose down`. Add `-v` only when you intentionally want to delete the database volume.

## Deploy on Render

1. Push this project to a GitHub repository.
2. In Render, choose **New → Blueprint** and connect the repository.
3. Review the services defined in `render.yaml` (one web service and one managed PostgreSQL database).
4. Add `OPENAI_API_KEY` as a secret environment variable when Render prompts for it. Never commit the key or put it in frontend JavaScript.
5. Set `APP_ACCESS_PASSWORD` to a strong passphrase and share that passphrase only with intended demo users. This protects your shared OpenAI API budget.
6. Deploy. Render builds the Docker image, starts the FastAPI service, and checks `/health`.
6. Open the generated `onrender.com` URL and test the chat and memory controls.

The `starter` web service and `basic-256mb` database in the Blueprint are paid Render resources. The Blueprint places them in Frankfurt. Review the current Render pricing before deploying. Render's deployment process and Docker support are documented at <https://render.com/docs/docker> and <https://render.com/docs/your-first-deploy>.

## OpenAI configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | empty | Server-side API key |
| `APP_ACCESS_PASSWORD` | empty | Optional shared passphrase for a hosted demo; visitors enter it in the UI |
| `OPENAI_MODEL` | `gpt-6.2-sol` | Model used for memory extraction and responses |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model for semantic retrieval |
| `DATABASE_URL` | local SQLite | PostgreSQL or SQLite connection URL |
| `COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `MAX_HISTORY_MESSAGES` | `12` | Recent messages included in the agent context |
| `MAX_MEMORIES_PER_SESSION` | `500` | Active memory limit per browser session |

Model names can be changed without editing source code. The app uses the OpenAI Responses API for text generation and the Embeddings API for vector representations.

## MCP server

The standalone MCP server runs over stdio and shares the same database schema:

```bash
python -m app.mcp_server
```

Example MCP client configuration (adjust the absolute path and environment for your machine):

```json
{
  "mcpServers": {
    "context-memory-agent": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/absolute/path/to/context-memory-agent",
      "env": {
        "OPENAI_API_KEY": "${OPENAI_API_KEY}",
        "MCP_OWNER_ID": "local-mcp-user"
      }
    }
  }
}
```

The stdio MCP server is intended for a trusted local MCP client. Do not expose it directly to the public internet. The web application and standalone MCP server use separate session namespaces by default; set a shared `MCP_OWNER_ID` only when you intentionally want the MCP process to access a specific namespace and have configured the same identity in your client workflow.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/api/status` | OpenAI configuration status |
| `GET` | `/api/conversations` | List this browser session's conversations |
| `POST` | `/api/conversations` | Create a conversation |
| `GET` | `/api/conversations/{id}/messages` | Read a conversation |
| `POST` | `/api/chat` | Send a message through the agent graph |
| `GET` | `/api/memories` | List active memories |
| `POST` | `/api/memories` | Save a memory manually |
| `PATCH` | `/api/memories/{id}` | Edit a memory |
| `POST` | `/api/memories/{id}/archive` | Archive a memory |
| `DELETE` | `/api/data` | Delete this browser session's messages, conversations, and memories |

## Privacy and security notes

- The OpenAI API key is read only by the backend and is never sent to the browser.
- Set `APP_ACCESS_PASSWORD` on a public demo: it protects API routes with a shared passphrase and keeps the passphrase in browser session storage for the current tab.
- Anonymous browser sessions are separated by an HTTP-only session cookie; all database queries are scoped to that session ID.
- This is a portfolio/demo application, not a hardened multi-tenant production service. Before inviting unrestricted public traffic, add user authentication, request rate limiting, abuse monitoring, per-user usage quotas, and a documented retention policy. The deployed server's OpenAI key is shared by requests to the demo, so protect the URL or add access controls if cost exposure is a concern.
- Do not enter passwords, API keys, financial account credentials, or other secrets as memories. Data is stored in the configured database until deleted.
- Deleting browser cookies creates a new anonymous session; it does not delete the old session's database rows. Use the in-app delete control while the session cookie is still present.

## Tests

```bash
pytest -q
```

## Project structure

```text
context-memory-agent/
├── app/
│   ├── agents/         # Supervisor and specialist agent implementations
│   ├── services/       # LLM, memory and LangGraph orchestration services
│   ├── static/         # Web UI
│   ├── db.py            # SQLAlchemy engine and sessions
│   ├── main.py          # FastAPI routes
│   ├── mcp_server.py    # Standalone MCP tools
│   └── models.py        # Conversation, Message, Memory
├── tests/              # Unit tests for memory and supervisor routing
├── docs/               # Architecture and orchestration notes
├── .github/workflows/  # CI
├── Dockerfile
├── docker-compose.yml
├── render.yaml
├── requirements.txt
└── README.md
```

## Roadmap

- Add authentication and per-user access controls.
- Add structured memory confidence and provenance review.
- Add memory quality evaluation (precision, recall@k, update accuracy, stale-memory rate).
- Move vector search to pgvector for larger datasets.
- Add streaming responses and conversation export.

## License

MIT. See [LICENSE](LICENSE).
