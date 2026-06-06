import json
from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse

from app.api.schemas import QueryRequest
from app.agent.rag_pipeline import RAGPipeline
from app.dependencies import get_rag_pipeline
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/query", tags=["query"])


@router.post("/stream")
async def query_stream(
    request: QueryRequest,
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
) -> EventSourceResponse:
    async def event_generator():
        try:
            async for event in pipeline.query_stream(
                session_id=request.session_id,
                repo_full_name=request.repo_full_name,
                query=request.query,
            ):
                if event["type"] == "token":
                    yield {"event": "token", "data": event["data"]}
                elif event["type"] == "sources":
                    yield {"event": "sources", "data": json.dumps(event["data"])}
                elif event["type"] == "error":
                    yield {"event": "error", "data": event["data"]}
            yield {"event": "done", "data": "[DONE]"}
        except Exception as e:
            logger.error(f"SSE stream error: {e}")
            yield {"event": "error", "data": str(e)}
            yield {"event": "done", "data": "[DONE]"}

    return EventSourceResponse(event_generator())
