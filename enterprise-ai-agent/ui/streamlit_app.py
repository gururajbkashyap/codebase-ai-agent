import json
import uuid
import requests
import streamlit as st

API_BASE = "http://localhost:8000"

st.set_page_config(
    page_title="Enterprise AI Agent",
    page_icon="🤖",
    layout="wide",
)


def init_session():
    defaults = {
        "session_id": str(uuid.uuid4()),
        "messages": [],
        "repo_full_name": None,
        "sources": [],
        "scan_job_id": None,
        "scan_results": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ── Sidebar ──────────────────────────────────────────────────────────────────

def render_sidebar():
    with st.sidebar:
        st.title("Enterprise AI Agent")
        st.caption("Production-grade AI coding assistant")
        st.divider()

        repo_url = st.text_input("GitHub Repository URL", placeholder="https://github.com/owner/repo")
        force = st.checkbox("Force re-index")

        if st.button("Index Repository", type="primary", disabled=not repo_url):
            with st.spinner("Indexing... this may take a few minutes for large repos."):
                try:
                    resp = requests.post(
                        f"{API_BASE}/ingest/",
                        json={"repo_url": repo_url, "force_reingest": force},
                        timeout=300,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    st.session_state.repo_full_name = data["repo_full_name"]
                    st.session_state.messages = []
                    st.session_state.sources = []
                    st.success(
                        f"**{data['repo_full_name']}** indexed\n\n"
                        f"Files: {data['files_processed']} | Chunks: {data['chunks_created']} | "
                        f"Time: {data['duration_seconds']}s"
                    )
                except Exception as e:
                    st.error(f"Ingestion error: {e}")

        if st.session_state.repo_full_name:
            st.info(f"Active: `{st.session_state.repo_full_name}`")

        st.divider()
        if st.button("Clear Chat"):
            st.session_state.messages = []
            st.session_state.sources = []
            st.session_state.session_id = str(uuid.uuid4())
            st.rerun()


# ── Tab 1: Chat ───────────────────────────────────────────────────────────────

def render_chat_tab():
    st.header("Ask Your Codebase")
    if not st.session_state.repo_full_name:
        st.info("Index a repository from the sidebar to start chatting.")
        return

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if st.session_state.sources:
        with st.expander(f"Sources ({len(st.session_state.sources)} chunks)", expanded=False):
            for src in st.session_state.sources:
                st.markdown(
                    f"**`{src['file_path']}`** :{src['start_line']}-{src['end_line']} "
                    f"— `{src['name']}` ({src['chunk_type']}) — {int(src['similarity']*100)}%"
                )

    query = st.chat_input("Ask anything about this codebase...")
    if query:
        with st.chat_message("user"):
            st.markdown(query)
        _stream_query(query)


def _stream_query(query: str):
    payload = {
        "repo_full_name": st.session_state.repo_full_name,
        "query": query,
        "session_id": st.session_state.session_id,
        "top_k": 8,
    }
    st.session_state.messages.append({"role": "user", "content": query})

    with st.chat_message("assistant"):
        placeholder = st.empty()
        full_text = ""
        sources = []
        try:
            with requests.post(f"{API_BASE}/query/stream", json=payload, stream=True, timeout=120) as resp:
                resp.raise_for_status()
                event_type = None
                for raw_line in resp.iter_lines():
                    if not raw_line:
                        event_type = None
                        continue
                    line = raw_line.decode() if isinstance(raw_line, bytes) else raw_line
                    if line.startswith("event:"):
                        event_type = line[6:].strip()
                    elif line.startswith("data:"):
                        data = line[5:].strip()
                        if event_type == "token" and data != "[DONE]":
                            full_text += data
                            placeholder.markdown(full_text + "▌")
                        elif event_type == "sources":
                            try:
                                sources = json.loads(data)
                            except Exception:
                                pass
            placeholder.markdown(full_text)
        except Exception as e:
            full_text = f"Error: {e}"
            placeholder.markdown(full_text)

    st.session_state.messages.append({"role": "assistant", "content": full_text})
    st.session_state.sources = sources


# ── Graph helpers ─────────────────────────────────────────────────────────────

# Language → node colour mapping for visual distinction
_LANG_COLOURS = {
    "python": "#4B8BBE",
    "javascript": "#F7DF1E",
    "typescript": "#3178C6",
    "unknown": "#888888",
}


def _build_pyvis_html(nodes: list[dict], edges: list[dict]) -> str:
    """Render an interactive pyvis network and return the HTML string."""
    try:
        from pyvis.network import Network
    except ImportError:
        return "<p>pyvis not installed — run <code>pip install pyvis</code></p>"

    net = Network(
        height="580px",
        width="100%",
        bgcolor="#0e1117",
        font_color="#ffffff",
        directed=True,
    )
    net.barnes_hut(gravity=-8000, central_gravity=0.3, spring_length=120)

    for node in nodes:
        lang = node.get("language", "unknown")
        colour = _LANG_COLOURS.get(lang, _LANG_COLOURS["unknown"])
        label = node["label"]
        title = (
            f"<b>{node['id']}</b><br>"
            f"Language: {lang}<br>"
            f"Functions: {node.get('function_count', 0)}<br>"
            f"Classes: {node.get('class_count', 0)}"
        )
        size = 12 + min(node.get("function_count", 0) * 2, 20)
        net.add_node(
            node["id"],
            label=label,
            title=title,
            color=colour,
            size=size,
        )

    for edge in edges:
        net.add_edge(edge["from"], edge["to"], arrows="to", color="#555555", width=1)

    # Return HTML without writing a temp file
    return net.generate_html()


# ── Tab 2: Dependency Graph ──────────────────────────────────────────────────

def render_graph_tab():
    st.header("Dependency & Import Graph")
    if not st.session_state.repo_full_name:
        st.info("Index a repository first.")
        return

    if st.button("Load Graph"):
        owner, name = st.session_state.repo_full_name.split("/", 1)
        with st.spinner("Loading graph..."):
            try:
                resp = requests.get(f"{API_BASE}/graph/{owner}/{name}", timeout=30)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                st.error(f"Failed to load graph: {e}")
                return
        st.session_state["graph_data"] = data

    data = st.session_state.get("graph_data")
    if not data:
        return

    # ── Stats ──────────────────────────────────────────────────────────────────
    stats = data.get("stats", {})
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Files", stats.get("total_files", 0))
    col2.metric("Import Edges", stats.get("total_imports", 0))
    col3.metric("Circular Deps", stats.get("circular_dependency_count", 0))
    cg = stats.get("call_graph", {})
    col4.metric("Call Edges", cg.get("call_edges", "—"))

    # ── Circular deps ──────────────────────────────────────────────────────────
    if data.get("circular_dependencies"):
        st.subheader("Circular Dependencies")
        st.warning(f"{len(data['circular_dependencies'])} circular dependencies detected")
        for cycle in data["circular_dependencies"][:5]:
            st.code(" → ".join(cycle) + f" → {cycle[0]}")

    # ── Most imported ──────────────────────────────────────────────────────────
    if stats.get("most_imported"):
        st.subheader("Most Imported Files")
        import pandas as pd
        st.dataframe(pd.DataFrame(stats["most_imported"]), use_container_width=True)

    # ── Interactive pyvis graph ────────────────────────────────────────────────
    nodes = data.get("nodes", [])
    edges = data.get("edges", [])

    if nodes:
        st.subheader("Interactive Import Graph")
        st.caption(f"{len(nodes)} files · {len(edges)} imports — drag nodes to explore")

        # Cap at 80 nodes for performance; show a warning if truncated
        MAX_NODES = 80
        if len(nodes) > MAX_NODES:
            st.info(f"Showing top {MAX_NODES} most-connected files (repo has {len(nodes)} total).")
            # Keep nodes with highest degree (most edges)
            node_ids = {n["id"] for n in nodes[:MAX_NODES]}
            edges = [e for e in edges if e["from"] in node_ids and e["to"] in node_ids]
            nodes = nodes[:MAX_NODES]

        html = _build_pyvis_html(nodes, edges)
        import streamlit.components.v1 as components
        components.html(html, height=600, scrolling=False)


# ── Tab 3: Bug Scanner ────────────────────────────────────────────────────────

def render_scan_tab():
    st.header("Codebase Bug Scanner")
    if not st.session_state.repo_full_name:
        st.info("Index a repository first.")
        return

    col1, col2 = st.columns([2, 1])
    with col1:
        st.write("Runs static analysis + AI-powered bug detection across the entire codebase.")
    with col2:
        if st.button("Start Scan", type="primary"):
            try:
                resp = requests.post(
                    f"{API_BASE}/scan/",
                    json={"repo_full_name": st.session_state.repo_full_name},
                    timeout=30,
                )
                resp.raise_for_status()
                data = resp.json()
                st.session_state.scan_job_id = data["job_id"]
                st.session_state.scan_results = None
                st.success(f"Scan queued. Job ID: `{data['job_id']}`")
            except Exception as e:
                st.error(f"Failed to start scan: {e}")

    if st.session_state.scan_job_id and not st.session_state.scan_results:
        if st.button("Check Status"):
            try:
                resp = requests.get(f"{API_BASE}/scan/{st.session_state.scan_job_id}", timeout=10)
                data = resp.json()
                status = data.get("status", "unknown")
                if status == "completed":
                    st.session_state.scan_results = data
                    st.rerun()
                else:
                    st.info(f"Status: **{status}** — click again to refresh")
            except Exception as e:
                st.error(f"Error: {e}")

    if st.session_state.scan_results:
        results = st.session_state.scan_results
        st.subheader("Scan Results")

        total = results.get("total_findings", 0)
        files = results.get("files_scanned", 0)
        col1, col2 = st.columns(2)
        col1.metric("Total Findings", total)
        col2.metric("Files Scanned", files)

        findings = results.get("findings", [])
        if not findings:
            st.success("No bugs found!")
            return

        # Severity filter
        severities = list({f["severity"] for f in findings})
        selected = st.multiselect("Filter by severity", severities, default=severities)
        filtered = [f for f in findings if f["severity"] in selected]

        severity_colors = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}

        for finding in filtered:
            icon = severity_colors.get(finding["severity"], "⚪")
            with st.expander(f"{icon} {finding['title']} — `{finding['file_path']}`"):
                st.markdown(f"**Type:** `{finding['bug_type']}` | **Severity:** `{finding['severity']}`")
                st.markdown(f"**Lines:** {finding['start_line']}-{finding['end_line']}")
                st.markdown(f"**Description:** {finding['description']}")
                st.markdown(f"**Suggested fix:** {finding['suggested_fix']}")

                if st.button(f"Create Jira Ticket", key=f"jira_{finding['file_path']}_{finding['start_line']}"):
                    st.session_state[f"create_ticket_{id(finding)}"] = finding
                    st.info("Fill in Jira details below to create the ticket.")


# ── Tab 4: PR Review ─────────────────────────────────────────────────────────

def render_pr_tab():
    st.header("PR Review Agent")
    st.markdown(
        "The PR Review Agent automatically reviews pull requests via a **GitHub webhook**. "
        "It posts inline comments directly on the PR within seconds of opening."
    )
    st.subheader("Setup Instructions")
    with st.expander("Configure GitHub Webhook"):
        st.markdown("""
1. Go to your GitHub repo → **Settings → Webhooks → Add webhook**
2. **Payload URL:** `http://your-server.com/webhook/github`
   - For local dev: use [ngrok](https://ngrok.com): `ngrok http 8000` then use the ngrok URL
3. **Content type:** `application/json`
4. **Events:** Select "Pull requests"
5. Click **Add webhook**

The agent will automatically review every PR opened/updated and post inline comments.
        """)

    st.subheader("What Gets Reviewed")
    st.markdown("""
- Missing null checks
- Naming inconsistencies vs the indexed codebase
- Performance issues
- Security risks (injection points, exposed secrets)
- Logic errors in the diff
    """)

    st.subheader("Add Webhook Secret (optional)")
    st.code("GITHUB_WEBHOOK_SECRET=your_secret_here  # add to .env", language="bash")


# ── Tab 5: Slack Summarizer ───────────────────────────────────────────────────

def render_slack_tab():
    st.header("Slack Thread Summarizer")
    thread_text = st.text_area(
        "Paste Slack thread here",
        height=250,
        placeholder="alice: The auth service is throwing 500s\nbob: Looks like the token validation is failing...",
    )

    if st.button("Summarize", type="primary", disabled=not thread_text.strip()):
        with st.spinner("Summarizing..."):
            try:
                resp = requests.post(
                    f"{API_BASE}/integrations/slack/summarize",
                    json={"thread_text": thread_text},
                    timeout=30,
                )
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                st.error(f"Error: {e}")
                return

        st.subheader("Summary")
        st.info(data["summary"])

        col1, col2 = st.columns(2)
        with col1:
            if data["decisions"]:
                st.subheader("Decisions Made")
                for d in data["decisions"]:
                    st.markdown(f"• {d}")
        with col2:
            if data["action_items"]:
                st.subheader("Action Items")
                for a in data["action_items"]:
                    st.markdown(f"☐ {a}")

        if data["participants"]:
            st.caption(f"Participants: {', '.join(data['participants'])}")


# ── Tab 6: Observability ──────────────────────────────────────────────────────

def render_observability_tab():
    st.header("Observability")
    st.markdown(
        "All Claude API calls are traced via **Langfuse**. "
        "Add your Langfuse keys to `.env` to enable full tracing."
    )

    with st.expander("Configure Langfuse"):
        st.code("""
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com  # or self-hosted
        """, language="bash")
        st.markdown("[Create a free Langfuse account →](https://cloud.langfuse.com)")

    st.subheader("What's Tracked")
    st.markdown("""
| Metric | Description |
|---|---|
| Token usage | Input + output tokens per call |
| Latency | Time per Claude call (ms) |
| Cost | Estimated $ per query |
| Session ID | Groups calls by conversation |
| Repo context | Which repo was queried |
| Cache hits | Queries served from Redis cache |
    """)

    st.subheader("Health Check")
    if st.button("Check API Health"):
        try:
            resp = requests.get(f"{API_BASE}/health", timeout=5)
            data = resp.json()
            st.success(f"API is up — `{data['timestamp']}`")
        except Exception as e:
            st.error(f"API unreachable: {e}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    init_session()
    render_sidebar()

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "Chat",
        "Dependency Graph",
        "Bug Scanner",
        "PR Review",
        "Slack",
        "Observability",
    ])

    with tab1:
        render_chat_tab()
    with tab2:
        render_graph_tab()
    with tab3:
        render_scan_tab()
    with tab4:
        render_pr_tab()
    with tab5:
        render_slack_tab()
    with tab6:
        render_observability_tab()


if __name__ == "__main__":
    main()
