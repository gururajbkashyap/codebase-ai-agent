from typing import AsyncGenerator

import anthropic

from app.utils.logger import get_logger

logger = get_logger(__name__)


class ClaudeClient:
    def __init__(self, api_key: str, model: str = "claude-sonnet-4-6"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
    ) -> AsyncGenerator[str, None]:
        import asyncio

        queue: asyncio.Queue = asyncio.Queue()

        def _stream_sync():
            try:
                with self.client.messages.stream(
                    model=self.model,
                    max_tokens=2048,
                    system=[
                        {
                            "type": "text",
                            "text": system_prompt,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=messages,
                ) as stream:
                    for text in stream.text_stream:
                        queue.put_nowait(text)
            except Exception as e:
                logger.error(f"Claude stream error: {e}")
                queue.put_nowait(f"\n\n[Error: {e}]")
            finally:
                queue.put_nowait(None)  # sentinel

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _stream_sync)

        while True:
            token = await queue.get()
            if token is None:
                break
            yield token

    async def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> str:
        import asyncio

        def _complete_sync():
            response = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            )
            return response.content[0].text

        return await asyncio.to_thread(_complete_sync)
