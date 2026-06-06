import json
from dataclasses import dataclass, field

from app.agent.claude_client import ClaudeClient
from app.storage.supabase_client import SupabaseClient
from app.ingestion.embedder import Embedder
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class PRComment:
    path: str           # file path in the PR
    line: int           # line number in the diff
    body: str           # comment text
    severity: str       # "critical" | "high" | "medium" | "low"


@dataclass
class PRReviewResult:
    pr_number: int
    repo_full_name: str
    comments: list[PRComment] = field(default_factory=list)
    summary: str = ""


class PRReviewer:
    def __init__(self, claude: ClaudeClient, supabase: SupabaseClient, embedder: Embedder):
        self.claude = claude
        self.supabase = supabase
        self.embedder = embedder

    async def review_pr(
        self,
        repo_full_name: str,
        pr_number: int,
        diff_files: list[dict],
    ) -> PRReviewResult:
        """
        diff_files: list of {filename, patch, additions, deletions, status}
        from GitHub API /pulls/{pr_number}/files
        """
        all_comments: list[PRComment] = []

        for diff_file in diff_files:
            filename = diff_file.get("filename", "")
            patch = diff_file.get("patch", "")
            if not patch:
                continue

            # Retrieve context from the vector store for this file
            context_chunks = await self._get_file_context(repo_full_name, filename)

            comments = await self._review_file_diff(
                filename=filename,
                patch=patch,
                context_chunks=context_chunks,
                repo_full_name=repo_full_name,
            )
            all_comments.extend(comments)

        # Generate PR-level summary
        summary = await self._generate_summary(diff_files, all_comments)

        return PRReviewResult(
            pr_number=pr_number,
            repo_full_name=repo_full_name,
            comments=all_comments,
            summary=summary,
        )

    async def _review_file_diff(
        self,
        filename: str,
        patch: str,
        context_chunks: list[dict],
        repo_full_name: str,
    ) -> list[PRComment]:
        context_text = "\n\n".join(
            f"// {c['context_header']}\n{c['raw_source']}"
            for c in context_chunks[:4]
        )

        system = (
            "You are an expert code reviewer. You will review a git diff and provide "
            "inline comments for real issues only — not style preferences. "
            "Focus on: logic errors, null/undefined access, missing error handling, "
            "security issues (injection, exposed secrets), naming inconsistencies with "
            "the existing codebase context, performance regressions.\n\n"
            "Respond ONLY with a JSON array. Each item: "
            '{"line": int (line number in the diff, use + lines only), '
            '"severity": "critical"|"high"|"medium"|"low", '
            '"comment": "concise actionable review comment"}. '
            "Return [] if no issues found."
        )

        user_content = (
            f"File: {filename}\n\n"
            f"Existing codebase context:\n```\n{context_text}\n```\n\n"
            f"Diff:\n```diff\n{patch[:3000]}\n```"
        )

        try:
            response = await self.claude.complete(
                system,
                [{"role": "user", "content": user_content}],
                max_tokens=1024,
            )
            text = response.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            raw = json.loads(text)
        except Exception as e:
            logger.warning(f"PR review failed for {filename}: {e}")
            return []

        comments = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            comments.append(PRComment(
                path=filename,
                line=item.get("line", 1),
                body=f"**[{item.get('severity','medium').upper()}]** {item.get('comment','')}",
                severity=item.get("severity", "medium"),
            ))
        return comments

    async def _get_file_context(self, repo_full_name: str, filename: str) -> list[dict]:
        return self.supabase.get_chunks_by_file(repo_full_name, filename)[:5]

    async def _generate_summary(self, diff_files: list[dict], comments: list[PRComment]) -> str:
        files_changed = [f["filename"] for f in diff_files]
        critical = [c for c in comments if c.severity == "critical"]
        high = [c for c in comments if c.severity == "high"]

        summary_parts = [f"**Files changed:** {', '.join(files_changed[:5])}"]
        if len(files_changed) > 5:
            summary_parts[0] += f" +{len(files_changed) - 5} more"
        summary_parts.append(f"**Issues found:** {len(comments)} total")
        if critical:
            summary_parts.append(f"🔴 **{len(critical)} critical** issues require attention")
        if high:
            summary_parts.append(f"🟠 **{len(high)} high severity** issues found")
        if not comments:
            summary_parts.append("✅ No significant issues detected")

        return "\n".join(summary_parts)
