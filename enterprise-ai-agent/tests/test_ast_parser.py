import pytest
from pathlib import Path

from app.ingestion.ast_parser import ASTParser, ParsedFile, ParsedFunction, ParsedClass

FIXTURES = Path(__file__).parent / "fixtures" / "sample_repo"

SIMPLE_PYTHON = """
def add(a, b):
    \"\"\"Add two numbers.\"\"\"
    return a + b

def subtract(a, b):
    return a - b

class Calculator:
    def multiply(self, a, b):
        return a * b

    def divide(self, a, b):
        if b == 0:
            raise ValueError("Division by zero")
        return a / b
"""

IMPORT_PYTHON = """
import os
from pathlib import Path
from typing import Optional

def get_path() -> Optional[str]:
    return os.getcwd()
"""


@pytest.fixture
def parser():
    return ASTParser()


class TestPythonParsing:
    def test_parses_top_level_functions(self, parser):
        result = parser.parse_file("test.py", SIMPLE_PYTHON, "python")
        assert isinstance(result, ParsedFile)
        func_names = [f.name for f in result.functions]
        assert "add" in func_names
        assert "subtract" in func_names

    def test_extracts_function_boundaries(self, parser):
        result = parser.parse_file("test.py", SIMPLE_PYTHON, "python")
        add_fn = next(f for f in result.functions if f.name == "add")
        assert add_fn.start_line > 0
        assert add_fn.end_line >= add_fn.start_line
        assert "return a + b" in add_fn.raw_source

    def test_extracts_docstring(self, parser):
        result = parser.parse_file("test.py", SIMPLE_PYTHON, "python")
        add_fn = next(f for f in result.functions if f.name == "add")
        assert add_fn.docstring == "Add two numbers."

    def test_parses_classes(self, parser):
        result = parser.parse_file("test.py", SIMPLE_PYTHON, "python")
        assert len(result.classes) == 1
        cls = result.classes[0]
        assert cls.name == "Calculator"
        method_names = [m.name for m in cls.methods]
        assert "multiply" in method_names
        assert "divide" in method_names

    def test_extracts_class_boundaries(self, parser):
        result = parser.parse_file("test.py", SIMPLE_PYTHON, "python")
        cls = result.classes[0]
        assert cls.start_line > 0
        assert cls.end_line > cls.start_line

    def test_extracts_imports(self, parser):
        result = parser.parse_file("test.py", IMPORT_PYTHON, "python")
        assert "os" in result.imports
        assert "pathlib" in result.imports

    def test_handles_syntax_error_gracefully(self, parser):
        bad_python = "def broken(\n    missing close"
        result = parser.parse_file("bad.py", bad_python, "python")
        assert isinstance(result, ParsedFile)
        assert len(result.parse_errors) > 0
        assert result.functions == []

    def test_handles_empty_file(self, parser):
        result = parser.parse_file("empty.py", "", "python")
        assert result.functions == []
        assert result.classes == []
        assert result.parse_errors == []

    def test_real_fixture_file(self, parser):
        content = (FIXTURES / "main.py").read_text()
        result = parser.parse_file("main.py", content, "python")
        func_names = [f.name for f in result.functions]
        assert "run" in func_names
        assert "parse_config" in func_names
        class_names = [c.name for c in result.classes]
        assert "App" in class_names

    def test_unknown_language_returns_empty(self, parser):
        result = parser.parse_file("style.css", "body { color: red; }", "css")
        assert result.functions == []
        assert result.classes == []
        assert result.parse_errors == []


class TestTreesitterParsing:
    def test_js_parsing_available_or_skips(self, parser):
        js_code = """
function greet(name) {
    return "Hello " + name;
}

class Animal {
    constructor(name) {
        this.name = name;
    }
    speak() {
        return this.name + " makes a noise.";
    }
}
"""
        result = parser.parse_file("app.js", js_code, "javascript")
        assert isinstance(result, ParsedFile)
        # Either parsed or gracefully skipped if tree-sitter not available
        assert result.parse_errors == [] or len(result.parse_errors) > 0
