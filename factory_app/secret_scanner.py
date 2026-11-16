from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

_IS_JUNCTION = getattr(os.path, "isjunction", lambda _path: False)

_SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
}
_BINARY_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".zip",
    ".pdf",
    ".pyc",
    ".pyd",
    ".exe",
    ".dll",
    ".whl",
}
_PLACEHOLDER_MARKERS = (
    "<paste",
    "example",
    "placeholder",
    "redacted",
    "your-key",
    "your_api_key",
    "dummy",
)

_GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z\-_]{35}")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_GITHUB_TOKEN_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{36,}\b")
_BEARER_TOKEN_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*")
_URL_SECRET_RE = re.compile(r"(?i)([?&](?:key|api_key|access_token)=)([^&\s'\"]+)")
_ASSIGNMENT_RE = re.compile(
    r"(?i)(['\"]?)"
    r"(GOOGLE_API_KEY|GEMINI_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|"
    r"[A-Z0-9_]+(?:_API_KEY|_SECRET|_TOKEN|_ACCESS_KEY|_PRIVATE_KEY|_SIGNING_KEY))"
    r"\1\s*([:=])\s*(['\"]?)([A-Za-z0-9\-._~+/]{16,})\4"
)

_SENSITIVE_ENV_SUFFIXES = (
    "_API_KEY",
    "_SECRET",
    "_TOKEN",
    "_PASSWORD",
    "_CREDENTIAL",
    "_ACCESS_KEY",
    "_PRIVATE_KEY",
    "_SIGNING_KEY",
)
_SENSITIVE_ENV_EXACT = {
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
}


def is_symlink_or_junction(path: Path) -> bool:
    """Return True if path is a symbolic link or Windows NTFS junction."""
    return path.is_symlink() or bool(_IS_JUNCTION(path))


def is_sensitive_env_name(name: str) -> bool:
    """Return True if an environment variable name can hold credentials."""
    upper = name.upper()
    return upper in _SENSITIVE_ENV_EXACT or upper.endswith(_SENSITIVE_ENV_SUFFIXES)


def scrubbed_subprocess_env() -> dict[str, str]:
    """Return a copy of os.environ stripped of API keys, tokens, and secrets."""
    return {k: v for k, v in os.environ.items() if not is_sensitive_env_name(k)}


def _is_placeholder(value: str) -> bool:
    lower = value.lower()
    if any(marker in lower for marker in _PLACEHOLDER_MARKERS):
        return True
    if set(value) <= {"x", "X", "*", ".", "-", "_"}:
        return True
    return False


def redact_secrets(text: str) -> str:
    """Redact known credential patterns, URL params, and active env secrets from text."""
    if not text:
        return text

    redacted = text
    for key, value in os.environ.items():
        if value and len(value) >= 8 and is_sensitive_env_name(key):
            redacted = redacted.replace(value, "[REDACTED]")

    redacted = _GOOGLE_KEY_RE.sub("[REDACTED:GOOGLE_API_KEY]", redacted)
    redacted = _PRIVATE_KEY_RE.sub("[REDACTED:PRIVATE_KEY]", redacted)
    redacted = _GITHUB_TOKEN_RE.sub("[REDACTED:GITHUB_TOKEN]", redacted)
    redacted = _BEARER_TOKEN_RE.sub("Bearer [REDACTED]", redacted)
    redacted = _URL_SECRET_RE.sub(r"\1[REDACTED]", redacted)

    def _mask_assignment(match: re.Match[str]) -> str:
        key_quote, var_name, sep, val_quote, val = match.groups()
        if _is_placeholder(val):
            return match.group(0)
        if sep == ":" and key_quote:
            return f'{key_quote}{var_name}{key_quote}: {val_quote}[REDACTED]{val_quote}'
        return f"{var_name}=[REDACTED]"

    return _ASSIGNMENT_RE.sub(_mask_assignment, redacted)


def _is_forbidden_env_path(rel_posix: str) -> bool:
    name = Path(rel_posix).name
    return (name == ".env" or name.startswith(".env.")) and name != ".env.example"


def _git_file_list(root: Path, args: list[str]) -> list[str] | None:
    git_bin = shutil.which("git")
    if git_bin is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603 - resolved git executable and static argv list
            [git_bin, "-C", str(root), *args],
            text=False,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    raw_items = [item for item in completed.stdout.split(b"\x00") if item]
    return [item.decode("utf-8", errors="replace").replace("\\", "/") for item in raw_items]


def _collect_target_files(root: Path) -> tuple[set[str], list[Path]]:
    tracked = _git_file_list(root, ["ls-files", "-z"])
    untracked = _git_file_list(root, ["ls-files", "--others", "--exclude-standard", "-z"])

    tracked_set: set[str] = set(tracked or [])
    candidate_rel: set[str] = set(tracked_set)
    if untracked is not None:
        candidate_rel.update(untracked)

    if tracked is None:
        for path in root.rglob("*"):
            if is_symlink_or_junction(path) or not path.is_file():
                continue
            rel = path.relative_to(root)
            if any(part in _SKIP_DIRS for part in rel.parts):
                continue
            rel_posix = rel.as_posix()
            if _is_forbidden_env_path(rel_posix):
                continue
            candidate_rel.add(rel_posix)

    runs_dir = root / "runs"
    if runs_dir.is_dir() and not is_symlink_or_junction(runs_dir):
        for path in runs_dir.rglob("*"):
            if path.is_file() and not is_symlink_or_junction(path):
                candidate_rel.add(path.relative_to(root).as_posix())

    files: list[Path] = []
    for rel_posix in sorted(candidate_rel):
        path = root / rel_posix
        if not path.is_file() or is_symlink_or_junction(path):
            continue
        if any(part in _SKIP_DIRS for part in Path(rel_posix).parts):
            continue
        if path.suffix.lower() in _BINARY_SUFFIXES:
            continue
        files.append(path)
    return tracked_set, files


def _scan_line(rel_posix: str, line_no: int, line: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for rule_id, pattern in (
        ("GOOGLE_API_KEY", _GOOGLE_KEY_RE),
        ("PRIVATE_KEY", _PRIVATE_KEY_RE),
        ("GITHUB_TOKEN", _GITHUB_TOKEN_RE),
        ("BEARER_TOKEN", _BEARER_TOKEN_RE),
    ):
        match = pattern.search(line)
        if match:
            token = match.group(0)
            preview = f"{token[:4]}...[REDACTED]" if len(token) > 8 else "[REDACTED]"
            hits.append({"file": rel_posix, "line": line_no, "rule": rule_id, "preview": preview})

    url_match = _URL_SECRET_RE.search(line)
    if url_match and not _is_placeholder(url_match.group(2)):
        hits.append(
            {
                "file": rel_posix,
                "line": line_no,
                "rule": "URL_QUERY_SECRET",
                "preview": f"{url_match.group(1)}[REDACTED]",
            }
        )

    assign_match = _ASSIGNMENT_RE.search(line)
    if assign_match and not _is_placeholder(assign_match.group(5)):
        hits.append(
            {
                "file": rel_posix,
                "line": line_no,
                "rule": "SECRET_ASSIGNMENT",
                "preview": f"{assign_match.group(2)}=[REDACTED]",
            }
        )
    return hits


def scan_repository_secrets(root: Path | None = None) -> dict[str, Any]:
    """Scan tracked files, non-ignored files, and runs/ for leaked secrets or tracked .env*."""
    base = (root or REPO_ROOT).resolve()
    tracked_set, files = _collect_target_files(base)
    findings: list[dict[str, Any]] = []

    for rel_posix in sorted(tracked_set):
        if _is_forbidden_env_path(rel_posix):
            findings.append(
                {
                    "file": rel_posix,
                    "line": 0,
                    "rule": "TRACKED_ENV_FILE",
                    "preview": ".env* must stay untracked",
                }
            )

    for path in files:
        rel_posix = path.relative_to(base).as_posix()
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(content.splitlines(), start=1):
            findings.extend(_scan_line(rel_posix, line_no, line))

    return {
        "ok": len(findings) == 0,
        "files_scanned": len(files),
        "findings": findings,
    }


def main() -> int:
    """CLI entrypoint for deterministic secret scanning."""
    report = scan_repository_secrets()
    if report["ok"]:
        print(f"SCAN_SECRETS: PASS ({report['files_scanned']} files scanned, 0 findings)")
        return 0
    print(f"SCAN_SECRETS: FAIL ({len(report['findings'])} finding(s))")
    for item in report["findings"]:
        print(f" - {item['file']}:{item['line']} [{item['rule']}] {item['preview']}")
    return 1
