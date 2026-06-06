import re
from dataclasses import dataclass, field

from app.utils.language_detect import detect_language


@dataclass
class FileMetadata:
    file_path: str
    repo_full_name: str
    language: str
    size_bytes: int
    sha: str
    raw_imports: list[str] = field(default_factory=list)
    top_level_names: list[str] = field(default_factory=list)
    function_names: list[str] = field(default_factory=list)
    class_names: list[str] = field(default_factory=list)


_PY_IMPORT_RE = re.compile(r"^(?:from\s+\S+\s+import|import\s+\S+)", re.MULTILINE)
_PY_DEF_RE = re.compile(r"^def\s+(\w+)", re.MULTILINE)
_PY_CLASS_RE = re.compile(r"^class\s+(\w+)", re.MULTILINE)

_JS_IMPORT_RE = re.compile(r"^(?:import\s+.+from\s+['\"]|const\s+\w+\s*=\s*require\s*\()", re.MULTILINE)
_JS_FUNC_RE = re.compile(r"^(?:function\s+(\w+)|(?:export\s+)?(?:async\s+)?function\s+(\w+))", re.MULTILINE)
_JS_CLASS_RE = re.compile(r"^(?:export\s+)?class\s+(\w+)", re.MULTILINE)


def extract_file_metadata(
    file_path: str,
    content: str,
    sha: str,
    repo_full_name: str,
) -> FileMetadata:
    language = detect_language(file_path)

    if language == "python":
        raw_imports = _PY_IMPORT_RE.findall(content)
        function_names = _PY_DEF_RE.findall(content)
        class_names = _PY_CLASS_RE.findall(content)
    elif language in ("javascript", "typescript"):
        raw_imports = _JS_IMPORT_RE.findall(content)
        func_matches = _JS_FUNC_RE.findall(content)
        function_names = [m[0] or m[1] for m in func_matches if m[0] or m[1]]
        class_names = _JS_CLASS_RE.findall(content)
    else:
        raw_imports = []
        function_names = []
        class_names = []

    return FileMetadata(
        file_path=file_path,
        repo_full_name=repo_full_name,
        language=language,
        size_bytes=len(content.encode("utf-8")),
        sha=sha,
        raw_imports=raw_imports,
        top_level_names=function_names + class_names,
        function_names=function_names,
        class_names=class_names,
    )
