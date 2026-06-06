EXTENSION_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".md": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sh": "bash",
    ".sql": "sql",
}

PARSEABLE_LANGUAGES = {"python", "javascript", "typescript"}

SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", "dist", "build",
    ".next", ".venv", "venv", "env", "coverage", ".pytest_cache",
}

SKIP_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".woff",
    ".woff2", ".ttf", ".eot", ".mp4", ".mp3", ".zip", ".tar",
    ".gz", ".lock", ".map",
}


def detect_language(file_path: str) -> str:
    from pathlib import Path
    ext = Path(file_path).suffix.lower()
    return EXTENSION_MAP.get(ext, "unknown")


def is_parseable(language: str) -> bool:
    return language in PARSEABLE_LANGUAGES


def should_skip_path(file_path: str) -> bool:
    from pathlib import Path
    parts = Path(file_path).parts
    if any(part in SKIP_DIRS for part in parts):
        return True
    if Path(file_path).suffix.lower() in SKIP_EXTENSIONS:
        return True
    return False
