import time
from openai import OpenAI

from app.ingestion.chunker import CodeChunk
from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger

logger = get_logger(__name__)

BATCH_SIZE = 100
BATCH_SLEEP = 0.5  # seconds between batches to avoid rate limits


class Embedder:
    def __init__(self, openai_api_key: str, model: str, redis_client: RedisClient):
        self.client = OpenAI(api_key=openai_api_key)
        self.model = model
        self.redis = redis_client

    def embed_chunks(self, chunks: list[CodeChunk]) -> list[tuple[CodeChunk, list[float]]]:
        results: list[tuple[CodeChunk, list[float]]] = []
        uncached: list[CodeChunk] = []

        for chunk in chunks:
            cached = self.redis.get_embedding(chunk.chunk_id)
            if cached is not None:
                results.append((chunk, cached))
            else:
                uncached.append(chunk)

        logger.info(f"Embedding: {len(results)} cached, {len(uncached)} to embed")

        for i in range(0, len(uncached), BATCH_SIZE):
            batch = uncached[i : i + BATCH_SIZE]
            texts = [f"{c.context_header}\n\n{c.raw_source}" for c in batch]
            vectors = self._call_api(texts)
            for chunk, vector in zip(batch, vectors):
                self.redis.set_embedding(chunk.chunk_id, vector)
                results.append((chunk, vector))
            if i + BATCH_SIZE < len(uncached):
                time.sleep(BATCH_SLEEP)

        return results

    def embed_query(self, query_text: str) -> list[float]:
        cached = self.redis.get_query_embedding(query_text)
        if cached is not None:
            return cached
        vectors = self._call_api([query_text])
        self.redis.set_query_embedding(query_text, vectors[0])
        return vectors[0]

    def _call_api(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embeddings.create(input=texts, model=self.model)
        return [item.embedding for item in response.data]
