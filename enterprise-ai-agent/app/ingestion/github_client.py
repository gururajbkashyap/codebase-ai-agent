import time
from github import Github, GithubException
from github.Repository import Repository

from app.utils.logger import get_logger
from app.utils.language_detect import should_skip_path

logger = get_logger(__name__)

PARSEABLE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx"}
MAX_FILE_SIZE_BYTES = 512_000  # 500 KB


class GitHubClient:
    def __init__(self, token: str):
        self.github = Github(token)

    def get_repo(self, repo_url: str) -> Repository:
        owner_repo = self._parse_repo_url(repo_url)
        return self.github.get_repo(owner_repo)

    def list_files(self, repo: Repository) -> list[dict]:
        try:
            tree = repo.get_git_tree(sha=repo.default_branch, recursive=True)
        except GithubException as e:
            logger.error(f"Failed to get git tree: {e}")
            raise

        if tree.truncated:
            logger.warning(f"Git tree truncated for {repo.full_name} — repo may be very large")

        files = []
        for item in tree.tree:
            if item.type != "blob":
                continue
            if should_skip_path(item.path):
                continue
            from pathlib import Path
            if Path(item.path).suffix.lower() not in PARSEABLE_EXTENSIONS:
                continue
            if item.size and item.size > MAX_FILE_SIZE_BYTES:
                logger.info(f"Skipping large file: {item.path} ({item.size} bytes)")
                continue
            files.append({"path": item.path, "sha": item.sha, "size": item.size or 0})

        logger.info(f"Found {len(files)} parseable files in {repo.full_name}")
        return files

    def get_file_content(self, repo: Repository, file_path: str) -> str:
        try:
            contents = repo.get_contents(file_path)
            time.sleep(0.05)  # gentle rate limiting
            return contents.decoded_content.decode("utf-8")
        except UnicodeDecodeError:
            logger.warning(f"Binary/non-UTF8 file skipped: {file_path}")
            return ""
        except GithubException as e:
            logger.warning(f"Could not fetch {file_path}: {e}")
            return ""

    def get_repo_metadata(self, repo: Repository) -> dict:
        return {
            "name": repo.name,
            "full_name": repo.full_name,
            "default_branch": repo.default_branch,
            "language": repo.language,
            "stars": repo.stargazers_count,
            "last_pushed_at": repo.pushed_at.isoformat() if repo.pushed_at else None,
        }

    @staticmethod
    def _parse_repo_url(repo_url: str) -> str:
        url = str(repo_url).rstrip("/")
        if "github.com/" in url:
            parts = url.split("github.com/")[-1].split("/")
            return f"{parts[0]}/{parts[1]}"
        return repo_url
