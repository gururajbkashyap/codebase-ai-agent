import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.jobs.scan_job import run_scan, get_scan_result, get_scan_status
from app.jobs.worker import get_queue
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/scan", tags=["scan"])


class ScanRequest(BaseModel):
    repo_full_name: str


class ScanEnqueuedResponse(BaseModel):
    job_id: str
    status: str
    message: str


@router.post("/", response_model=ScanEnqueuedResponse)
async def enqueue_scan(request: ScanRequest) -> ScanEnqueuedResponse:
    job_id = str(uuid.uuid4())
    try:
        queue = get_queue()
        queue.enqueue(
            run_scan,
            request.repo_full_name,
            job_id,
            job_id=job_id,
            job_timeout=600,  # 10 minutes max
        )
        logger.info(f"Scan enqueued for {request.repo_full_name}, job_id={job_id}")
        return ScanEnqueuedResponse(
            job_id=job_id,
            status="queued",
            message=f"Scan started. Poll GET /scan/{job_id} for results.",
        )
    except Exception as e:
        logger.error(f"Failed to enqueue scan: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{job_id}")
async def get_scan(job_id: str) -> dict:
    status = get_scan_status(job_id)

    if status == "unknown":
        raise HTTPException(status_code=404, detail="Job not found")

    if status in ("queued", "running"):
        return {"job_id": job_id, "status": status}

    result = get_scan_result(job_id)
    if result is None:
        return {"job_id": job_id, "status": status}

    result["job_id"] = job_id
    return result
