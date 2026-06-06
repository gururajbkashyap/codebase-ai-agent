import ast
from dataclasses import dataclass, field
from typing import Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ParsedFunction:
    name: str
    start_line: int
    end_line: int
    parameters: list[str]
    docstring: Optional[str]
    raw_source: str


@dataclass
class ParsedClass:
    name: str
    start_line: int
    end_line: int
    methods: list[ParsedFunction]
    raw_source: str


@dataclass
class ParsedFile:
    file_path: str
    language: str
    functions: list[ParsedFunction] = field(default_factory=list)
    classes: list[ParsedClass] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)


class ASTParser:
    def __init__(self):
        self._ts_parsers: dict = {}
        self._ts_available = self._init_treesitter()

    def _init_treesitter(self) -> bool:
        try:
            from tree_sitter_languages import get_parser
            self._ts_parsers["javascript"] = get_parser("javascript")
            self._ts_parsers["typescript"] = get_parser("typescript")
            return True
        except Exception as e:
            logger.warning(f"Tree-sitter not available: {e} — JS/TS parsing disabled")
            return False

    def parse_file(self, file_path: str, content: str, language: str) -> ParsedFile:
        if not content.strip():
            return ParsedFile(file_path=file_path, language=language)
        try:
            if language == "python":
                return self._parse_python(file_path, content)
            elif language in ("javascript", "typescript") and self._ts_available:
                return self._parse_with_treesitter(file_path, content, language)
            else:
                return ParsedFile(file_path=file_path, language=language)
        except Exception as e:
            logger.warning(f"Parse error in {file_path}: {e}")
            return ParsedFile(
                file_path=file_path,
                language=language,
                parse_errors=[str(e)],
            )

    def _parse_python(self, file_path: str, content: str) -> ParsedFile:
        lines = content.splitlines()
        try:
            tree = ast.parse(content, filename=file_path)
        except SyntaxError as e:
            return ParsedFile(
                file_path=file_path,
                language="python",
                parse_errors=[f"SyntaxError: {e}"],
            )

        imports = []
        functions = []
        classes = []

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(alias.name)
                else:
                    module = node.module or ""
                    imports.append(module)

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(self._extract_py_function(node, lines))
            elif isinstance(node, ast.ClassDef):
                classes.append(self._extract_py_class(node, lines))

        return ParsedFile(
            file_path=file_path,
            language="python",
            functions=functions,
            classes=classes,
            imports=imports,
        )

    def _extract_py_function(
        self,
        node: ast.FunctionDef,
        lines: list[str],
    ) -> ParsedFunction:
        params = [arg.arg for arg in node.args.args]
        raw = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        return ParsedFunction(
            name=node.name,
            start_line=node.lineno,
            end_line=node.end_lineno,
            parameters=params,
            docstring=ast.get_docstring(node),
            raw_source=raw,
        )

    def _extract_py_class(self, node: ast.ClassDef, lines: list[str]) -> ParsedClass:
        raw = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        methods = []
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(self._extract_py_function(child, lines))
        return ParsedClass(
            name=node.name,
            start_line=node.lineno,
            end_line=node.end_lineno,
            methods=methods,
            raw_source=raw,
        )

    def _parse_with_treesitter(self, file_path: str, content: str, language: str) -> ParsedFile:
        parser = self._ts_parsers[language]
        tree = parser.parse(content.encode("utf-8"))
        lines = content.splitlines()

        functions = []
        classes = []
        imports = []

        def walk(node):
            if node.type in ("import_statement", "import_declaration", "lexical_declaration"):
                imports.append(content[node.start_byte:node.end_byte].split("\n")[0].strip())

            elif node.type in ("function_declaration", "function_definition"):
                fn = self._extract_ts_function(node, lines, content)
                if fn:
                    functions.append(fn)

            elif node.type == "class_declaration":
                cls = self._extract_ts_class(node, lines, content)
                if cls:
                    classes.append(cls)

            for child in node.children:
                walk(child)

        walk(tree.root_node)

        return ParsedFile(
            file_path=file_path,
            language=language,
            functions=functions,
            classes=classes,
            imports=imports,
        )

    def _extract_ts_function(self, node, lines: list[str], content: str) -> Optional[ParsedFunction]:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return None
        name = content[name_node.start_byte:name_node.end_byte]
        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        raw = "\n".join(lines[start_line - 1 : end_line])
        return ParsedFunction(
            name=name,
            start_line=start_line,
            end_line=end_line,
            parameters=[],
            docstring=None,
            raw_source=raw,
        )

    def _extract_ts_class(self, node, lines: list[str], content: str) -> Optional[ParsedClass]:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return None
        name = content[name_node.start_byte:name_node.end_byte]
        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        raw = "\n".join(lines[start_line - 1 : end_line])

        methods = []
        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "method_definition":
                    fn = self._extract_ts_function(child, lines, content)
                    if fn:
                        methods.append(fn)

        return ParsedClass(
            name=name,
            start_line=start_line,
            end_line=end_line,
            methods=methods,
            raw_source=raw,
        )
