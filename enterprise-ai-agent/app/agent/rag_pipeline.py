from typing import AsyncGenerator

from app.retrieval.semantic_search import SemanticSearchRetriever
from app.retrieval.graph_search import GraphAwareRetriever
from app.agent.claude_client import ClaudeClient
from app.agent.memory import ConversationMemory
from app.agent import prompt_builder
from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


class RAGPipeline:
    def __init__(
        self,
        semantic_retriever: SemanticSearchRetriever,
        graph_retriever: GraphAwareRetriever,
        claude: ClaudeClient,
        memory: ConversationMemory,
        redis: RedisClient,
        top_k: int = 8,
    ):
        self.semantic_retriever = semantic_retriever
        self.graph_retriever = graph_retriever
        self.claude = claude
        self.memory = memory
        self.redis = redis
        self.top_k = top_k

    async def query_stream(
        self,
        session_id: str,
        repo_full_name: str,
        query: str,
    ) -> AsyncGenerator[dict, None]:
        # 1. Check response cache
        cached = self.redis.get_cached_query(repo_full_name, query)
        if cached:
            logger.info("Cache hit for query")
            yield {"type": "token", "data": cached}
            yield {"type": "sources", "data": []}
            return

        # 2. Semantic retrieval
        chunks = await self.semantic_retriever.retrieve(query, repo_full_name, self.top_k)
        if not chunks:
            yield {"type": "token", "data": "No relevant code found for this query in the indexed repository."}
            yield {"type": "sources", "data": []}
            return

        # 3. Graph-aware expansion
        chunks = await self.graph_retriever.expand_with_graph(chunks, repo_full_name)

        # 4. Build prompt and message history
        system_prompt = prompt_builder.build_system_prompt(chunks)
        messages = self.memory.get_messages_for_claude(session_id, query)

        # 5. Stream Claude response
        full_response = ""
        async for token in self.claude.stream_response(system_prompt, messages):
            full_response += token
            yield {"type": "token", "data": token}

        # 6. Emit source references
        sources = prompt_builder.build_source_references(chunks)
        yield {"type": "sources", "data": sources}

        # 7. Persist to memory and cache
        self.memory.add_turn(session_id, query, full_response)
        self.redis.set_cached_query(repo_full_name, query, full_response)
