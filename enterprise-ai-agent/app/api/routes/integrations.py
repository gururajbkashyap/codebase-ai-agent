from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.agent.claude_client import ClaudeClient
from app.integrations.jira_client import JiraClient, JiraTicketAgent
from app.integrations.slack_client import SlackSummarizer, SlackClient
from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/integrations", tags=["integrations"])


# ── Jira ────────────────────────────────────────────────────────────────────

class JiraTicketRequest(BaseModel):
    finding: dict          # BugFinding dict from /scan results
    jira_base_url: str
    jira_email: str
    jira_api_token: str
    jira_project_key: str


class JiraTicketResponse(BaseModel):
    key: str
    url: str
    summary: str
    draft: dict


@router.post("/jira/create-ticket", response_model=JiraTicketResponse)
async def create_jira_ticket(request: JiraTicketRequest) -> JiraTicketResponse:
    claude = ClaudeClient(settings.anthropic_api_key, settings.claude_model)
    agent = JiraTicketAgent(claude)
    draft = await agent.draft_ticket(request.finding)

    client = JiraClient(
        base_url=request.jira_base_url,
        email=request.jira_email,
        api_token=request.jira_api_token,
        project_key=request.jira_project_key,
    )

    try:
        ticket = await client.create_ticket(draft)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Jira API error: {e}")

    return JiraTicketResponse(
        key=ticket.key,
        url=ticket.url,
        summary=ticket.summary,
        draft={
            "description": draft.description,
            "priority": draft.priority,
            "labels": draft.labels,
        },
    )


# ── Slack ────────────────────────────────────────────────────────────────────

class SlackSummarizeRequest(BaseModel):
    thread_text: str                    # Pasted thread text (always available)
    channel_id: Optional[str] = None   # For fetching via API
    thread_ts: Optional[str] = None
    slack_bot_token: Optional[str] = None


class SlackSummarizeResponse(BaseModel):
    summary: str
    decisions: list[str]
    action_items: list[str]
    participants: list[str]


@router.post("/slack/summarize", response_model=SlackSummarizeResponse)
async def summarize_slack_thread(request: SlackSummarizeRequest) -> SlackSummarizeResponse:
    thread_text = request.thread_text

    # Optionally fetch from Slack API if credentials provided
    if request.slack_bot_token and request.channel_id and request.thread_ts:
        try:
            client = SlackClient(request.slack_bot_token)
            thread_text = await client.get_thread_messages(request.channel_id, request.thread_ts)
        except Exception as e:
            logger.warning(f"Slack fetch failed, using pasted text: {e}")

    if not thread_text.strip():
        raise HTTPException(status_code=400, detail="No thread text provided")

    claude = ClaudeClient(settings.anthropic_api_key, settings.claude_model)
    summarizer = SlackSummarizer(claude)
    result = await summarizer.summarize_thread(thread_text)

    return SlackSummarizeResponse(
        summary=result.summary,
        decisions=result.decisions,
        action_items=result.action_items,
        participants=result.participants,
    )
