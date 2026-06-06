import asyncio
import time
from dataclasses import dataclass, field

from app.ingestion.github_client import GitHubClient
from app.ingestion.file_metadata import extract_file_metadata
from app.ingestion.ast_parser import ASTParser
from app.ingestion.graph_builder import ImportGraphBuilder
from app.ingestion.chunker import SemanticChunker
from app.ingestion.embedder import Embedder
from app.analysis.call_graph import RepoCallGraph
from app.storage.supabase_client import SupabaseClient
from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger
from app.utils.language_detect import is_parseable

logger = get_logger(__name__)

MAX_FILE_BYTES = 500_000


@dataclass
class IngestionResult:
    repo_full_name: str
    files_processed: int
    chunks_created: int
    parse_errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    status: str = "completed"


class IngestionPipeline:
    def __init__(
        self,
        github_client: GitHubClient,
        ast_parser: ASTParser,
        chunker: SemanticChunker,
        embedder: Embedder,
        supabase: SupabaseClient,
        redis: RedisClient,
    ):
        self.github = github_client
        self.ast_parser = ast_parser
        self.chunker = chunker
        self.embedder = embedder
        self.supabase = supabase
        self.redis = redis

    async def ingest_repo(self, repo_url: str, force_reingest: bool = False) -> IngestionResult:
        start = time.time()

        repo = self.github.get_repo(repo_url)
        repo_full_name = repo.full_name

        if not force_reingest:
            status = self.redis.get_ingest_status(repo_full_name)
            if status == "completed":
                logger.info(f"Skipping {repo_full_name} — already ingested (use force_reingest=True)")
                return IngestionResult(
                    repo_full_name=repo_full_name,
                    files_processed=0,
                    chunks_created=0,
                    status="skipped",
                )

        if force_reingest:
            self.supabase.delete_repo_chunks(repo_full_name)

        files = self.github.list_files(repo)

        all_chunks = []
        all_metadata = []
        all_parsed = []
        parse_errors = []
        graph_builder = ImportGraphBuilder()
        call_graph = RepoCallGraph()
        # Store raw content keyed by path so call graph can use it
        file_contents: dict[str, str] = {}

        logger.info(f"Processing {len(files)} files for {repo_full_name}")

        for file_info in files:
            path = file_info["path"]
            sha = file_info["sha"]

            # Incremental ingestion: skip unchanged files
            if not force_reingest:
                stored_sha = self.supabase.get_file_sha(repo_full_name, path)
                if stored_sha == sha:
                    logger.info(f"Skipping unchanged file: {path}")
                    continue

            content = self.github.get_file_content(repo, path)
            if not content:
                continue

            metadata = extract_file_metadata(path, content, sha, repo_full_name)
            all_metadata.append(metadata)

            if not is_parseable(metadata.language):
                continue

            file_contents[path] = content
            parsed = self.ast_parser.parse_file(path, content, metadata.language)
            if parsed.parse_errors:
                parse_errors.extend([f"{path}: {e}" for e in parsed.parse_errors])

            all_parsed.append(parsed)
            graph_builder.add_file(parsed)
            call_graph.add_file(path, content, metadata.language)

            chunks = self.chunker.chunk_parsed_file(parsed, repo_full_name)

            # Add module-level chunk for top-level code
            module_chunk = self.chunker.make_module_chunk(repo_full_name, parsed, content)
            if module_chunk:
                chunks.append(module_chunk)

            all_chunks.extend(chunks)

        logger.info(f"Total chunks to embed: {len(all_chunks)}")

        # Embed + store
        chunk_embeddings = await asyncio.to_thread(self.embedder.embed_chunks, all_chunks)
        await asyncio.to_thread(self.supabase.upsert_chunks, chunk_embeddings)
        await asyncio.to_thread(self.supabase.upsert_file_metadata, all_metadata)

        # Store import graph in Redis
        graph_builder.build(all_parsed)
        self.redis.set_graph(repo_full_name, graph_builder.serialize())

        # Store function call graph in Redis
        self.redis.set_call_graph(repo_full_name, call_graph.serialize())
        logger.info(
            f"Call graph: {call_graph.graph.number_of_nodes()} nodes, "
            f"{call_graph.graph.number_of_edges()} edges"
        )

        self.redis.set_ingest_status(repo_full_name, "completed")

        duration = round(time.time() - start, 2)
        logger.info(
            f"Ingestion complete for {repo_full_name}: "
            f"{len(files)} files, {len(all_chunks)} chunks in {duration}s"
        )

        return IngestionResult(
            repo_full_name=repo_full_name,
            files_processed=len(files),
            chunks_created=len(all_chunks),
            parse_errors=parse_errors[:20],  # cap error list
            duration_seconds=duration,
            status="completed",
        )
