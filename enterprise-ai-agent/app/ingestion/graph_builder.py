import re
from pathlib import Path

import networkx as nx

from app.ingestion.ast_parser import ParsedFile
from app.utils.logger import get_logger

logger = get_logger(__name__)

_RELATIVE_RE = re.compile(r"^\.{1,2}/")


class ImportGraphBuilder:
    def __init__(self):
        self.graph: nx.DiGraph = nx.DiGraph()
        self._repo_files: set[str] = set()

    def add_file(self, parsed_file: ParsedFile) -> None:
        path = parsed_file.file_path
        self._repo_files.add(path)
        self.graph.add_node(
            path,
            language=parsed_file.language,
            function_count=len(parsed_file.functions),
            class_count=len(parsed_file.classes),
        )
        for imp in parsed_file.imports:
            target = self._resolve_import(path, imp)
            if target:
                self.graph.add_edge(path, target)

    def _resolve_import(self, source_path: str, import_str: str) -> str | None:
        if not import_str:
            return None

        source_dir = str(Path(source_path).parent)

        # Python relative import: ".utils" → "src/utils.py"
        if import_str.startswith("."):
            dots = len(import_str) - len(import_str.lstrip("."))
            module_part = import_str.lstrip(".")
            base = source_dir
            for _ in range(dots - 1):
                base = str(Path(base).parent)
            candidate = str(Path(base) / module_part.replace(".", "/"))
            return self._match_file(candidate)

        # JS/TS relative import: "./components/Button"
        if import_str.startswith("./") or import_str.startswith("../"):
            candidate = str(Path(source_dir) / import_str)
            return self._match_file(candidate)

        # Absolute intra-repo Python module: "app.utils" or "utils"
        candidate = import_str.replace(".", "/")
        return self._match_file(candidate)

    def _match_file(self, candidate: str) -> str | None:
        candidate = candidate.replace("\\", "/")
        for ext in ("", ".py", ".js", ".ts", ".jsx", ".tsx", "/index.js", "/index.ts"):
            full = candidate + ext
            # Normalize for matching
            if full in self._repo_files or full.lstrip("./") in self._repo_files:
                return full
        return None

    def build(self, parsed_files: list[ParsedFile]) -> nx.DiGraph:
        for pf in parsed_files:
            self.add_file(pf)
        logger.info(
            f"Import graph: {self.graph.number_of_nodes()} nodes, "
            f"{self.graph.number_of_edges()} edges"
        )
        return self.graph

    def serialize(self) -> dict:
        return nx.node_link_data(self.graph)

    def get_dependents(self, file_path: str) -> list[str]:
        if file_path not in self.graph:
            return []
        return list(self.graph.predecessors(file_path))

    def get_dependencies(self, file_path: str) -> list[str]:
        if file_path not in self.graph:
            return []
        return list(self.graph.successors(file_path))

    def find_circular_dependencies(self) -> list[list[str]]:
        try:
            return list(nx.simple_cycles(self.graph))
        except Exception:
            return []
