"""
Langfuse observability wrapper.
Wraps every Claude call with tracing: token usage, latency, errors.
Falls back gracefully to a no-op if Langfuse keys are not configured.
"""
import time
from typing import AsyncGenerator, Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)

_langfuse = None
_init_attempted = False


def get_langfuse():
    global _langfuse, _init_attempted
    if _init_attempted:
        return _langfuse
    _init_attempted = True

    from app.config import settings
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        logger.info("Langfuse keys not set — observability disabled")
        return None

    try:
        from langfuse import Langfuse
        _langfuse = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        logger.info("Langfuse observability initialized")
    except Exception as e:
        logger.warning(f"Langfuse init failed: {e}")

    return _langfuse


class ObservableClaudeClient:
    """
    Drop-in wrapper around ClaudeClient that adds Langfuse tracing.
    If Langfuse is not configured every call passes straight through.
    """

    def __init__(self, inner):
        self._inner = inner

    @property
    def model(self) -> str:
        return self._inner.model

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
        trace_name: str = "query",
        session_id: Optional[str] = None,
        repo: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        lf = get_langfuse()
        generation = None
        start = time.time()
        full_output = ""

        if lf:
            try:
                trace = lf.trace(
                    name=trace_name,
                    session_id=session_id,
                    metadata={"repo": repo},
                )
                generation = trace.generation(
                    name="claude-stream",
                    model=self._inner.model,
                    input=messages,
                )
            except Exception as e:
                logger.warning(f"Langfuse trace creation failed: {e}")
                generation = None

        try:
            async for token in self._inner.stream_response(system_prompt, messages):
                full_output += token
                yield token
        finally:
            latency_ms = int((time.time() - start) * 1000)
            if generation:
                try:
                    generation.end(
                        output=full_output,
                        usage={
                            "output": len(full_output.split()),
                            "input": sum(len(m.get("content", "").split()) for m in messages),
                        },
                        metadata={"latency_ms": latency_ms},
                    )
                except Exception:
                    pass

    async def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
        trace_name: str = "complete",
    ) -> str:
        lf = get_langfuse()
        start = time.time()

        result = await self._inner.complete(system_prompt, messages, max_tokens)

        if lf:
            try:
                trace = lf.trace(name=trace_name)
                trace.generation(
                    name="claude-complete",
                    model=self._inner.model,
                    input=messages,
                    output=result,
                    metadata={"latency_ms": int((time.time() - start) * 1000)},
                )
            except Exception:
                pass

        return result
