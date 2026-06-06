from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Required
    github_token: str
    openai_api_key: str
    anthropic_api_key: str
    supabase_url: str
    supabase_service_role_key: str

    # Infrastructure
    redis_url: str = "redis://localhost:6379/0"

    # Model config
    embedding_model: str = "text-embedding-3-small"
    claude_model: str = "claude-sonnet-4-6"
    top_k_chunks: int = 8
    max_conversation_turns: int = 10
    max_chunk_tokens: int = 800

    # GitHub webhook (optional — only needed for PR review feature)
    github_webhook_secret: Optional[str] = None

    # Langfuse observability (optional — falls back to no-op if not set)
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    langfuse_host: str = "https://cloud.langfuse.com"

    class Config:
        env_file = ".env"


settings = Settings()
