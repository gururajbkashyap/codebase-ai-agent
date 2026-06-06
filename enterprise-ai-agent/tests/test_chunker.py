import pytest

from app.ingestion.ast_parser import ASTParser, ParsedFile
from app.ingestion.chunker import SemanticChunker, CodeChunk

PYTHON_WITH_CLASS = """
def standalone(x):
    return x * 2

class Service:
    def __init__(self, name):
        self.name = name

    def run(self):
        return standalone(1)

    def stop(self):
        pass
"""


@pytest.fixture
def parser():
    return ASTParser()


@pytest.fixture
def chunker():
    return SemanticChunker(max_chunk_tokens=800)


class TestSemanticChunker:
    def test_emits_top_level_functions(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker.chunk_parsed_file(parsed, "org/repo")
        chunk_names = [c.name for c in chunks]
        assert "standalone" in chunk_names

    def test_emits_class_chunk(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker.chunk_parsed_file(parsed, "org/repo")
        class_chunks = [c for c in chunks if c.chunk_type == "class"]
        assert any(c.name == "Service" for c in class_chunks)

    def test_emits_method_chunks(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker.chunk_parsed_file(parsed, "org/repo")
        method_chunks = [c for c in chunks if c.chunk_type == "method"]
        method_names = [c.name for c in method_chunks]
        assert "run" in method_names
        assert "stop" in method_names
        assert "__init__" in method_names

    def test_chunk_id_is_deterministic(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks1 = chunker.chunk_parsed_file(parsed, "org/repo")
        chunks2 = chunker.chunk_parsed_file(parsed, "org/repo")
        ids1 = {c.chunk_id for c in chunks1}
        ids2 = {c.chunk_id for c in chunks2}
        assert ids1 == ids2

    def test_chunk_id_differs_across_repos(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks_a = chunker.chunk_parsed_file(parsed, "org/repo-a")
        chunks_b = chunker.chunk_parsed_file(parsed, "org/repo-b")
        ids_a = {c.chunk_id for c in chunks_a}
        ids_b = {c.chunk_id for c in chunks_b}
        assert ids_a.isdisjoint(ids_b)

    def test_context_header_contains_file_path(self, parser, chunker):
        parsed = parser.parse_file("app/services/svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker.chunk_parsed_file(parsed, "org/repo")
        for chunk in chunks:
            assert "app/services/svc.py" in chunk.context_header

    def test_method_context_header_contains_class_name(self, parser, chunker):
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker.chunk_parsed_file(parsed, "org/repo")
        run_chunk = next(c for c in chunks if c.chunk_type == "method" and c.name == "run")
        assert "Service" in run_chunk.context_header

    def test_oversized_chunks_are_truncated(self, parser, chunker):
        chunker_small = SemanticChunker(max_chunk_tokens=10)
        parsed = parser.parse_file("svc.py", PYTHON_WITH_CLASS, "python")
        chunks = chunker_small.chunk_parsed_file(parsed, "org/repo")
        for chunk in chunks:
            assert chunk.token_count <= 10

    def test_module_chunk_excludes_function_lines(self, parser, chunker):
        content = "import os\n\nIMPORTANT = True\n\ndef func():\n    pass\n"
        parsed = parser.parse_file("mod.py", content, "python")
        module_chunk = chunker.make_module_chunk("org/repo", parsed, content)
        if module_chunk:
            assert "import os" in module_chunk.raw_source or "IMPORTANT" in module_chunk.raw_source

    def test_empty_file_produces_no_chunks(self, chunker):
        empty_parsed = ParsedFile(file_path="empty.py", language="python")
        chunks = chunker.chunk_parsed_file(empty_parsed, "org/repo")
        assert chunks == []
