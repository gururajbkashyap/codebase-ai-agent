import json
from dataclasses import dataclass, field

import httpx

from app.agent.claude_client import ClaudeClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class SlackSummary:
    summary: str
    decisions: list[str] = field(default_factory=list)
    action_items: list[str] = field(default_factory=list)
    participants: list[str] = field(default_factory=list)


class SlackSummarizer:
    """Summarizes a Slack thread using Claude."""

    def __init__(self, claude: ClaudeClient):
        self.claude = claude

    async def summarize_thread(self, thread_text: str) -> SlackSummary:
        system = (
            "You are an expert at summarizing technical Slack threads for engineering teams. "
            "Extract the key information concisely. "
            "Respond ONLY with JSON: "
            '{"summary": str (2-3 sentences), '
            '"decisions": list[str] (decisions made in the thread), '
            '"action_items": list[str] (with owner if mentioned, e.g. "@alice: deploy the fix"), '
            '"participants": list[str] (usernames mentioned)}'
        )

        try:
            response = await self.claude.complete(
                system,
                [{"role": "user", "content": f"Slack thread:\n\n{thread_text[:6000]}"}],
                max_tokens=1024,
            )
            text = response.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
        except Exception as e:
            logger.warning(f"Slack summarization failed: {e}")
            return SlackSummary(summary="Failed to summarize thread.")

        return SlackSummary(
            summary=data.get("summary", ""),
            decisions=data.get("decisions", []),
            action_items=data.get("action_items", []),
            participants=data.get("participants", []),
        )


class SlackClient:
    """Fetches thread messages from Slack Web API."""

    def __init__(self, bot_token: str):
        self.token = bot_token
        self.base = "https://slack.com/api"

    async def get_thread_messages(self, channel_id: str, thread_ts: str) -> str:
        headers = {"Authorization": f"Bearer {self.token}"}
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base}/conversations.replies",
                headers=headers,
                params={"channel": channel_id, "ts": thread_ts},
                timeout=20,
            )
            data = resp.json()

        if not data.get("ok"):
            raise ValueError(f"Slack API error: {data.get('error')}")

        messages = data.get("messages", [])
        return "\n".join(
            f"{m.get('user', 'unknown')}: {m.get('text', '')}"
            for m in messages
        )
