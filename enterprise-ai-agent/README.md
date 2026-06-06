# Enterprise AI Agent

A production-grade multi-agent AI system that understands GitHub repositories, answers engineering questions, detects bugs, reviews PRs, and integrates with Jira and Slack.

---

## What It Does

- **Repo Ingestion** — Clones and indexes a GitHub repo using AST-based chunking (Tree-sitter + Python `ast`), not naive text splitting
- **Q&A with Memory** — Multi-turn RAG pipeline over the codebase with streaming SSE responses and Redis-backed conversation history
- **Dependency + Call Graph** — Builds import and function-call graphs with NetworkX; queryable via API
- **Bug Detection** — Static analysis (secrets, bare excepts, dead code, circular deps) + AI-powered analysis via Claude
- **PR Review Agent** — Listens to GitHub webhooks, fetches diffs, and posts inline review comments automatically
- **Jira Integration** — One-call ticket creation from any bug finding
- **Slack Integration** — Summarizes threads into decisions, action items, and owners
- **Observability** — Every Claude call traced in Langfuse (token usage, latency, cost)

---

## Architecture

```
User / GitHub Webhook
        │
        ▼
   FastAPI Backend
        │
        ├──► Ingestion Pipeline
        │         ├── GitHub API (PyGithub)
        │         ├── AST Parser (Tree-sitter + ast)
        │         ├── Semantic Chunker (function/class/module)
        │         ├── Embedder (OpenAI text-embedding-3-small)
        │         └── Supabase Vector Store
        │
        ├──► Query Pipeline
        │         ├── Semantic Retrieval (pgvector)
        │         ├── Graph-Aware Expansion (NetworkX)
        │         ├── Conversation Memory (Redis)
        │         └── Streaming Response via SSE (Claude)
        │
        ├──► Analysis Pipeline (RQ background jobs)
        │         ├── Secret Scanner
        │         ├── Static Bug Detector
        │         ├── AI Bug Analyzer (Claude)
        │         └── Call Graph Builder
        │
        ├──► Integrations
        │         ├── PR Reviewer (GitHub Webhooks)
        │         ├── Jira Ticket Agent
        │         └── Slack Summarizer
        │
        └──► Observability (Langfuse)
                  ├── Token usage per call
                  ├── Latency tracking
                  └── Error rate
        │
        ▼
   Streamlit UI (Phase 1)
```

---

## Stack

| Layer | Tool |
|---|---|
| Language | Python 3.12 |
| AI | Claude API (`claude-sonnet-4-6`) |
| Embeddings | OpenAI `text-embedding-3-small` |
| Vector DB | Supabase (pgvector) |
| AST Parsing | Tree-sitter + Python `ast` module |
| Graph Analysis | NetworkX |
| Task Queue | RQ (Redis Queue) |
| Caching | Redis |
| Observability | Langfuse |
| API Backend | FastAPI |
| Web UI | Streamlit |
| GitHub Integration | PyGithub + Webhooks |

---

## Running Locally

### Prerequisites

- Python 3.12+
- Redis running locally (`redis-server`) or an Upstash URL
- Supabase project with the vector schema applied (see `scripts/setup_supabase.sql`)

### 1. Clone and set up environment

```bash
git clone <your-repo-url>
cd enterprise-ai-agent
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

```env
# Required
GITHUB_TOKEN=ghp_...
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_SERVICE_ROLE_KEY=eyJ...
REDIS_URL=redis://localhost:6379/0

# Optional — enables PR review via webhooks
GITHUB_WEBHOOK_SECRET=your_secret

# Optional — enables full observability dashboard
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

### 3. Apply Supabase schema

Run `scripts/setup_supabase.sql` in your Supabase SQL editor. This creates the `code_chunks` and `file_metadata` tables with the `pgvector` extension and the `match_code_chunks` RPC function.

### 4. Start the FastAPI backend

```bash
uvicorn app.main:app --reload --port 8000
```

API docs available at `http://localhost:8000/docs`.

### 5. Start the RQ worker (for background scan jobs)

In a separate terminal:

```bash
rq worker --with-scheduler
```

### 6. Start the Streamlit UI

In a separate terminal:

```bash
streamlit run ui/streamlit_app.py
```

UI available at `http://localhost:8501`.

---

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/ingest/` | Index a GitHub repo |
| `POST` | `/query/stream` | SSE-streamed Q&A over a repo |
| `GET` | `/graph/{repo}` | Dependency + call graph |
| `POST` | `/scan/` | Enqueue a full bug scan (returns job ID) |
| `GET` | `/scan/{job_id}` | Poll scan results |
| `POST` | `/webhook/github` | GitHub PR webhook receiver |
| `POST` | `/integrations/jira/create-ticket` | Create Jira ticket from a bug finding |
| `POST` | `/integrations/slack/summarize` | Summarize a Slack thread |
| `GET` | `/health` | Health check |

### Example: ingest a repo

```bash
curl -X POST http://localhost:8000/ingest/ \
  -H "Content-Type: application/json" \
  -d '{"repo_url": "https://github.com/tiangolo/fastapi", "force_reingest": false}'
```

### Example: ask a question

```bash
curl -X POST http://localhost:8000/query/stream \
  -H "Content-Type: application/json" \
  -d '{
    "repo_full_name": "tiangolo/fastapi",
    "query": "how is dependency injection implemented?",
    "session_id": "my-session-1"
  }'
```

---

## Running Tests

```bash
pytest tests/ -v
```

All tests run offline — no real API keys or network calls required (external services are mocked).

### Test Results (last run: 2026-06-06)

```
43 passed, 0 failed, 38 warnings
```

| Test Module | Tests | Status |
|---|---|---|
| `test_ast_parser.py` | 11 | ✅ All passed |
| `test_chunker.py` | 10 | ✅ All passed |
| `test_embedder.py` | 6 | ✅ All passed |
| `test_retrieval.py` | 8 | ✅ All passed |
| `test_secret_scanner.py` | 8 | ✅ All passed |

**What's tested:**

- AST parsing for Python functions, classes, imports, boundaries, docstrings, error handling
- Tree-sitter JS/TS parsing availability
- Semantic chunker: function/class/method/module chunk generation, deterministic IDs, context headers, token truncation
- Embedder: OpenAI API call batching, Redis caching (hit/miss), query embedding
- Retrieval: semantic search, graph-aware expansion, chunk deduplication
- Secret scanner: API key detection, env-var false-positive suppression, severity, line numbers

**Warnings (non-blocking):**

- `pytest-asyncio`: default fixture loop scope unset — set `asyncio_default_fixture_loop_scope = function` in `pytest.ini` to silence
- NetworkX `node_link_data`/`node_link_graph`: default `edges` key changes in v3.6 — set `edges="links"` explicitly to silence

---

## Project Structure

```
enterprise-ai-agent/
├── app/
│   ├── main.py               # FastAPI app, router registration
│   ├── config.py             # Pydantic settings (reads from .env)
│   ├── dependencies.py       # Cached dependency injection (lru_cache singletons)
│   ├── ingestion/
│   │   ├── pipeline.py       # End-to-end ingestion orchestrator
│   │   ├── github_client.py  # PyGithub wrapper
│   │   ├── ast_parser.py     # Python ast + Tree-sitter multi-language parser
│   │   ├── chunker.py        # Function/class/module semantic chunker
│   │   ├── embedder.py       # OpenAI embeddings with Redis cache
│   │   ├── graph_builder.py  # Import graph (NetworkX)
│   │   └── file_metadata.py  # Per-file metadata extraction
│   ├── retrieval/
│   │   ├── semantic_search.py  # pgvector similarity search
│   │   └── graph_search.py     # Graph-aware context expansion
│   ├── agent/
│   │   ├── claude_client.py    # Anthropic streaming + completion client
│   │   ├── rag_pipeline.py     # Retrieval → context → Claude → stream
│   │   ├── memory.py           # Redis-backed conversation history
│   │   └── prompt_builder.py   # System prompt + source references
│   ├── analysis/
│   │   ├── bug_detector.py     # Static + AI bug detection pipeline
│   │   ├── secret_scanner.py   # Hardcoded secret detection
│   │   └── call_graph.py       # Function call graph builder
│   ├── integrations/
│   │   ├── pr_reviewer.py      # GitHub PR diff review agent
│   │   ├── jira_client.py      # Jira Cloud REST API + ticket drafter
│   │   └── slack_client.py     # Slack thread fetcher + summarizer
│   ├── jobs/
│   │   ├── worker.py           # RQ queue setup
│   │   └── scan_job.py         # Background scan job (async → sync bridge)
│   ├── storage/
│   │   ├── supabase_client.py  # Supabase vector store operations
│   │   └── redis_client.py     # Redis: sessions, cache, graphs, job status
│   ├── observability/
│   │   └── langfuse_client.py  # Langfuse tracing wrapper (no-op if unconfigured)
│   ├── api/
│   │   ├── schemas.py          # Pydantic request/response models
│   │   └── routes/             # ingest, query, graph, scan, webhook, integrations
│   └── utils/
│       ├── logger.py           # Structured JSON logger
│       ├── retry.py            # Tenacity retry decorator
│       └── language_detect.py  # File extension → language mapping
├── ui/
│   └── streamlit_app.py      # Chat UI with repo input and SSE streaming
├── tests/
│   ├── conftest.py
│   ├── fixtures/sample_repo/ # Real Python files used in parser tests
│   ├── test_ast_parser.py
│   ├── test_chunker.py
│   ├── test_embedder.py
│   ├── test_retrieval.py
│   └── test_secret_scanner.py
├── scripts/
│   └── setup_supabase.sql    # Schema + pgvector + RPC function
├── requirements.txt
├── pytest.ini
└── .env.example
```
