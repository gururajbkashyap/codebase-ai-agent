from functools import lru_cache

from app.config import settings
from app.storage.redis_client import RedisClient
from app.storage.supabase_client import SupabaseClient
from app.ingestion.github_client import GitHubClient
from app.ingestion.ast_parser import ASTParser
from app.ingestion.chunker import SemanticChunker
from app.ingestion.embedder import Embedder
from app.ingestion.pipeline import IngestionPipeline
from app.retrieval.semantic_search import SemanticSearchRetriever
from app.retrieval.graph_search import GraphAwareRetriever
from app.agent.claude_client import ClaudeClient
from app.agent.memory import ConversationMemory
from app.agent.rag_pipeline import RAGPipeline
from app.observability.langfuse_client import ObservableClaudeClient


@lru_cache(maxsize=1)
def get_redis() -> RedisClient:
    return RedisClient(settings.redis_url)


@lru_cache(maxsize=1)
def get_supabase() -> SupabaseClient:
    return SupabaseClient(settings.supabase_url, settings.supabase_service_role_key)


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    return Embedder(settings.openai_api_key, settings.embedding_model, get_redis())


@lru_cache(maxsize=1)
def get_ingestion_pipeline() -> IngestionPipeline:
    return IngestionPipeline(
        github_client=GitHubClient(settings.github_token),
        ast_parser=ASTParser(),
        chunker=SemanticChunker(settings.max_chunk_tokens),
        embedder=get_embedder(),
        supabase=get_supabase(),
        redis=get_redis(),
    )


@lru_cache(maxsize=1)
def get_rag_pipeline() -> RAGPipeline:
    redis = get_redis()
    supabase = get_supabase()
    embedder = get_embedder()
    return RAGPipeline(
        semantic_retriever=SemanticSearchRetriever(supabase, embedder),
        graph_retriever=GraphAwareRetriever(redis, supabase),
        claude=ObservableClaudeClient(ClaudeClient(settings.anthropic_api_key, settings.claude_model)),
        memory=ConversationMemory(redis, settings.max_conversation_turns),
        redis=redis,
        top_k=settings.top_k_chunks,
    )
