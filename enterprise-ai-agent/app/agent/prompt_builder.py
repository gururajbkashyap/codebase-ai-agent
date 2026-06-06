from app.retrieval.semantic_search import RetrievedChunk

SYSTEM_PROMPT_TEMPLATE = """\
You are an expert software engineer assistant with deep knowledge of this codebase.
You have been provided with relevant code context retrieved from the repository.
Answer questions accurately based on this context. If you cannot answer from the \
provided context, say so explicitly rather than guessing.

When referencing code, always cite the source location as: `file_path:start_line-end_line`
Format code in markdown code blocks with the correct language identifier.

CODEBASE CONTEXT:
{code_context}
"""


def build_system_prompt(chunks: list[RetrievedChunk]) -> str:
    context_parts = []
    for chunk in chunks:
        header = chunk.context_header
        lang = chunk.language
        lines_ref = f"lines {chunk.start_line}-{chunk.end_line}"
        section = f"## {header} ({lines_ref})\n```{lang}\n{chunk.raw_source}\n```"
        context_parts.append(section)

    code_context = "\n\n".join(context_parts) if context_parts else "(No code context retrieved)"
    return SYSTEM_PROMPT_TEMPLATE.format(code_context=code_context)


def build_source_references(chunks: list[RetrievedChunk]) -> list[dict]:
    seen: set[str] = set()
    refs = []
    for chunk in chunks:
        if chunk.chunk_id in seen:
            continue
        seen.add(chunk.chunk_id)
        refs.append({
            "file_path": chunk.file_path,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "name": chunk.name,
            "chunk_type": chunk.chunk_type,
            "similarity": round(chunk.similarity, 3),
        })
    return sorted(refs, key=lambda r: r["similarity"], reverse=True)
