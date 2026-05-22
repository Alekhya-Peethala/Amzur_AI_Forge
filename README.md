# Amzur AI Chat

A conversational AI chatbot with authentication and persistent chat history. Messages are stored in Supabase PostgreSQL so conversations survive across sessions.

## Architecture

```
┌────────────┐       ┌────────────────────┐       ┌───────────────┐
│  React UI  │──────▶│  FastAPI Backend    │──────▶│ LiteLLM Proxy │──▶ Gemini
│  (Vite)    │◀──SSE─│  LangChain + Auth   │◀──────│ litellm.amzur │
└────────────┘       │  SQLAlchemy (async) │       └───────────────┘
                     └─────────┬──────────┘
                               │
                     ┌─────────▼──────────┐
                     │  Supabase Postgres  │
                     │  (users, messages)  │
                     └────────────────────┘
```

### How Existing Code Was Enhanced (Not Replaced)

1. **Config** (`config.py`): Added `DATABASE_URL`, `SECRET_KEY`, `JWT_EXPIRE_MINUTES`, `ALLOWED_DOMAINS` fields. Existing LiteLLM settings untouched.
2. **AI Layer** (`ai/llm.py`, `ai/chains/chat.py`): No changes. Chain and LLM singleton preserved exactly.
3. **Chat Service** (`services/chat.py`): Extended with `save_message`, `get_user_messages`, `get_user_threads`. LLM functions now accept `user_email` parameter for cost tracking.
4. **Chat Router** (`api/chat.py`): Added `Depends(get_current_user)` and `Depends(get_db)` to all routes. Messages are saved before/after LLM call.
5. **Frontend** (`App.jsx`): Added auth check, login page, sidebar with thread history. Core `streamMessage` flow preserved — only parameters updated.

## Project Structure

```
AI_ChatBot/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + lifespan (auto-creates tables)
│   │   ├── config.py            # Settings from .env
│   │   ├── database.py          # Async SQLAlchemy session factory
│   │   ├── models.py            # User + Message ORM models
│   │   ├── init_db.py           # Manual DB init script
│   │   ├── api/
│   │   │   ├── auth.py          # Register, login, logout, /me
│   │   │   └── chat.py          # Chat + stream + threads (auth-protected)
│   │   ├── services/
│   │   │   ├── auth.py          # Auth logic, JWT, password hashing
│   │   │   └── chat.py          # Chat + persistence business logic
│   │   ├── schemas/
│   │   │   ├── auth.py          # Auth request/response models
│   │   │   └── chat.py          # Chat request/response models
│   │   └── ai/
│   │       ├── llm.py           # LiteLLM client singleton
│   │       ├── chains/chat.py   # LCEL chat chain
│   │       └── prompts/chat.txt # System prompt
│   ├── requirements.txt
│   ├── .env
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── App.jsx              # Auth + chat + sidebar
    │   ├── pages/Login.jsx      # Login/register form
    │   ├── lib/api.js           # API client (auth + chat + streaming)
    │   └── components/chat/     # ChatMessage, InputBar
    ├── package.json
    └── vite.config.js
```

## Setup

### Prerequisites

- Python 3.11+
- Node.js 18+
- Access to `litellm.amzur.com` (Amzur VPN required)
- Supabase project (or any PostgreSQL)

### Backend

```bash
cd AI_ChatBot/backend

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your credentials

# Run the server (tables auto-created on startup)
python -m uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd AI_ChatBot/frontend

# Install dependencies
npm install

# Start dev server (proxies /api to localhost:8000)
npm run dev
```

Open http://localhost:5173 in your browser.

## Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `LITELLM_PROXY_URL` | Amzur LiteLLM proxy URL | Yes |
| `LITELLM_API_KEY` | API key for the LiteLLM proxy | Yes |
| `LLM_MODEL` | Model identifier (default: `gemini/gemini-2.5-flash`) | No |
| `DATABASE_URL` | PostgreSQL connection string (Supabase) | Yes |
| `SECRET_KEY` | JWT signing secret | Yes |
| `JWT_EXPIRE_MINUTES` | Token expiry (default: 480) | No |
| `ALLOWED_DOMAINS` | Comma-separated email domains allowed to register | No |
| `APP_NAME` | Application name for tracking | No |
| `ENVIRONMENT` | Environment label | No |

## Auth + Chat Persistence Behavior

1. **Registration/Login**: Only `@amzur.com` and `@stackyon.com` email domains are accepted.
2. **JWT in httpOnly cookie**: Token is set as a secure httpOnly cookie — never exposed to JavaScript.
3. **Chat persistence**: Every user message and LLM response is saved to the `messages` table with a `thread_id`.
4. **Thread history**: On login, all past conversation threads are loaded in the sidebar. Clicking a thread restores its messages.
5. **User isolation**: Each user can only see and load their own messages (enforced by `user_id` filter in all queries).
6. **New chat**: Creates a new `thread_id` (UUID). Subsequent messages in the same conversation share that thread.

## Features

- Streaming responses (token-by-token via SSE, JSON-encoded)
- Markdown rendering in assistant messages
- Persistent chat history in PostgreSQL
- Thread-based conversations with sidebar navigation
- Domain-restricted authentication (Amzur/Stackyon employees only)
- JWT in httpOnly cookie (XSS-safe)
- Dark mode support via Tailwind `dark:` variants

## Conversation Memory (Last 5 Exchanges)

Each assistant response is generated with context from the **last 5 user-assistant exchanges** (10 messages) in the same thread. This gives the model short-term conversational memory without loading unbounded history.

### How it works

1. When a message arrives, the backend saves it to the DB, then fetches the most recent 10 messages from that thread (filtered by `user_id` and `thread_id`).
2. These messages are converted to LangChain `HumanMessage`/`AIMessage` objects and injected into the prompt's `history` placeholder.
3. The model sees: **system prompt → last 5 exchanges → current user message**.
4. If fewer than 5 exchanges exist (new thread), all available history is used.

### Guardrails

- **User isolation**: The DB query filters by both `user_id` and `thread_id` — no cross-user or cross-thread leakage.
- **Token control**: History is bounded to exactly 10 messages regardless of thread length.
- **Server-side only**: Memory is fetched from the database on every request (per AD-05). The frontend does not send history.

### Code areas updated

| File | Change |
|------|--------|
| `backend/app/services/chat.py` | Added `fetch_thread_memory()`, updated `get_chat_response()` and `stream_chat_response()` to fetch history from DB instead of accepting client-sent history |
| `backend/app/api/chat.py` | Passes `db`, `user_id`, `thread_id` to service functions instead of `request.history` |
| `frontend/src/lib/api.js` | Removed `history` parameter from `sendMessage()` and `streamMessage()` |
| `frontend/src/App.jsx` | Removed client-side history construction from `handleSend()` |
| `backend/tests/test_memory.py` | Unit and integration tests for the memory feature |

## Research Digest Agent (Project 10)

An AI agent powered by **LangGraph** that autonomously searches arXiv, evaluates evidence sufficiency, and streams a structured research digest to the browser in real time.

### LangGraph Workflow

```
┌──────────────────┐
│ Generate Queries  │
└────────┬─────────┘
         ▼
┌──────────────────┐
│   Search arXiv   │◀────────────────┐
└────────┬─────────┘                 │
         ▼                           │
┌──────────────────┐                 │
│   Rank Papers    │                 │
└────────┬─────────┘                 │
         ▼                           │
┌──────────────────┐    INSUFFICIENT │
│ Evaluate Evidence│────────────────▶│ Refine Queries │
└────────┬─────────┘                 └────────────────┘
         │ SUFFICIENT
         ▼
┌──────────────────┐
│ Generate Digest  │
└──────────────────┘
```

- **Conditional branching**: If evidence is insufficient, the agent refines queries and loops back to search.
- **Loop cap**: Maximum 3 iterations (configurable via `RESEARCH_MAX_ITERATIONS`).
- **Streaming**: Status updates and digest content stream to the frontend via SSE.

### New Dependencies

- `langgraph` — Agent orchestration (graph, state, conditional edges)
- `arxiv` — Python client for the arXiv API

### New Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `RESEARCH_MAX_ITERATIONS` | `3` | Max search-refine loop iterations |
| `RESEARCH_TIMEOUT_SECONDS` | `300` | Overall workflow timeout (5 min) |
| `RESEARCH_MAX_PAPERS_PER_QUERY` | `20` | Max papers per arXiv query |
| `RESEARCH_RATE_LIMIT_PER_HOUR` | `5` | Max research requests per user per hour |

### How to Use

1. Click the **Research** button in the sidebar.
2. Enter a research topic (e.g., "Recent advances in GLP-1 agonists for obesity").
3. Click **Research** — the agent will stream progress updates as it:
   - Generates targeted arXiv search queries
   - Searches and deduplicates papers
   - Ranks papers by relevance
   - Evaluates evidence sufficiency (may refine & re-search)
   - Generates a structured digest
4. The final digest includes: Executive Summary, Key Themes, Paper Summaries with arXiv links, Research Gaps, and References.
5. Use **Copy** or **Download .md** to save the digest.
6. Past digests are saved and accessible via the **History** button.

### Limitations

- Searches arXiv only (not Semantic Scholar, PubMed, etc.)
- Rate-limited to prevent API abuse (default: 5/hour)
- Loop cap of 3 iterations to prevent runaway searches
- Overall timeout of 5 minutes
- arXiv API rate limits may slow searches (3-second delay between requests)

### Files Added/Changed

| File | Change |
|------|--------|
| `backend/app/config.py` | Added `RESEARCH_*` settings |
| `backend/app/models.py` | Added `ResearchDigest` model |
| `backend/app/schemas/research.py` | New — request/response schemas |
| `backend/app/services/arxiv_search.py` | New — arXiv search tool |
| `backend/app/services/research_agent.py` | New — LangGraph agent (nodes, edges, state) |
| `backend/app/services/research.py` | New — persistence + rate limiting service |
| `backend/app/api/research.py` | New — streaming + non-streaming + history endpoints |
| `backend/app/ai/prompts/research_*.txt` | New — 5 prompt templates |
| `backend/app/main.py` | Registered research router |
| `backend/requirements.txt` | Added `langgraph`, `arxiv` |
| `frontend/src/lib/api.js` | Added `streamResearch()`, `getResearchHistory()`, `getResearchDigest()` |
| `frontend/src/components/research/ResearchModal.jsx` | New — full research UI |
| `frontend/src/App.jsx` | Added Research sidebar button + modal |
| `frontend/tailwind.config.js` | Added `@tailwindcss/typography` plugin |
| `backend/tests/test_research.py` | New — unit + API tests |

## Tic Tac Toe Game Agent (Project 11)

An AI-powered Tic Tac Toe game where the user plays as X against a Gemini-powered agent playing as O.

### How the AI Agent Works

1. **Primary strategy**: The board state and available moves are sent to Gemini via LiteLLM. The LLM picks the optimal move.
2. **Fallback 1**: If the LLM returns an invalid or unparseable move, it retries once with the same prompt.
3. **Fallback 2**: If both LLM attempts fail, a local **minimax algorithm** computes the optimal move.
4. **Fallback 3**: If all else fails, a random valid cell is selected.
5. The game never breaks — the agent always makes a legal move.

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/tictactoe/new` | Start a new game |
| `POST` | `/api/tictactoe/move` | Submit user move (row, col); agent responds |
| `GET` | `/api/tictactoe/state/{game_id}` | Get current game state |
| `GET` | `/api/tictactoe/history` | Get user's past game results |

All endpoints require authentication.

### How to Play

1. Click the **Tic Tac Toe** button (orange) in the sidebar.
2. Click any empty cell to place your X.
3. The AI agent responds with O after a brief delay.
4. Winning lines are highlighted in green when the game ends.
5. Click **New Game** to restart.
6. Click **History** to view past game results.

### Files Added/Changed

| File | Change |
|------|--------|
| `backend/app/models.py` | Added `TicTacToeGame` model |
| `backend/app/schemas/tictactoe.py` | New — request/response schemas |
| `backend/app/services/tictactoe.py` | New — game logic, minimax, LLM agent |
| `backend/app/api/tictactoe.py` | New — game API endpoints |
| `backend/app/ai/prompts/tictactoe_move.txt` | New — LLM move prompt |
| `backend/app/main.py` | Registered tictactoe router |
| `frontend/src/lib/api.js` | Added `newTicTacToeGame()`, `makeTicTacToeMove()`, `getTicTacToeHistory()` |
| `frontend/src/components/tictactoe/TicTacToeModal.jsx` | New — game UI |
| `frontend/src/App.jsx` | Added Tic Tac Toe sidebar button + modal |
| `backend/tests/test_tictactoe.py` | New — unit + API + end-to-end tests |

## MCP Research Digest Agent (Project 12)

A parallel implementation of the Research Digest Agent (Project 10) that searches arXiv via the **Model Context Protocol (MCP)** instead of direct Python function calls. Both agents coexist — Project 10 uses tool-based search, Project 12 uses MCP-based search.

### Architecture

```
┌─────────────────────┐         stdio          ┌─────────────────────┐
│  LangGraph Agent    │◀───── MCP Protocol ────▶│  MCP arXiv Server   │
│  (research_mcp_     │                         │  (arxiv_server.py)  │
│   agent.py)         │                         │  Wraps arxiv pkg    │
└─────────┬───────────┘                         └─────────────────────┘
          │
          │  Same LLM prompts & workflow as Project 10
          ▼
┌─────────────────────┐
│  Gemini via LiteLLM │
└─────────────────────┘
```

### MCP Server

A custom MCP server at `mcp_servers/arxiv_server.py` wraps the `arxiv` Python package and exposes two tools:
- **`search_arxiv(query, max_results)`** — Search arXiv for papers matching a query.
- **`get_paper_details(arxiv_id)`** — Fetch full metadata for a specific paper.

The server runs as a subprocess via stdio transport.

### MCP Client

`app/services/mcp_client.py` provides `MCPArxivClient`, an async context manager that:
- Spawns the MCP server process
- Connects via stdio transport
- Discovers available tools
- Calls tools and parses JSON responses
- Cleanly shuts down the server on exit

### LangGraph Workflow

Identical to Project 10 (generate queries → search → rank → evaluate → digest), but the search node calls arXiv via the MCP client instead of a direct Python function. Same prompts, same state schema, same conditional branching.

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/research-mcp/stream` | SSE streaming research (MCP) |
| `POST` | `/api/research-mcp` | Non-streaming research (MCP) |
| `GET` | `/api/research-mcp/history` | MCP research history |
| `GET` | `/api/research-mcp/{digest_id}` | Get specific MCP digest |

All endpoints require authentication. Separate from Project 10's `/api/research/*` endpoints.

### Persistence

Reuses the `research_digests` table with a new `source` column:
- `source='tool'` — digests from Project 10 (default)
- `source='mcp'` — digests from Project 12

MCP history only shows MCP-sourced digests.

### New Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MCP_ARXIV_TRANSPORT` | `stdio` | MCP transport type |
| `MCP_ARXIV_COMMAND` | `python` | Command to start MCP server |
| `MCP_ARXIV_ARGS` | `["-m", "mcp_servers.arxiv_server"]` | Args for MCP server command |
| `MCP_ARXIV_HOST` | `localhost` | Host for SSE transport |
| `MCP_ARXIV_PORT` | `8100` | Port for SSE transport |

### How to Use

1. Click the **Research (MCP)** button (cyan) in the sidebar.
2. Enter a research topic — same as Project 10.
3. The MCP badge distinguishes it from the tool-based agent.
4. The agent streams progress as it searches arXiv via MCP.
5. Use **Copy** or **Download .md** to save.
6. History shows only MCP-sourced digests.

### Files Added/Changed

| File | Change |
|------|--------|
| `backend/mcp_servers/__init__.py` | New — MCP servers package |
| `backend/mcp_servers/arxiv_server.py` | New — MCP server wrapping arxiv |
| `backend/app/services/mcp_client.py` | New — MCP client (async context manager) |
| `backend/app/services/research_mcp_agent.py` | New — LangGraph agent with MCP tools |
| `backend/app/services/research_mcp.py` | New — MCP persistence + rate limiting |
| `backend/app/schemas/research_mcp.py` | New — MCP request/response schemas |
| `backend/app/api/research_mcp.py` | New — MCP research API router |
| `backend/app/config.py` | Added `MCP_ARXIV_*` settings |
| `backend/app/models.py` | Added `source` column to `ResearchDigest` |
| `backend/app/main.py` | Registered `research_mcp_router`, added source migration |
| `backend/requirements.txt` | Added `mcp>=1.0.0` |
| `frontend/src/lib/api.js` | Added `streamResearchMCP()`, `getResearchMCPHistory()`, `getResearchMCPDigest()` |
| `frontend/src/components/research/ResearchMCPModal.jsx` | New — MCP research UI with MCP badge |
| `frontend/src/App.jsx` | Added Research (MCP) sidebar button + modal |
| `backend/tests/test_research_mcp.py` | New — 41 tests (server, client, agent, API, schemas) |

## n8n Sidecar Automation — Support Tickets (Project 13)

Integrates **n8n workflow automation** as a sidecar to handle support ticket creation. The chatbot acts as a front-end intake for IT support tickets that are processed, classified, and triaged by an n8n workflow.

### Architecture

```
┌────────────┐       ┌───────────────────┐       ┌────────────────────┐
│  React UI  │──────▶│  FastAPI Backend   │──────▶│  n8n Webhook       │
│  Tickets   │◀──────│  /api/tickets/*    │◀──────│  (AI classify +   │
│  Modal     │       └────────┬──────────┘       │   Supabase insert  │
└────────────┘               │                   │   + Email notify)  │
                     ┌────────▼──────────┐       └────────────────────┘
                     │  Supabase Postgres │
                     │  tickets table     │
                     │  (read-only from   │
                     │   FastAPI side)    │
                     └───────────────────┘
```

### How It Works

1. User opens the **Support Tickets** modal and describes their issue.
2. FastAPI validates the request, checks rate limits, enriches with user email, and forwards to n8n.
3. The n8n workflow uses AI to classify the ticket (category, priority, assigned team), inserts it into the `tickets` table, and optionally sends an email notification.
4. n8n returns the classification result back to FastAPI, which displays it to the user.
5. Users can view their ticket history via the **My Tickets** tab (reads directly from Supabase).

### Data Flow

- **Ticket writes** → Only through n8n webhook (not directly from FastAPI)
- **Ticket reads** → Directly from Supabase via async SQLAlchemy (same DB connection)
- **Security** → User email injected server-side, JWT never sent to n8n, user isolation enforced on reads

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/tickets/create` | Create ticket via n8n automation |
| `GET` | `/api/tickets` | List authenticated user's tickets |
| `GET` | `/api/tickets/{ticket_id}` | Get single ticket details |

All endpoints require authentication. Rate-limited to 10 tickets per hour per user.

### New Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `N8N_WEBHOOK_URL` | (required) | n8n webhook URL for ticket triage |
| `N8N_API_KEY` | (required) | API key sent in `x-n8n-api-key` header |
| `N8N_TIMEOUT_SECONDS` | `30` | Timeout for n8n webhook calls |
| `TICKET_RATE_LIMIT_PER_HOUR` | `10` | Max tickets per user per hour |

### How to Use

1. Click the **Support Tickets** button (rose/pink) in the sidebar.
2. In the **Create Ticket** tab, describe your issue (min 10 characters).
3. Click **Submit Ticket** — the n8n workflow classifies and triages it.
4. See the result: ticket ID, category, priority, assigned team.
5. Switch to **My Tickets** tab to see all your past tickets with status badges.

### Files Added/Changed

| File | Change |
|------|--------|
| `backend/app/config.py` | Added `N8N_WEBHOOK_URL`, `N8N_API_KEY`, `N8N_TIMEOUT_SECONDS`, `TICKET_RATE_LIMIT_PER_HOUR` |
| `backend/app/schemas/tickets.py` | New — ticket request/response Pydantic models |
| `backend/app/services/tickets.py` | New — n8n webhook forwarding + Supabase ticket reads |
| `backend/app/api/tickets.py` | New — ticket API router with rate limiting |
| `backend/app/main.py` | Registered `tickets_router` |
| `backend/.env` | Added `N8N_WEBHOOK_URL`, `N8N_API_KEY`, `N8N_TIMEOUT_SECONDS`, `TICKET_RATE_LIMIT_PER_HOUR` |
| `frontend/src/lib/api.js` | Added `createTicket()`, `getTickets()`, `getTicket()` |
| `frontend/src/components/tickets/TicketsModal.jsx` | New — ticket creation form + ticket list UI |
| `frontend/src/App.jsx` | Added Support Tickets sidebar button + modal |
| `backend/tests/test_tickets.py` | New — 25 tests (service, schemas, API endpoints) |
