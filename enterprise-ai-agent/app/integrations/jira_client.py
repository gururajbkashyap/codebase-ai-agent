import json
from dataclasses import dataclass

import httpx

from app.agent.claude_client import ClaudeClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class JiraTicketDraft:
    summary: str
    description: str
    issue_type: str       # "Bug" | "Task"
    priority: str         # "Critical" | "High" | "Medium" | "Low"
    labels: list[str]


@dataclass
class CreatedTicket:
    key: str              # e.g. "PROJ-123"
    url: str
    summary: str


class JiraTicketAgent:
    """Uses Claude to draft a Jira ticket from a bug finding, then creates it."""

    def __init__(self, claude: ClaudeClient):
        self.claude = claude

    async def draft_ticket(self, finding: dict) -> JiraTicketDraft:
        system = (
            "You are a senior engineer writing a Jira bug ticket. "
            "Given a bug finding, produce a well-structured ticket. "
            "Respond ONLY with JSON: "
            '{"summary": str (one line, max 80 chars), '
            '"description": str (markdown, include: what is wrong, why it matters, steps to reproduce if applicable), '
            '"issue_type": "Bug"|"Task", '
            '"priority": "Critical"|"High"|"Medium"|"Low", '
            '"labels": list[str]}'
        )

        user_content = (
            f"Bug finding:\n"
            f"- File: {finding.get('file_path')}\n"
            f"- Lines: {finding.get('start_line')}-{finding.get('end_line')}\n"
            f"- Type: {finding.get('bug_type')}\n"
            f"- Severity: {finding.get('severity')}\n"
            f"- Title: {finding.get('title')}\n"
            f"- Description: {finding.get('description')}\n"
            f"- Suggested fix: {finding.get('suggested_fix')}"
        )

        try:
            response = await self.claude.complete(system, [{"role": "user", "content": user_content}])
            text = response.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
        except Exception as e:
            logger.warning(f"Failed to draft Jira ticket: {e}")
            data = {
                "summary": finding.get("title", "Bug detected"),
                "description": finding.get("description", ""),
                "issue_type": "Bug",
                "priority": _map_priority(finding.get("severity", "medium")),
                "labels": ["ai-detected"],
            }

        return JiraTicketDraft(
            summary=data.get("summary", "Bug detected")[:80],
            description=data.get("description", ""),
            issue_type=data.get("issue_type", "Bug"),
            priority=data.get("priority", "Medium"),
            labels=data.get("labels", []),
        )


class JiraClient:
    """Creates Jira issues via the Jira Cloud REST API v3."""

    def __init__(self, base_url: str, email: str, api_token: str, project_key: str):
        self.base_url = base_url.rstrip("/")
        self.auth = (email, api_token)
        self.project_key = project_key

    async def create_ticket(self, draft: JiraTicketDraft) -> CreatedTicket:
        payload = {
            "fields": {
                "project": {"key": self.project_key},
                "summary": draft.summary,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": draft.description}]}
                    ],
                },
                "issuetype": {"name": draft.issue_type},
                "priority": {"name": draft.priority},
                "labels": draft.labels,
            }
        }

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.base_url}/rest/api/3/issue",
                auth=self.auth,
                json=payload,
                headers={"Accept": "application/json"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

        key = data["key"]
        url = f"{self.base_url}/browse/{key}"
        logger.info(f"Created Jira ticket: {key}")
        return CreatedTicket(key=key, url=url, summary=draft.summary)


def _map_priority(severity: str) -> str:
    return {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}.get(
        severity.lower(), "Medium"
    )
