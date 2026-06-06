from supabase import create_client, Client
from typing import Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)

CHUNK_BATCH_SIZE = 500


class SupabaseClient:
    def __init__(self, url: str, key: str):
        self.client: Client = create_client(url, key)

    def upsert_chunks(self, chunk_embeddings: list[tuple]) -> None:
        rows = []
        for chunk, vector in chunk_embeddings:
            rows.append({
                "chunk_id": chunk.chunk_id,
                "repo_full_name": chunk.repo_full_name,
                "file_path": chunk.file_path,
                "language": chunk.language,
                "chunk_type": chunk.chunk_type,
                "name": chunk.name,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "raw_source": chunk.raw_source,
                "context_header": chunk.context_header,
                "token_count": chunk.token_count,
                "embedding": vector,
            })

        for i in range(0, len(rows), CHUNK_BATCH_SIZE):
            batch = rows[i:i + CHUNK_BATCH_SIZE]
            self.client.table("code_chunks").upsert(batch, on_conflict="chunk_id").execute()
            logger.info(f"Upserted {len(batch)} chunks (batch {i // CHUNK_BATCH_SIZE + 1})")

    def upsert_file_metadata(self, metadata_list: list) -> None:
        rows = [
            {
                "repo_full_name": m.repo_full_name,
                "file_path": m.file_path,
                "language": m.language,
                "size_bytes": m.size_bytes,
                "sha": m.sha,
                "raw_imports": m.raw_imports,
                "top_level_names": m.top_level_names,
                "function_count": len(getattr(m, "function_names", [])),
                "class_count": len(getattr(m, "class_names", [])),
            }
            for m in metadata_list
        ]
        for i in range(0, len(rows), CHUNK_BATCH_SIZE):
            batch = rows[i:i + CHUNK_BATCH_SIZE]
            self.client.table("file_metadata").upsert(
                batch, on_conflict="repo_full_name,file_path"
            ).execute()

    def semantic_search(
        self,
        query_embedding: list[float],
        repo_full_name: str,
        top_k: int = 8,
        match_threshold: float = 0.5,
    ) -> list[dict]:
        result = self.client.rpc(
            "match_code_chunks",
            {
                "query_embedding": query_embedding,
                "match_repo": repo_full_name,
                "match_count": top_k,
                "match_threshold": match_threshold,
            },
        ).execute()
        return result.data or []

    def get_chunks_by_file(self, repo_full_name: str, file_path: str) -> list[dict]:
        result = (
            self.client.table("code_chunks")
            .select("chunk_id,file_path,language,chunk_type,name,start_line,end_line,raw_source,context_header")
            .eq("repo_full_name", repo_full_name)
            .eq("file_path", file_path)
            .execute()
        )
        return result.data or []

    def get_file_sha(self, repo_full_name: str, file_path: str) -> Optional[str]:
        result = (
            self.client.table("file_metadata")
            .select("sha")
            .eq("repo_full_name", repo_full_name)
            .eq("file_path", file_path)
            .limit(1)
            .execute()
        )
        return result.data[0]["sha"] if result.data else None

    def delete_repo_chunks(self, repo_full_name: str) -> None:
        self.client.table("code_chunks").delete().eq("repo_full_name", repo_full_name).execute()
        self.client.table("file_metadata").delete().eq("repo_full_name", repo_full_name).execute()
        logger.info(f"Deleted all chunks for {repo_full_name}")
