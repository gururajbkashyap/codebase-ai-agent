from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.ingest import router as ingest_router
from app.api.routes.query import router as query_router
from app.api.routes.graph import router as graph_router
from app.api.routes.scan import router as scan_router
from app.api.routes.webhook import router as webhook_router
from app.api.routes.integrations import router as integrations_router
from app.utils.logger import get_logger

logger = get_logger(__name__)

app = FastAPI(
    title="Enterprise AI Agent",
    description="AI coding assistant: understands repos, answers questions, detects bugs.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest_router)
app.include_router(query_router)
app.include_router(graph_router)
app.include_router(scan_router)
app.include_router(webhook_router)
app.include_router(integrations_router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


@app.on_event("startup")
async def startup():
    logger.info("Enterprise AI Agent started")
