from pydantic import BaseModel


class IngestRequest(BaseModel):
    repo_url: str
    force_reingest: bool = False


class IngestResponse(BaseModel):
    repo_full_name: str
    status: str
    files_processed: int
    chunks_created: int
    duration_seconds: float
    parse_errors: list[str] = []


class QueryRequest(BaseModel):
    repo_full_name: str
    query: str
    session_id: str
    top_k: int = 8


class SourceReference(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    name: str
    chunk_type: str
    similarity: float
