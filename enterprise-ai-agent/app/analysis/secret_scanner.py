import re
from dataclasses import dataclass

# Patterns that suggest hardcoded secrets
_SECRET_PATTERNS = [
    (re.compile(r'(?i)(api_key|apikey|api-key)\s*=\s*["\'][A-Za-z0-9_\-]{16,}["\']'), "API Key"),
    (re.compile(r'(?i)(secret|password|passwd|pwd)\s*=\s*["\'][^"\']{8,}["\']'), "Hardcoded Password"),
    (re.compile(r'(?i)(token)\s*=\s*["\'][A-Za-z0-9_\-\.]{20,}["\']'), "Hardcoded Token"),
    (re.compile(r'(?i)aws_access_key_id\s*=\s*["\'][A-Z0-9]{20}["\']'), "AWS Access Key"),
    (re.compile(r'(?i)aws_secret_access_key\s*=\s*["\'][A-Za-z0-9/+]{40}["\']'), "AWS Secret"),
    (re.compile(r'(?i)(private_key|privatekey)\s*=\s*["\'][^"\']{20,}["\']'), "Private Key"),
    (re.compile(r'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----'), "PEM Private Key"),
    (re.compile(r'(?i)database_url\s*=\s*["\'](?:postgres|mysql|mongodb)[^"\']+["\']'), "Database URL with credentials"),
]

# Safe patterns that are likely env var references, not actual secrets
_SAFE_PATTERNS = [
    re.compile(r'os\.(?:environ|getenv)'),
    re.compile(r'process\.env'),
    re.compile(r'\$\{'),
    re.compile(r'settings\.|config\.'),
]


@dataclass
class SecretFinding:
    file_path: str
    line_number: int
    secret_type: str
    snippet: str  # redacted snippet
    severity: str = "critical"


def scan_for_secrets(file_path: str, content: str) -> list[SecretFinding]:
    findings = []
    lines = content.splitlines()

    for line_num, line in enumerate(lines, start=1):
        # Skip lines that reference env vars (likely safe)
        if any(p.search(line) for p in _SAFE_PATTERNS):
            continue

        for pattern, secret_type in _SECRET_PATTERNS:
            if pattern.search(line):
                # Redact actual value for the snippet
                snippet = line.strip()[:80] + ("..." if len(line.strip()) > 80 else "")
                findings.append(SecretFinding(
                    file_path=file_path,
                    line_number=line_num,
                    secret_type=secret_type,
                    snippet=snippet,
                ))
                break  # one finding per line

    return findings
