from dataclasses import dataclass

from app.ingestion.embedder import Embedder
from app.storage.supabase_client import SupabaseClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    file_path: str
    language: str
    chunk_type: str
    name: str
    start_line: int
    end_line: int
    raw_source: str
    context_header: str
    similarity: float


class SemanticSearchRetriever:
    def __init__(self, supabase: SupabaseClient, embedder: Embedder):
        self.supabase = supabase
        self.embedder = embedder

    async def retrieve(
        self,
        query: str,
        repo_full_name: str,
        top_k: int = 8,
        match_threshold: float = 0.5,
    ) -> list[RetrievedChunk]:
        import asyncio

        vector = await asyncio.to_thread(self.embedder.embed_query, query)
        rows = await asyncio.to_thread(
            self.supabase.semantic_search,
            vector,
            repo_full_name,
            top_k,
            match_threshold,
        )

        chunks = [
            RetrievedChunk(
                chunk_id=r["chunk_id"],
                file_path=r["file_path"],
                language=r["language"],
                chunk_type=r["chunk_type"],
                name=r["name"],
                start_line=r["start_line"],
                end_line=r["end_line"],
                raw_source=r["raw_source"],
                context_header=r["context_header"],
                similarity=r.get("similarity", 0.0),
            )
            for r in rows
        ]

        logger.info(f"Retrieved {len(chunks)} chunks for query: {query[:60]!r}")
        return chunks
