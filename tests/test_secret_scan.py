"""Secret scanning of the whole repository, tests included (audit 4.1)."""

from __future__ import annotations

import secrets
import string

from tests.conftest import fake_google_key
from tests.secret_scan import ROOT, repo_files, scan_paths


def test_no_secret_shaped_value_exists_in_any_repository_file_including_tests():
    files = repo_files()
    rels = {str(f.relative_to(ROOT)).replace("\\", "/") for f in files}
    assert any(r.startswith("tests/") for r in rels), "the scan must cover the tests directory"
    assert "app/main.py" in rels and "README.md" in rels
    assert not any(r.startswith(".venv/") or r.startswith(".git/") for r in rels)
    assert scan_paths(files) == []


def test_the_scanner_really_detects_key_shaped_values_even_inside_a_tests_directory(tmp_path):
    planted = tmp_path / "tests" / "fixture.py"
    planted.parent.mkdir()
    token = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
    planted.write_text(f'KEY = "{fake_google_key()}"\nTOKEN = "gh" + "p_{token}"\nREAL = "ghp_{token}"\n', encoding="utf-8")
    labels = {f.pattern for f in scan_paths([planted], root=tmp_path)}
    assert {"Google API key", "GitHub token"} <= labels
    assert all(f.path == "tests/fixture.py" for f in scan_paths([planted], root=tmp_path))


def test_the_scanner_does_not_flag_ordinary_text(tmp_path):
    ok = tmp_path / "notes.md"
    ok.write_text("AIza is a prefix. Keys look like AIzaXXXX but this has no key. sk-short ghp_short", encoding="utf-8")
    assert scan_paths([ok], root=tmp_path) == []


def test_env_example_is_safe_and_real_env_files_are_ignored_and_absent():
    example = (ROOT / ".env.example").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "GEMINI_API_KEY=\n" in example
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env\n" in ignored.replace("\r\n", "\n") and "!.env.example" in ignored
    tracked_or_new = {str(f.relative_to(ROOT)).replace("\\", "/") for f in repo_files()}
    assert not any(name == ".env" or (name.startswith(".env.") and name != ".env.example") for name in tracked_or_new)


def test_a_users_own_env_file_does_not_break_the_suite_when_the_project_is_unzipped_without_git(tmp_path):
    """The README says `copy .env.example .env`. Without a .git folder the scanner walks the directory; it must treat the
    user's gitignored .env as the local file it is, keep scanning .env.example, and still flag key-shaped values elsewhere."""
    (tmp_path / ".env").write_text("GEMINI_API_KEY=local-user-value\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("X=1\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("GEMINI_API_KEY=\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("hello\n", encoding="utf-8")
    names = {p.name for p in repo_files(tmp_path)}
    assert names == {".env.example", "notes.md"}
