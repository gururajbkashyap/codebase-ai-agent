import pytest
from unittest.mock import MagicMock, patch

from app.ingestion.chunker import CodeChunk
from app.ingestion.embedder import Embedder

FAKE_VECTOR = [0.1] * 1536


def _make_chunk(name: str, chunk_id: str = None) -> CodeChunk:
    return CodeChunk(
        chunk_id=chunk_id or f"id_{name}",
        repo_full_name="org/repo",
        file_path="app/svc.py",
        language="python",
        chunk_type="function",
        name=name,
        start_line=1,
        end_line=10,
        raw_source=f"def {name}(): pass",
        context_header=f"Repo: org/repo | File: app/svc.py | Method: {name}",
        token_count=5,
    )


@pytest.fixture
def mock_redis():
    redis = MagicMock()
    redis.get_embedding.return_value = None
    redis.get_query_embedding.return_value = None
    return redis


@pytest.fixture
def mock_openai_client():
    mock_emb = MagicMock()
    mock_emb.embedding = FAKE_VECTOR
    mock_response = MagicMock()
    mock_response.data = [mock_emb]
    return mock_response


class TestEmbedder:
    def test_calls_openai_for_uncached_chunks(self, mock_redis, mock_openai_client):
        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            MockOpenAI.return_value.embeddings.create.return_value = mock_openai_client
            embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
            chunks = [_make_chunk("func_a")]
            results = embedder.embed_chunks(chunks)

        assert len(results) == 1
        chunk, vector = results[0]
        assert chunk.name == "func_a"
        assert vector == FAKE_VECTOR

    def test_returns_cached_embedding_without_api_call(self, mock_redis):
        mock_redis.get_embedding.return_value = FAKE_VECTOR
        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
            chunks = [_make_chunk("func_b", chunk_id="cached_id")]
            results = embedder.embed_chunks(chunks)
            MockOpenAI.return_value.embeddings.create.assert_not_called()

        assert results[0][1] == FAKE_VECTOR

    def test_caches_new_embeddings_in_redis(self, mock_redis, mock_openai_client):
        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            MockOpenAI.return_value.embeddings.create.return_value = mock_openai_client
            embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
            chunks = [_make_chunk("func_c", chunk_id="new_id")]
            embedder.embed_chunks(chunks)

        mock_redis.set_embedding.assert_called_once_with("new_id", FAKE_VECTOR)

    def test_batches_large_chunk_lists(self, mock_redis, mock_openai_client):
        """Chunks beyond BATCH_SIZE=100 should trigger multiple API calls."""
        # Make each batch return one embedding per item
        def side_effect(input, model):
            mock_embs = [MagicMock(embedding=FAKE_VECTOR) for _ in input]
            resp = MagicMock()
            resp.data = mock_embs
            return resp

        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            MockOpenAI.return_value.embeddings.create.side_effect = side_effect
            with patch("app.ingestion.embedder.time.sleep"):  # skip sleep in tests
                embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
                chunks = [_make_chunk(f"func_{i}", chunk_id=f"id_{i}") for i in range(150)]
                results = embedder.embed_chunks(chunks)

        assert len(results) == 150
        assert MockOpenAI.return_value.embeddings.create.call_count == 2  # 100 + 50

    def test_embed_query_uses_cache(self, mock_redis):
        mock_redis.get_query_embedding.return_value = FAKE_VECTOR
        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
            vector = embedder.embed_query("where is auth handled?")
            MockOpenAI.return_value.embeddings.create.assert_not_called()

        assert vector == FAKE_VECTOR

    def test_embed_query_caches_result(self, mock_redis, mock_openai_client):
        with patch("app.ingestion.embedder.OpenAI") as MockOpenAI:
            MockOpenAI.return_value.embeddings.create.return_value = mock_openai_client
            embedder = Embedder("fake-key", "text-embedding-3-small", mock_redis)
            embedder.embed_query("find the database connection")

        mock_redis.set_query_embedding.assert_called_once()
