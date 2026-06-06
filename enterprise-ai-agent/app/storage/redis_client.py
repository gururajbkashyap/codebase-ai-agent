import json
import hashlib
import msgpack
import redis as redis_lib
from typing import Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


class RedisClient:
    def __init__(self, redis_url: str):
        self.r = redis_lib.from_url(redis_url, decode_responses=False)

    def ping(self) -> bool:
        try:
            return self.r.ping()
        except Exception as e:
            logger.error(f"Redis ping failed: {e}")
            return False

    # ── Embeddings ──────────────────────────────────────────────────────────

    def get_embedding(self, chunk_id: str) -> Optional[list[float]]:
        raw = self.r.get(f"embed:{chunk_id}")
        if raw is None:
            return None
        return msgpack.unpackb(raw, raw=False)

    def set_embedding(self, chunk_id: str, vector: list[float], ttl: int = 604800) -> None:
        self.r.set(f"embed:{chunk_id}", msgpack.packb(vector), ex=ttl)

    def get_query_embedding(self, query_text: str) -> Optional[list[float]]:
        key = "embed:query:" + hashlib.sha256(query_text.encode()).hexdigest()[:12]
        raw = self.r.get(key)
        if raw is None:
            return None
        return msgpack.unpackb(raw, raw=False)

    def set_query_embedding(self, query_text: str, vector: list[float], ttl: int = 3600) -> None:
        key = "embed:query:" + hashlib.sha256(query_text.encode()).hexdigest()[:12]
        self.r.set(key, msgpack.packb(vector), ex=ttl)

    # ── Import graph ─────────────────────────────────────────────────────────

    def get_graph(self, repo_full_name: str) -> Optional[dict]:
        raw = self.r.get(f"graph:{repo_full_name}")
        if raw is None:
            return None
        return json.loads(raw)

    def set_graph(self, repo_full_name: str, graph_data: dict, ttl: int = 3600) -> None:
        self.r.set(f"graph:{repo_full_name}", json.dumps(graph_data), ex=ttl)

    # ── Function call graph ───────────────────────────────────────────────────

    def get_call_graph(self, repo_full_name: str) -> Optional[dict]:
        raw = self.r.get(f"callgraph:{repo_full_name}")
        if raw is None:
            return None
        return json.loads(raw)

    def set_call_graph(self, repo_full_name: str, graph_data: dict, ttl: int = 3600) -> None:
        self.r.set(f"callgraph:{repo_full_name}", json.dumps(graph_data), ex=ttl)

    # ── Conversation memory ───────────────────────────────────────────────────

    def get_session_history(self, session_id: str) -> list[dict]:
        raw = self.r.get(f"session:{session_id}:history")
        if raw is None:
            return []
        return json.loads(raw)

    def set_session_history(self, session_id: str, history: list[dict], max_turns: int = 10) -> None:
        trimmed = history[-(max_turns * 2):]
        self.r.set(f"session:{session_id}:history", json.dumps(trimmed), ex=7200)

    # ── Query cache ───────────────────────────────────────────────────────────

    def get_cached_query(self, repo_full_name: str, query: str) -> Optional[str]:
        key = "query:cache:" + hashlib.sha256(f"{repo_full_name}:{query}".encode()).hexdigest()[:16]
        raw = self.r.get(key)
        return raw.decode() if raw else None

    def set_cached_query(self, repo_full_name: str, query: str, response: str, ttl: int = 3600) -> None:
        key = "query:cache:" + hashlib.sha256(f"{repo_full_name}:{query}".encode()).hexdigest()[:16]
        self.r.set(key, response.encode(), ex=ttl)

    # ── Ingestion status ──────────────────────────────────────────────────────

    def get_ingest_status(self, repo_full_name: str) -> Optional[str]:
        raw = self.r.get(f"ingest:status:{repo_full_name}")
        return raw.decode() if raw else None

    def set_ingest_status(self, repo_full_name: str, status: str, ttl: int = 86400) -> None:
        self.r.set(f"ingest:status:{repo_full_name}", status.encode(), ex=ttl)
