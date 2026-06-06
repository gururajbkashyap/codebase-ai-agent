import ast
import json
from dataclasses import dataclass, field

import networkx as nx

from app.agent.claude_client import ClaudeClient
from app.analysis.secret_scanner import scan_for_secrets
from app.storage.supabase_client import SupabaseClient
from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class BugFinding:
    file_path: str
    start_line: int
    end_line: int
    bug_type: str      # "secret" | "unhandled_exception" | "dead_code" | "circular_dep" | "ai_detected"
    severity: str      # "critical" | "high" | "medium" | "low"
    title: str
    description: str
    suggested_fix: str
    chunk_name: str = ""


@dataclass
class ScanResult:
    repo_full_name: str
    total_findings: int
    findings: list[BugFinding] = field(default_factory=list)
    files_scanned: int = 0
    status: str = "completed"
    error: str = ""


# ── Static analysis (no AI needed) ──────────────────────────────────────────

def detect_unhandled_exceptions(file_path: str, content: str) -> list[BugFinding]:
    findings = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            # bare except: or except Exception: with empty body (just pass)
            if node.type is None:
                findings.append(BugFinding(
                    file_path=file_path,
                    start_line=node.lineno,
                    end_line=node.lineno,
                    bug_type="unhandled_exception",
                    severity="medium",
                    title="Bare except clause",
                    description="Bare `except:` catches all exceptions including SystemExit and KeyboardInterrupt.",
                    suggested_fix="Use `except Exception as e:` and log the error.",
                ))
            elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                findings.append(BugFinding(
                    file_path=file_path,
                    start_line=node.lineno,
                    end_line=node.lineno,
                    bug_type="unhandled_exception",
                    severity="medium",
                    title="Silenced exception (pass in except block)",
                    description="Exception is caught and silently ignored with `pass`.",
                    suggested_fix="Log the exception or handle it appropriately.",
                ))
    return findings


def detect_dead_code(file_path: str, content: str) -> list[BugFinding]:
    findings = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return findings

    defined_functions: dict[str, int] = {}
    called_functions: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") and not node.name.startswith("test_"):
                defined_functions[node.name] = node.lineno
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called_functions.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called_functions.add(node.func.attr)

    for name, lineno in defined_functions.items():
        if name not in called_functions and name not in ("main", "__init__", "__str__", "__repr__"):
            findings.append(BugFinding(
                file_path=file_path,
                start_line=lineno,
                end_line=lineno,
                bug_type="dead_code",
                severity="low",
                title=f"Potentially unused function: `{name}`",
                description=f"Function `{name}` is defined but never called within this file.",
                suggested_fix="Remove if unused, or verify it is called from another module.",
            ))
    return findings


def detect_circular_dependencies(graph_data: dict) -> list[BugFinding]:
    if not graph_data:
        return []
    try:
        graph: nx.DiGraph = nx.node_link_graph(graph_data)
        cycles = list(nx.simple_cycles(graph))
    except Exception:
        return []

    findings = []
    for cycle in cycles[:20]:  # cap
        cycle_str = " → ".join(cycle) + f" → {cycle[0]}"
        findings.append(BugFinding(
            file_path=cycle[0],
            start_line=0,
            end_line=0,
            bug_type="circular_dep",
            severity="high",
            title=f"Circular dependency: {cycle[0].split('/')[-1]}",
            description=f"Circular import detected: {cycle_str}",
            suggested_fix="Refactor to break the cycle — extract shared code into a separate module.",
        ))
    return findings


# ── AI-powered analysis ──────────────────────────────────────────────────────

class AIBugAnalyzer:
    """Uses Claude to find nuanced bugs in code chunks."""

    def __init__(self, claude: ClaudeClient):
        self.claude = claude

    async def analyze_chunk(self, chunk: dict) -> list[BugFinding]:
        system = (
            "You are a senior software engineer performing a security and quality code review. "
            "Analyze the provided code and identify real bugs, not style issues. "
            "Focus on: logic errors, null pointer risks, race conditions, SQL injection, "
            "missing input validation, resource leaks, incorrect error handling. "
            "Respond ONLY with a JSON array. Each item must have: "
            '{"title": str, "severity": "critical"|"high"|"medium"|"low", '
            '"description": str, "suggested_fix": str, "line_hint": int}. '
            "If no bugs found, return an empty array []."
        )

        messages = [{"role": "user", "content": f"Review this code:\n\n```{chunk.get('language','')}\n{chunk['raw_source']}\n```"}]

        try:
            response = await self.claude.complete(system, messages, max_tokens=1024)
            # Extract JSON from response
            text = response.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            raw_findings = json.loads(text)
        except Exception as e:
            logger.warning(f"AI analysis failed for {chunk.get('file_path')}: {e}")
            return []

        findings = []
        for f in raw_findings:
            if not isinstance(f, dict):
                continue
            findings.append(BugFinding(
                file_path=chunk["file_path"],
                start_line=chunk.get("start_line", 0) + f.get("line_hint", 0),
                end_line=chunk.get("end_line", 0),
                bug_type="ai_detected",
                severity=f.get("severity", "medium"),
                title=f.get("title", "Issue detected"),
                description=f.get("description", ""),
                suggested_fix=f.get("suggested_fix", ""),
                chunk_name=chunk.get("name", ""),
            ))
        return findings


# ── Full scan orchestrator ────────────────────────────────────────────────────

class BugDetectionPipeline:
    def __init__(self, claude: ClaudeClient, supabase: SupabaseClient, redis: RedisClient):
        self.ai_analyzer = AIBugAnalyzer(claude)
        self.supabase = supabase
        self.redis = redis

    async def scan_repo(self, repo_full_name: str) -> ScanResult:
        all_findings: list[BugFinding] = []

        # 1. Circular dependency detection
        graph_data = self.redis.get_graph(repo_full_name)
        all_findings.extend(detect_circular_dependencies(graph_data))

        # 2. Fetch all chunks for this repo
        chunks = self._get_all_chunks(repo_full_name)
        files_seen: set[str] = set()
        file_contents: dict[str, str] = {}

        # Group chunks by file for static analysis
        for chunk in chunks:
            files_seen.add(chunk["file_path"])
            if chunk["file_path"] not in file_contents:
                file_contents[chunk["file_path"]] = chunk["raw_source"]
            else:
                file_contents[chunk["file_path"]] += "\n" + chunk["raw_source"]

        # 3. Static analysis per file
        for file_path, content in file_contents.items():
            all_findings.extend(scan_for_secrets(file_path, content))
            if file_path.endswith(".py"):
                all_findings.extend(detect_unhandled_exceptions(file_path, content))
                all_findings.extend(detect_dead_code(file_path, content))

        # 4. AI-powered analysis on function/method chunks (cap at 30 to control cost)
        ai_targets = [
            c for c in chunks
            if c.get("chunk_type") in ("function", "method") and c.get("language") == "python"
        ][:30]

        for chunk in ai_targets:
            findings = await self.ai_analyzer.analyze_chunk(chunk)
            all_findings.extend(findings)

        return ScanResult(
            repo_full_name=repo_full_name,
            total_findings=len(all_findings),
            findings=all_findings,
            files_scanned=len(files_seen),
            status="completed",
        )

    def _get_all_chunks(self, repo_full_name: str) -> list[dict]:
        result = (
            self.supabase.client.table("code_chunks")
            .select("chunk_id,file_path,language,chunk_type,name,start_line,end_line,raw_source")
            .eq("repo_full_name", repo_full_name)
            .execute()
        )
        return result.data or []
