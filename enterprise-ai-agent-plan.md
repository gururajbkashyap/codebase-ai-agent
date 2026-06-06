# Enterprise AI Agent — Build Plan
### Portfolio + Side Project

---

## THE MOST IMPORTANT RULE

> **Do NOT build this like an "AI wrapper with prompts."**
> **Build it like an engineering system.**

The difference between an impressive project and a ChatGPT wrapper:

| ChatGPT Wrapper | Engineering System |
|---|---|
| One script, prompt → output | APIs, workers, queues |
| No state management | Caching, retries, background jobs |
| No observability | Logs, tracing, token tracking |
| Breaks at scale | Async tasks, indexing pipelines |
| No auth | API keys, roles, sessions |

**This is what separates candidates who get hired from those who don't.**

---

## What You're Building

An AI agent that:
- Reads and understands a GitHub repository (via AST, not naive chunking)
- Answers engineering questions with conversation memory
- Maps dependency and function call graphs
- Detects bugs across the entire codebase
- Reviews PRs and leaves comments automatically
- Drafts Jira tickets from bug reports
- Summarizes Slack threads
- Tracks everything with full observability

---

## Architecture Overview

```
User / GitHub Webhook
        │
        ▼
   FastAPI Backend  ──────────────────────────────────┐
        │                                              │
        ▼                                              ▼
  Task Queue (RQ/Celery)                     Auth Layer (API Keys)
        │
        ├──► Ingestion Worker
        │         ├── AST Parser (Tree-sitter)
        │         ├── Embedding Pipeline
        │         └── Vector Store (Supabase)
        │
        ├──► Query Worker
        │         ├── RAG Retrieval
        │         ├── Conversation Memory
        │         └── Streaming Response (SSE)
        │
        ├──► Analysis Worker
        │         ├── Dependency Graph (NetworkX)
        │         ├── Bug Detection Agent
        │         └── PR Review Agent
        │
        └──► Observability (Langfuse)
                  ├── Token usage
                  ├── Latency metrics
                  └── Error tracking
        │
        ▼
   Next.js Frontend (Phase 2+)
   Streamlit UI (Phase 1)
```

---

## Stack

| Layer | Tool |
|---|---|
| Language | Python |
| AI | Claude API (`claude-sonnet-4-6`) |
| Embeddings | OpenAI `text-embedding-3-small` |
| Vector DB | Supabase (free tier) |
| AST Parsing | Tree-sitter + Python `ast` module |
| Graph Analysis | NetworkX |
| Task Queue | RQ (simple) → Celery (later) |
| Background Jobs | Redis (local) |
| Observability | Langfuse |
| API Backend | FastAPI |
| Web UI (MVP) | Streamlit |
| Web UI (v2) | Next.js |
| GitHub Integration | PyGithub + Webhooks |
| Jira Integration | Jira REST API |
| Slack Integration | Slack Bolt SDK |
| Auth | API Key middleware (MVP) → Clerk (later) |
| Caching | Redis |

---

## Phase 1 — Repo Ingestion Engine (Week 1-2)

**Goal: Build a proper indexing pipeline, not a naive chunker**

### Layer 1 — File Metadata
- [ ] Set up project repo + Python environment
  - `anthropic`, `openai`, `supabase`, `PyGithub`, `tree-sitter`, `networkx`, `fastapi`, `streamlit`
- [ ] Clone repo via GitHub API
- [ ] For every file, extract and store:
  - File path, language, size
  - List of imports/exports
  - List of class names
  - List of function names

### Layer 2 — AST Parsing
- [ ] Integrate Tree-sitter for multi-language parsing
- [ ] Use Python `ast` module for `.py` files
- [ ] Extract:
  - Function boundaries (start line → end line)
  - Class definitions
  - Dependency relationships (what imports what)
- [ ] Build import graph using NetworkX
  - Nodes: files/modules
  - Edges: import relationships

### Layer 3 — Semantic Chunking
- [ ] Chunk by function (not arbitrary token count)
- [ ] Chunk by class
- [ ] Chunk by logical component
- [ ] Embed each chunk with metadata: `{file, function_name, class_name, start_line, end_line, repo}`
- [ ] Store in Supabase vector store

### Layer 4 — Retrieval
- [ ] Write semantic search function (query → top-K chunks)
- [ ] Write graph-aware retrieval (query → related files via import graph)

**Checkpoint:** Index a real repo. Query "how is auth handled?" and get back the right function, not a random chunk.

---

## Phase 2 — Q&A Agent with Streaming + Memory (Week 3)

**Goal: A real assistant, not a one-shot prompt**

- [ ] Build FastAPI backend with `/ingest` and `/query` endpoints
- [ ] Implement RAG pipeline
  - Retrieve chunks → build context → call Claude → stream response
- [ ] Add streaming responses via SSE (Server-Sent Events)
  - Response appears token by token in the UI
- [ ] Add conversation memory
  - Store message history per session
  - Pass last N turns to Claude on each query
  - Support follow-up questions: "explain that middleware" after "where is auth?"
- [ ] Add Redis caching
  - Cache embeddings for files that haven't changed
  - Cache frequent queries
- [ ] Build Streamlit UI
  - Repo URL input
  - Chat interface (not just Q&A box)
  - Streamed responses
  - Source file references in answers

**Checkpoint:** Multi-turn conversation about a codebase. Streaming responses. Fast (cached).

---

## Phase 3 — Dependency + Call Graph (Week 4)

**Goal: The "holy shit" feature**

- [ ] Extend AST parser to extract function calls
  - Build function call graph: `function_A calls function_B`
- [ ] Store graph in NetworkX (in-memory) + serialize to JSON
- [ ] Build graph query functions:
  - "What depends on X?"
  - "What does X call?"
  - "Find circular dependencies"
- [ ] Expose graph queries via `/graph` API endpoint
- [ ] Add graph visualization to UI (use `pyvis` or `d3.js`)
- [ ] Connect graph to Q&A agent
  - When answering questions, agent can traverse graph for context

**Checkpoint:** Ask "what services depend on the auth middleware?" and get an accurate, graph-backed answer with a visual.

---

## Phase 4 — Codebase-Wide Bug Detection (Week 5)

**Goal: Not "scan a file" — scan the whole architecture**

- [ ] Build bug detection agent pipeline (3 agents):
  - Agent 1: Code Reader — retrieves relevant context + graph data
  - Agent 2: Bug Analyzer — detects issues per function/class
  - Agent 3: Report Writer — formats structured output
- [ ] Detection categories:
  - Circular dependencies (from graph)
  - Hardcoded secrets / API keys
  - Unhandled exceptions
  - Dead code (functions never called)
  - Duplicated logic
  - Missing null checks
- [ ] Run as a background job via task queue (RQ)
  - POST `/scan` → returns job ID
  - GET `/scan/{job_id}` → returns status + results
- [ ] Output structured bug report: `{file, line, type, severity, description, suggested_fix}`
- [ ] Add to UI: "Scan entire repo" button with live progress

**Checkpoint:** Scan a real open-source repo. Get a structured report with real architectural findings.

---

## Phase 5 — PR Review Agent (Week 6)

**Goal: The single most impressive feature for a dev-tools portfolio**

- [ ] Set up GitHub webhook (ngrok for local dev, deployed URL for prod)
  - Listen for `pull_request` events
- [ ] On PR opened/updated:
  - Fetch the diff via GitHub API
  - Retrieve related context from vector store
  - Run review agent
- [ ] Review agent checks for:
  - Missing null checks
  - Naming inconsistencies vs rest of codebase
  - Performance issues
  - Security risks (secrets, injection points)
  - Logic errors
- [ ] Post review comments directly to GitHub PR via API
  - Inline comments on specific lines
- [ ] Add retry logic + error handling (webhook must be reliable)

**Checkpoint:** Open a PR on a test repo. Agent automatically leaves inline review comments within 30 seconds.

---

## Phase 6 — Jira + Slack Integration (Week 7)

**Goal: Close the loop from detection to action**

### Jira
- [ ] Set up Jira Cloud free account + API access
- [ ] Build Jira ticket agent
  - Input: bug from Phase 4
  - Output: title, description, steps to reproduce, severity, suggested assignee
- [ ] One-click "Create Jira Ticket" from bug report UI
- [ ] Return Jira ticket URL in response

### Slack
- [ ] Set up Slack API (read permissions)
- [ ] Build Slack summarizer agent
  - Input: thread text or thread URL
  - Output: summary, decisions made, action items, owners
- [ ] Add as a separate tab in UI

**Checkpoint:** Bug found → Jira ticket created. Slack thread pasted → clean summary with action items.

---

## Phase 7 — Observability (Week 8)

**Goal: Make it look like real infra engineering**

- [ ] Integrate Langfuse SDK
  - Wrap every Claude API call with Langfuse tracing
  - Track: token usage, latency, cost per query, error rate
- [ ] Add structured logging (Python `logging` + JSON format)
- [ ] Add request tracing (FastAPI middleware)
- [ ] Build a simple dashboard view
  - Total tokens used
  - Average response latency
  - Most queried repos
  - Error log
- [ ] Set up alerts for high error rate or high token spend

**Checkpoint:** Every AI call is logged. You can show token costs and latency graphs in your demo.

---

## Phase 8 — Polish + Portfolio Packaging (Week 9-10)

**Goal: Make it undeniably impressive**

- [ ] Migrate UI from Streamlit to Next.js + FastAPI (if time allows)
- [ ] Deploy:
  - FastAPI backend → Railway or Render (free tier)
  - Next.js frontend → Vercel (free tier)
  - Redis → Upstash (free tier)
- [ ] Write architecture diagram (use Excalidraw or Mermaid)
- [ ] Write detailed README:
  - What it does
  - Architecture diagram
  - How to run locally
  - Screenshots + GIFs
- [ ] Record 3-5 minute demo video
- [ ] Write LinkedIn post / blog post explaining the engineering decisions
- [ ] Resume line:
  > "Built a production-grade multi-agent AI system with AST-based code indexing, dependency graph analysis, automated PR review, and full observability using Claude API, FastAPI, Redis, and Langfuse"

---

## What to Implement vs Skip

| Feature | Verdict | When |
|---|---|---|
| AST-based chunking (Tree-sitter) | ✅ Implement | Phase 1 |
| Streaming responses (SSE) | ✅ Implement | Phase 2 |
| Conversation memory | ✅ Implement | Phase 2 |
| Dependency + call graph (NetworkX) | ✅ Implement | Phase 3 |
| Codebase-wide bug detection | ✅ Implement | Phase 4 |
| PR Review Agent | ✅ Implement | Phase 5 |
| Langfuse observability | ✅ Implement | Phase 7 |
| Task queue (RQ) | ✅ Implement | Phase 4 |
| Redis caching | ✅ Implement | Phase 2 |
| Next.js + FastAPI migration | ⚠️ Optional | Phase 8 |
| Neo4j graph DB | ⏭️ Skip | Overkill for portfolio |
| Multi-repo understanding | ⏭️ Skip (v2) | Too complex for now |
| Celery (heavy queue) | ⏭️ Skip | RQ is enough |

---

## Cost Breakdown

| Item | Estimated Cost |
|---|---|
| Claude API (development + testing) | ~$30-70 |
| OpenAI Embeddings | ~$5-15 |
| Supabase (free tier) | $0 |
| Redis / Upstash (free tier) | $0 |
| Langfuse (free tier) | $0 |
| Render / Railway backend (free tier) | $0 |
| Vercel frontend (free tier) | $0 |
| Jira Cloud (free tier) | $0 |
| **Total** | **~$35-85** |

---

## Engineering Principles (Non-Negotiable)

1. **Every AI call goes through a queue** — no direct synchronous calls from the UI
2. **Every AI call is traced in Langfuse** — you can show cost and latency
3. **Retry all external API calls** — GitHub, Jira, Slack, Claude
4. **Cache aggressively** — embeddings, graph data, frequent queries
5. **Separate concerns** — ingestion workers, query workers, analysis workers are independent
6. **Ship phase by phase** — working Phase 1 beats half-finished Phase 5
7. **Use real repos for testing** — FastAPI, React, or Django source code
8. **Commit every day** — GitHub graph matters
9. **Document decisions** — one README section per phase

---

## Resources

- [Claude API Docs](https://docs.anthropic.com)
- [Tree-sitter Python Bindings](https://github.com/tree-sitter/py-tree-sitter)
- [NetworkX Docs](https://networkx.org/documentation/stable/)
- [Supabase Vector Docs](https://supabase.com/docs/guides/ai)
- [Langfuse Docs](https://langfuse.com/docs)
- [FastAPI Docs](https://fastapi.tiangolo.com)
- [RQ (Redis Queue)](https://python-rq.org)
- [PyGithub Docs](https://pygithub.readthedocs.io)
- [Jira REST API](https://developer.atlassian.com/cloud/jira/platform/rest/v3)
- [Slack Bolt Python](https://slack.dev/bolt-python)
- [SSE in FastAPI](https://fastapi.tiangolo.com/advanced/custom-response/)

---

*Start date: ___________*
*Target completion: 10 weeks from start*
