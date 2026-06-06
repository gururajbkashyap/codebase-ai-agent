import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.retrieval.semantic_search import SemanticSearchRetriever, RetrievedChunk
from app.retrieval.graph_search import GraphAwareRetriever

FAKE_VECTOR = [0.1] * 1536

FAKE_ROWS = [
    {
        "chunk_id": "abc123",
        "file_path": "app/auth.py",
        "language": "python",
        "chunk_type": "function",
        "name": "verify_token",
        "start_line": 10,
        "end_line": 25,
        "raw_source": "def verify_token(token): ...",
        "context_header": "Repo: org/repo | File: app/auth.py | Method: verify_token",
        "similarity": 0.91,
    },
    {
        "chunk_id": "def456",
        "file_path": "app/auth.py",
        "language": "python",
        "chunk_type": "function",
        "name": "create_token",
        "start_line": 30,
        "end_line": 45,
        "raw_source": "def create_token(user_id): ...",
        "context_header": "Repo: org/repo | File: app/auth.py | Method: create_token",
        "similarity": 0.85,
    },
]


@pytest.fixture
def mock_embedder():
    embedder = MagicMock()
    embedder.embed_query.return_value = FAKE_VECTOR
    return embedder


@pytest.fixture
def mock_supabase():
    supabase = MagicMock()
    supabase.semantic_search.return_value = FAKE_ROWS
    return supabase


class TestSemanticSearchRetriever:
    @pytest.mark.asyncio
    async def test_returns_retrieved_chunks(self, mock_supabase, mock_embedder):
        retriever = SemanticSearchRetriever(mock_supabase, mock_embedder)
        results = await retriever.retrieve("where is auth handled?", "org/repo")

        assert len(results) == 2
        assert all(isinstance(r, RetrievedChunk) for r in results)

    @pytest.mark.asyncio
    async def test_chunk_fields_mapped_correctly(self, mock_supabase, mock_embedder):
        retriever = SemanticSearchRetriever(mock_supabase, mock_embedder)
        results = await retriever.retrieve("auth token", "org/repo")

        first = results[0]
        assert first.chunk_id == "abc123"
        assert first.file_path == "app/auth.py"
        assert first.name == "verify_token"
        assert first.similarity == 0.91

    @pytest.mark.asyncio
    async def test_embeds_query_before_search(self, mock_supabase, mock_embedder):
        retriever = SemanticSearchRetriever(mock_supabase, mock_embedder)
        await retriever.retrieve("find the login function", "org/repo")

        mock_embedder.embed_query.assert_called_once_with("find the login function")

    @pytest.mark.asyncio
    async def test_passes_repo_filter_to_supabase(self, mock_supabase, mock_embedder):
        retriever = SemanticSearchRetriever(mock_supabase, mock_embedder)
        await retriever.retrieve("query", "myorg/myrepo", top_k=5)

        mock_supabase.semantic_search.assert_called_once_with(
            FAKE_VECTOR, "myorg/myrepo", 5, 0.5
        )

    @pytest.mark.asyncio
    async def test_returns_empty_list_when_no_results(self, mock_embedder):
        supabase = MagicMock()
        supabase.semantic_search.return_value = []
        retriever = SemanticSearchRetriever(supabase, mock_embedder)
        results = await retriever.retrieve("something obscure", "org/repo")
        assert results == []


class TestGraphAwareRetriever:
    def _make_graph_data(self):
        import networkx as nx
        g = nx.DiGraph()
        g.add_node("app/auth.py", language="python")
        g.add_node("app/middleware.py", language="python")
        g.add_node("app/models.py", language="python")
        g.add_edge("app/middleware.py", "app/auth.py")
        g.add_edge("app/auth.py", "app/models.py")
        return nx.node_link_data(g)

    def _make_chunks(self, file_path: str) -> list[RetrievedChunk]:
        return [
            RetrievedChunk(
                chunk_id=f"id_{file_path}",
                file_path=file_path,
                language="python",
                chunk_type="function",
                name="func",
                start_line=1,
                end_line=10,
                raw_source="def func(): pass",
                context_header="",
                similarity=0.9,
            )
        ]

    @pytest.mark.asyncio
    async def test_returns_initial_chunks_when_no_graph(self):
        redis = MagicMock()
        redis.get_graph.return_value = None
        supabase = MagicMock()
        retriever = GraphAwareRetriever(redis, supabase)
        initial = self._make_chunks("app/auth.py")
        result = await retriever.expand_with_graph(initial, "org/repo")
        assert result == initial

    @pytest.mark.asyncio
    async def test_expands_with_neighbor_files(self):
        redis = MagicMock()
        redis.get_graph.return_value = self._make_graph_data()

        supabase = MagicMock()
        supabase.get_chunks_by_file.return_value = [
            {
                "chunk_id": "neighbor_chunk",
                "file_path": "app/middleware.py",
                "language": "python",
                "chunk_type": "function",
                "name": "auth_middleware",
                "start_line": 1,
                "end_line": 20,
                "raw_source": "def auth_middleware(): pass",
                "context_header": "",
            }
        ]

        retriever = GraphAwareRetriever(redis, supabase)
        initial = self._make_chunks("app/auth.py")
        result = await retriever.expand_with_graph(initial, "org/repo")

        chunk_ids = {c.chunk_id for c in result}
        assert "id_app/auth.py" in chunk_ids
        assert "neighbor_chunk" in chunk_ids

    @pytest.mark.asyncio
    async def test_deduplicates_chunks(self):
        redis = MagicMock()
        redis.get_graph.return_value = self._make_graph_data()

        # Supabase returns a chunk that's already in initial
        supabase = MagicMock()
        supabase.get_chunks_by_file.return_value = [
            {
                "chunk_id": "id_app/auth.py",  # same as initial chunk
                "file_path": "app/auth.py",
                "language": "python",
                "chunk_type": "function",
                "name": "func",
                "start_line": 1,
                "end_line": 10,
                "raw_source": "def func(): pass",
                "context_header": "",
            }
        ]

        retriever = GraphAwareRetriever(redis, supabase)
        initial = self._make_chunks("app/auth.py")
        result = await retriever.expand_with_graph(initial, "org/repo")

        chunk_ids = [c.chunk_id for c in result]
        assert chunk_ids.count("id_app/auth.py") == 1
