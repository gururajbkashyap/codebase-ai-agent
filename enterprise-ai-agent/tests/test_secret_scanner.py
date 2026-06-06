import pytest
from app.analysis.secret_scanner import scan_for_secrets

CLEAN_CODE = """
import os

API_KEY = os.environ.get("API_KEY")
DB_PASSWORD = os.getenv("DB_PASSWORD")

def connect():
    token = settings.auth_token
    return token
"""

DIRTY_CODE = """
API_KEY = "sk-abcdef1234567890abcdef"
DB_PASSWORD = "supersecretpassword123"
AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
"""

MIXED_CODE = """
# Safe
import os
GOOD_KEY = os.environ.get("API_KEY")

# Bad
BAD_TOKEN = "ghp_realtoken1234567890abcdef1234"
"""


class TestSecretScanner:
    def test_clean_code_returns_no_findings(self):
        findings = scan_for_secrets("app/config.py", CLEAN_CODE)
        assert findings == []

    def test_detects_hardcoded_api_key(self):
        findings = scan_for_secrets("app/config.py", DIRTY_CODE)
        types = [f.secret_type for f in findings]
        assert any("API Key" in t or "Password" in t or "AWS" in t for t in types)

    def test_ignores_env_var_references(self):
        safe_code = 'API_KEY = os.environ.get("API_KEY")\n'
        findings = scan_for_secrets("config.py", safe_code)
        assert findings == []

    def test_reports_correct_file_path(self):
        findings = scan_for_secrets("src/secrets.py", DIRTY_CODE)
        for f in findings:
            assert f.file_path == "src/secrets.py"

    def test_reports_line_number(self):
        findings = scan_for_secrets("app/config.py", DIRTY_CODE)
        for f in findings:
            assert f.line_number > 0

    def test_mixed_code_only_flags_bad_lines(self):
        findings = scan_for_secrets("app/mixed.py", MIXED_CODE)
        # Should find the hardcoded token, not the os.environ one
        assert len(findings) == 1

    def test_severity_is_critical(self):
        findings = scan_for_secrets("app/config.py", DIRTY_CODE)
        for f in findings:
            assert f.severity == "critical"

    def test_empty_file_returns_no_findings(self):
        assert scan_for_secrets("empty.py", "") == []
