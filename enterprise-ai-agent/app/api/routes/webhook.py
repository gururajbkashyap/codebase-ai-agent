import hashlib
import hmac
import json

from fastapi import APIRouter, Request, HTTPException, Header
from typing import Optional

from app.config import settings
from app.integrations.pr_reviewer import PRReviewer
from app.agent.claude_client import ClaudeClient
from app.dependencies import get_supabase, get_embedder
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/webhook", tags=["webhook"])


def _verify_github_signature(payload: bytes, signature: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(
        secret.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _post_pr_review(repo_full_name: str, pr_number: int, review: object, github_token: str):
    """Post review summary + inline comments to GitHub PR."""
    import httpx
    headers = {
        "Authorization": f"Bearer {github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    base = f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}"

    async with httpx.AsyncClient() as client:
        # Post overall review with summary
        comments_payload = [
            {"path": c.path, "line": c.line, "body": c.body, "side": "RIGHT"}
            for c in review.comments
            if c.line > 0
        ]
        await client.post(
            f"{base}/reviews",
            headers=headers,
            json={
                "body": review.summary,
                "event": "COMMENT",
                "comments": comments_payload[:10],  # GitHub caps inline comments per review
            },
            timeout=30,
        )
        logger.info(f"Posted PR review to {repo_full_name}#{pr_number}")


@router.post("/github")
async def github_webhook(
    request: Request,
    x_github_event: Optional[str] = Header(None),
    x_hub_signature_256: Optional[str] = Header(None),
) -> dict:
    payload_bytes = await request.body()

    # Verify signature if webhook secret is configured
    webhook_secret = settings.github_webhook_secret
    if webhook_secret and x_hub_signature_256:
        if not _verify_github_signature(payload_bytes, x_hub_signature_256, webhook_secret):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

    if x_github_event != "pull_request":
        return {"status": "ignored", "event": x_github_event}

    payload = json.loads(payload_bytes)
    action = payload.get("action")
    if action not in ("opened", "synchronize", "reopened"):
        return {"status": "ignored", "action": action}

    pr = payload["pull_request"]
    repo = payload["repository"]
    pr_number = pr["number"]
    repo_full_name = repo["full_name"]

    logger.info(f"PR #{pr_number} {action} on {repo_full_name}")

    # Fetch diff files from GitHub API
    import httpx
    headers = {
        "Authorization": f"Bearer {settings.github_token}",
        "Accept": "application/vnd.github+json",
    }
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}/files",
            headers=headers,
            timeout=30,
        )
        diff_files = resp.json() if resp.status_code == 200 else []

    if not diff_files:
        return {"status": "no_files", "pr": pr_number}

    # Run review
    reviewer = PRReviewer(
        claude=ClaudeClient(settings.anthropic_api_key, settings.claude_model),
        supabase=get_supabase(),
        embedder=get_embedder(),
    )
    review = await reviewer.review_pr(repo_full_name, pr_number, diff_files)

    # Post back to GitHub
    await _post_pr_review(repo_full_name, pr_number, review, settings.github_token)

    return {
        "status": "reviewed",
        "pr": pr_number,
        "comments_posted": len(review.comments),
    }
