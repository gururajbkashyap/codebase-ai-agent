-- Run this in Supabase SQL editor before first ingestion

CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================
-- TABLE: file_metadata
-- ============================================================
CREATE TABLE IF NOT EXISTS file_metadata (
    id              BIGSERIAL PRIMARY KEY,
    repo_full_name  TEXT NOT NULL,
    file_path       TEXT NOT NULL,
    language        TEXT NOT NULL,
    size_bytes      INTEGER,
    sha             TEXT,
    raw_imports     TEXT[],
    top_level_names TEXT[],
    function_count  INTEGER DEFAULT 0,
    class_count     INTEGER DEFAULT 0,
    parse_error     TEXT,
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT file_metadata_unique UNIQUE (repo_full_name, file_path)
);

CREATE INDEX IF NOT EXISTS idx_file_metadata_repo ON file_metadata (repo_full_name);

-- ============================================================
-- TABLE: code_chunks
-- ============================================================
CREATE TABLE IF NOT EXISTS code_chunks (
    id              BIGSERIAL PRIMARY KEY,
    chunk_id        TEXT NOT NULL UNIQUE,
    repo_full_name  TEXT NOT NULL,
    file_path       TEXT NOT NULL,
    language        TEXT NOT NULL,
    chunk_type      TEXT NOT NULL,
    name            TEXT NOT NULL,
    start_line      INTEGER NOT NULL,
    end_line        INTEGER NOT NULL,
    raw_source      TEXT NOT NULL,
    context_header  TEXT NOT NULL,
    token_count     INTEGER,
    embedding       VECTOR(1536),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_code_chunks_repo ON code_chunks (repo_full_name);

-- Run this AFTER bulk inserting your first repo (HNSW is better than IVFFlat for <50k rows)
-- CREATE INDEX idx_code_chunks_embedding ON code_chunks
--     USING hnsw (embedding vector_cosine_ops);

-- ============================================================
-- TABLE: query_log
-- ============================================================
CREATE TABLE IF NOT EXISTS query_log (
    id              BIGSERIAL PRIMARY KEY,
    session_id      TEXT NOT NULL,
    repo_full_name  TEXT NOT NULL,
    query_text      TEXT NOT NULL,
    response_tokens INTEGER,
    prompt_tokens   INTEGER,
    latency_ms      INTEGER,
    cache_hit       BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_query_log_session ON query_log (session_id);
CREATE INDEX IF NOT EXISTS idx_query_log_repo ON query_log (repo_full_name);

-- ============================================================
-- FUNCTION: match_code_chunks
-- ============================================================
CREATE OR REPLACE FUNCTION match_code_chunks(
    query_embedding VECTOR(1536),
    match_repo      TEXT,
    match_count     INT DEFAULT 8,
    match_threshold FLOAT DEFAULT 0.5
)
RETURNS TABLE (
    chunk_id        TEXT,
    file_path       TEXT,
    language        TEXT,
    chunk_type      TEXT,
    name            TEXT,
    start_line      INTEGER,
    end_line        INTEGER,
    raw_source      TEXT,
    context_header  TEXT,
    similarity      FLOAT
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT
        cc.chunk_id,
        cc.file_path,
        cc.language,
        cc.chunk_type,
        cc.name,
        cc.start_line,
        cc.end_line,
        cc.raw_source,
        cc.context_header,
        1 - (cc.embedding <=> query_embedding) AS similarity
    FROM code_chunks cc
    WHERE
        cc.repo_full_name = match_repo
        AND 1 - (cc.embedding <=> query_embedding) > match_threshold
    ORDER BY cc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;
