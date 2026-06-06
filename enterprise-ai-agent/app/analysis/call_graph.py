import ast
from dataclasses import dataclass, field

import networkx as nx

from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class FunctionCall:
    caller: str       # "ClassName.method_name" or "function_name"
    callee: str       # function/method being called
    line: int


@dataclass
class CallGraphResult:
    repo_full_name: str
    file_path: str
    calls: list[FunctionCall] = field(default_factory=list)


class CallGraphExtractor:
    """Extracts function-level call graphs from parsed Python ASTs."""

    def extract_from_python(self, file_path: str, content: str) -> CallGraphResult:
        result = CallGraphResult(repo_full_name="", file_path=file_path)
        try:
            tree = ast.parse(content, filename=file_path)
        except SyntaxError:
            return result

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                caller_name = node.name
                # Check if inside a class
                for call_node in ast.walk(node):
                    if isinstance(call_node, ast.Call):
                        callee = self._resolve_call(call_node)
                        if callee:
                            result.calls.append(FunctionCall(
                                caller=caller_name,
                                callee=callee,
                                line=call_node.lineno,
                            ))
        return result

    @staticmethod
    def _resolve_call(node: ast.Call) -> str | None:
        if isinstance(node.func, ast.Name):
            return node.func.id
        if isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                return f"{node.func.value.id}.{node.func.attr}"
            return node.func.attr
        return None


class RepoCallGraph:
    """Builds a repo-wide function call graph across all files."""

    def __init__(self):
        self.graph: nx.DiGraph = nx.DiGraph()
        self._extractor = CallGraphExtractor()

    def add_file(self, file_path: str, content: str, language: str) -> None:
        if language != "python":
            return  # JS/TS call graph is Phase 3+ enhancement
        result = self._extractor.extract_from_python(file_path, content)
        for call in result.calls:
            caller_node = f"{file_path}::{call.caller}"
            callee_node = call.callee
            self.graph.add_node(caller_node, file=file_path, name=call.caller)
            self.graph.add_edge(caller_node, callee_node, line=call.line)

    def serialize(self) -> dict:
        return nx.node_link_data(self.graph)

    def get_callers_of(self, function_name: str) -> list[str]:
        """Return all callers of a given function."""
        matches = [n for n in self.graph.nodes if function_name in n]
        callers = []
        for node in matches:
            callers.extend(list(self.graph.predecessors(node)))
        return callers

    def get_calls_by(self, function_name: str) -> list[str]:
        """Return all functions called by a given function."""
        matches = [n for n in self.graph.nodes if function_name in n]
        callees = []
        for node in matches:
            callees.extend(list(self.graph.successors(node)))
        return callees

    def find_circular_calls(self) -> list[list[str]]:
        try:
            return list(nx.simple_cycles(self.graph))
        except Exception:
            return []

    def to_vis_format(self) -> dict:
        """Return nodes + edges in format suitable for pyvis/d3."""
        nodes = []
        for node, data in self.graph.nodes(data=True):
            nodes.append({
                "id": node,
                "label": data.get("name", node.split("::")[-1]),
                "file": data.get("file", ""),
                "group": data.get("file", "unknown"),
            })
        edges = []
        for src, dst, data in self.graph.edges(data=True):
            edges.append({"from": src, "to": dst, "line": data.get("line", 0)})
        return {"nodes": nodes, "edges": edges}
