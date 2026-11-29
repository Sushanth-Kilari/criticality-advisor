"""Repository secret scanner used by the test suite (audit 4.1).

It scans EVERY non-ignored file, tests included: tracked files from `git ls-files` plus untracked, non-ignored
files, because new work is untracked until the owner commits it. This module must not itself contain a complete
secret-shaped literal, so each pattern is a regular expression with a quantifier or class (these do not match their
own source text) and nothing here is a literal key.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS: dict[str, re.Pattern[str]] = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "GitHub fine-grained token": re.compile(r"github_pat_[A-Za-z0-9_]{50,}"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "OpenAI-style secret key": re.compile(r"\bsk-[A-Za-z0-9]{32,}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".js",
    ".html",
    ".css",
    ".txt",
    ".ini",
    ".toml",
    ".yml",
    ".yaml",
    ".json",
    ".cfg",
    ".lock",
    ".example",
    ".gitignore",
    ".gitattributes",
    "",
}
SKIP_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", "reports"}


@dataclass(frozen=True)
class Finding:
    path: str
    pattern: str
    line: int


def repo_files(root: Path = ROOT) -> list[Path]:
    """Tracked plus untracked-but-not-ignored files; falls back to a directory walk when git is unavailable."""
    try:
        out = subprocess.run(  # noqa: S603 - fixed git arguments, no user input
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
        files = [root / line for line in out.splitlines() if line.strip()]
        if files:
            return sorted({f for f in files if f.is_file()})
    except (OSError, subprocess.SubprocessError):
        pass

    # No git (for example the project was unzipped): honour what .gitignore would. A local `.env` is the user's own, ignored file
    # (the README tells them to create it), so it must not turn the suite red; `.env.example` stays in scope.
    def _ignored_env(p: Path) -> bool:
        return p.name == ".env" or (p.name.startswith(".env.") and p.name != ".env.example")

    return sorted(p for p in root.rglob("*") if p.is_file() and not (set(p.relative_to(root).parts) & SKIP_DIRS) and not _ignored_env(p))


def scan_paths(paths: list[Path], root: Path = ROOT) -> list[Finding]:
    findings: list[Finding] = []
    for path in paths:
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in {".env.example", ".gitignore", ".gitattributes"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in PATTERNS.items():
            for match in pattern.finditer(text):
                try:
                    shown = str(path.relative_to(root)).replace("\\", "/")
                except ValueError:
                    shown = path.name
                findings.append(Finding(shown, label, text.count("\n", 0, match.start()) + 1))
    return findings
