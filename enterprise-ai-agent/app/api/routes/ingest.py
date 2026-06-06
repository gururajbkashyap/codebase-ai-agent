from fastapi import APIRouter, Depends, HTTPException

from app.api.schemas import IngestRequest, IngestResponse
from app.ingestion.pipeline import IngestionPipeline
from app.dependencies import get_ingestion_pipeline
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/ingest", tags=["ingestion"])


@router.post("/", response_model=IngestResponse)
async def ingest_repo(
    request: IngestRequest,
    pipeline: IngestionPipeline = Depends(get_ingestion_pipeline),
) -> IngestResponse:
    try:
        result = await pipeline.ingest_repo(request.repo_url, request.force_reingest)
        return IngestResponse(
            repo_full_name=result.repo_full_name,
            status=result.status,
            files_processed=result.files_processed,
            chunks_created=result.chunks_created,
            duration_seconds=result.duration_seconds,
            parse_errors=result.parse_errors,
        )
    except Exception as e:
        logger.error(f"Ingestion failed for {request.repo_url}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
