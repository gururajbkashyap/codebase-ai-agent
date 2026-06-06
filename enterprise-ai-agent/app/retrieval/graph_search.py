import asyncio
import networkx as nx

from app.retrieval.semantic_search import RetrievedChunk
from app.storage.supabase_client import SupabaseClient
from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


class GraphAwareRetriever:
    def __init__(self, redis: RedisClient, supabase: SupabaseClient):
        self.redis = redis
        self.supabase = supabase

    async def expand_with_graph(
        self,
        initial_chunks: list[RetrievedChunk],
        repo_full_name: str,
        depth: int = 1,
    ) -> list[RetrievedChunk]:
        graph_data = self.redis.get_graph(repo_full_name)
        if not graph_data:
            logger.info("No graph data in Redis — skipping graph expansion")
            return initial_chunks

        graph: nx.DiGraph = nx.node_link_graph(graph_data)

        initial_files = {c.file_path for c in initial_chunks}
        neighbor_files: set[str] = set()

        for file_path in initial_files:
            if file_path not in graph:
                continue
            predecessors = list(graph.predecessors(file_path))
            successors = list(graph.successors(file_path))
            neighbor_files.update(predecessors[:2])  # cap expansion
            neighbor_files.update(successors[:2])

        new_files = neighbor_files - initial_files
        if not new_files:
            return initial_chunks

        logger.info(f"Graph expansion: adding {len(new_files)} neighbor files")

        extra_chunks: list[RetrievedChunk] = []
        for file_path in list(new_files)[:4]:  # hard cap at 4 extra files
            rows = await asyncio.to_thread(
                self.supabase.get_chunks_by_file, repo_full_name, file_path
            )
            for r in rows[:3]:  # max 3 chunks per neighbor file
                extra_chunks.append(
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
                        similarity=0.0,
                    )
                )

        seen = {c.chunk_id for c in initial_chunks}
        deduped = initial_chunks + [c for c in extra_chunks if c.chunk_id not in seen]
        return deduped
