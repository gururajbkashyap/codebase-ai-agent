"""
RQ background job for repo scanning.
Enqueued by POST /scan, polled by GET /scan/{job_id}.
"""
import asyncio
import json

import redis as redis_lib

from app.config import settings
from app.agent.claude_client import ClaudeClient
from app.storage.supabase_client import SupabaseClient
from app.storage.redis_client import RedisClient
from app.analysis.bug_detector import BugDetectionPipeline
from app.utils.logger import get_logger

logger = get_logger(__name__)

SCAN_RESULT_TTL = 3600  # 1 hour


def run_scan(repo_full_name: str, job_id: str) -> dict:
    """Synchronous wrapper executed by the RQ worker."""
    r = redis_lib.from_url(settings.redis_url)
    redis_client = RedisClient(settings.redis_url)
    supabase = SupabaseClient(settings.supabase_url, settings.supabase_service_role_key)
    claude = ClaudeClient(settings.anthropic_api_key, settings.claude_model)

    _set_status(r, job_id, "running")

    try:
        pipeline = BugDetectionPipeline(claude, supabase, redis_client)
        result = asyncio.run(pipeline.scan_repo(repo_full_name))

        result_dict = {
            "repo_full_name": result.repo_full_name,
            "total_findings": result.total_findings,
            "files_scanned": result.files_scanned,
            "status": result.status,
            "findings": [
                {
                    "file_path": f.file_path,
                    "start_line": f.start_line,
                    "end_line": f.end_line,
                    "bug_type": f.bug_type,
                    "severity": f.severity,
                    "title": f.title,
                    "description": f.description,
                    "suggested_fix": f.suggested_fix,
                    "chunk_name": f.chunk_name,
                }
                for f in result.findings
            ],
        }
        r.set(f"scan:result:{job_id}", json.dumps(result_dict), ex=SCAN_RESULT_TTL)
        _set_status(r, job_id, "completed")
        logger.info(f"Scan completed for {repo_full_name}: {result.total_findings} findings")
        return result_dict

    except Exception as e:
        logger.error(f"Scan job failed for {repo_full_name}: {e}")
        _set_status(r, job_id, "failed")
        r.set(f"scan:result:{job_id}", json.dumps({"error": str(e), "status": "failed"}), ex=SCAN_RESULT_TTL)
        raise


def get_scan_result(job_id: str) -> dict | None:
    r = redis_lib.from_url(settings.redis_url)
    raw = r.get(f"scan:result:{job_id}")
    return json.loads(raw) if raw else None


def get_scan_status(job_id: str) -> str:
    r = redis_lib.from_url(settings.redis_url)
    raw = r.get(f"scan:status:{job_id}")
    return raw.decode() if raw else "unknown"


def _set_status(r, job_id: str, status: str) -> None:
    r.set(f"scan:status:{job_id}", status.encode(), ex=SCAN_RESULT_TTL)
