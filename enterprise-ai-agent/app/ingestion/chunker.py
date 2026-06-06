import hashlib
from dataclasses import dataclass

from app.ingestion.ast_parser import ParsedFile
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class CodeChunk:
    chunk_id: str
    repo_full_name: str
    file_path: str
    language: str
    chunk_type: str       # "function" | "class" | "method" | "module"
    name: str
    start_line: int
    end_line: int
    raw_source: str
    context_header: str
    token_count: int


class SemanticChunker:
    def __init__(self, max_chunk_tokens: int = 800):
        self.max_chunk_tokens = max_chunk_tokens

    def chunk_parsed_file(self, parsed_file: ParsedFile, repo_full_name: str) -> list[CodeChunk]:
        chunks: list[CodeChunk] = []

        covered_lines: set[int] = set()

        # One chunk per top-level function
        for fn in parsed_file.functions:
            chunk = self._make_chunk(
                repo=repo_full_name,
                parsed_file=parsed_file,
                chunk_type="function",
                name=fn.name,
                start_line=fn.start_line,
                end_line=fn.end_line,
                raw_source=fn.raw_source,
                class_name=None,
            )
            chunks.append(chunk)
            covered_lines.update(range(fn.start_line, fn.end_line + 1))

        # One chunk per class + one per method
        for cls in parsed_file.classes:
            class_chunk = self._make_chunk(
                repo=repo_full_name,
                parsed_file=parsed_file,
                chunk_type="class",
                name=cls.name,
                start_line=cls.start_line,
                end_line=cls.end_line,
                raw_source=cls.raw_source,
                class_name=None,
            )
            chunks.append(class_chunk)
            covered_lines.update(range(cls.start_line, cls.end_line + 1))

            for method in cls.methods:
                method_chunk = self._make_chunk(
                    repo=repo_full_name,
                    parsed_file=parsed_file,
                    chunk_type="method",
                    name=method.name,
                    start_line=method.start_line,
                    end_line=method.end_line,
                    raw_source=method.raw_source,
                    class_name=cls.name,
                )
                chunks.append(method_chunk)

        # Module-level chunk is handled separately by make_module_chunk()
        # which is called from the pipeline with the raw file content.

        return chunks

    def make_module_chunk(
        self,
        repo_full_name: str,
        parsed_file: ParsedFile,
        raw_content: str,
    ) -> CodeChunk | None:
        lines = raw_content.splitlines()
        if not lines:
            return None

        covered: set[int] = set()
        for fn in parsed_file.functions:
            covered.update(range(fn.start_line, fn.end_line + 1))
        for cls in parsed_file.classes:
            covered.update(range(cls.start_line, cls.end_line + 1))

        module_lines = [
            line for i, line in enumerate(lines, start=1) if i not in covered
        ]
        module_source = "\n".join(module_lines).strip()
        if not module_source:
            return None

        end_line = len(lines)
        return self._make_chunk(
            repo=repo_full_name,
            parsed_file=parsed_file,
            chunk_type="module",
            name=parsed_file.file_path.split("/")[-1],
            start_line=1,
            end_line=end_line,
            raw_source=module_source[:4000],  # cap module chunks
            class_name=None,
        )

    def _make_chunk(
        self,
        repo: str,
        parsed_file: ParsedFile,
        chunk_type: str,
        name: str,
        start_line: int,
        end_line: int,
        raw_source: str,
        class_name: str | None,
    ) -> CodeChunk:
        context_header = self._build_context_header(
            repo, parsed_file.file_path, class_name, name if chunk_type != "class" else None
        )
        if chunk_type == "class":
            context_header = self._build_context_header(repo, parsed_file.file_path, name, None)

        chunk_id = self._make_chunk_id(repo, parsed_file.file_path, name, start_line)

        # If source is too long, truncate at token boundary
        source = raw_source
        if self._estimate_tokens(source) > self.max_chunk_tokens:
            max_chars = self.max_chunk_tokens * 4
            source = source[:max_chars]

        return CodeChunk(
            chunk_id=chunk_id,
            repo_full_name=repo,
            file_path=parsed_file.file_path,
            language=parsed_file.language,
            chunk_type=chunk_type,
            name=name,
            start_line=start_line,
            end_line=end_line,
            raw_source=source,
            context_header=context_header,
            token_count=self._estimate_tokens(source),
        )

    def _build_context_header(
        self,
        repo: str,
        file_path: str,
        class_name: str | None,
        method_name: str | None,
    ) -> str:
        parts = [f"Repo: {repo}", f"File: {file_path}"]
        if class_name:
            parts.append(f"Class: {class_name}")
        if method_name:
            parts.append(f"Method: {method_name}")
        return " | ".join(parts)

    @staticmethod
    def _make_chunk_id(repo: str, file_path: str, name: str, start_line: int) -> str:
        key = f"{repo}:{file_path}:{name}:{start_line}"
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return len(text) // 4
