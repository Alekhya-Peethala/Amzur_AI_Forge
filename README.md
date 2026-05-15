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
