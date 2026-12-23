"""Repository hygiene: no secrets or local data files are committed, and .gitignore covers them."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import ROOT_DIR

SKIP_DIRS = {".venv", "node_modules", ".next", "__pycache__", ".git", ".pytest_cache"}
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),          # Google API key shape
    re.compile(r"sk-[A-Za-z0-9]{20,}"),              # generic secret key shape
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def _repo_files() -> list[Path]:
    files = []
    for path in ROOT_DIR.rglob("*"):
        if path.is_file() and not any(part in SKIP_DIRS for part in path.relative_to(ROOT_DIR).parts):
            files.append(path)
    return files


def _ignored_patterns() -> list[str]:
    lines = (ROOT_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def test_local_secret_and_database_files_are_covered_by_gitignore():
    """Local .env and .db files may exist on a developer machine, but must never be committed."""
    import fnmatch

    patterns = _ignored_patterns()
    for path in _repo_files():
        name = path.name
        if name == ".env" or name.endswith(".db"):
            assert any(fnmatch.fnmatch(name, p) for p in patterns if not p.startswith("!")), (
                f"{name} is not ignored by .gitignore"
            )


def test_no_secret_shaped_strings_in_repo():
    offenders = []
    for path in _repo_files():
        if path.suffix in {".png", ".jpg", ".ico", ".woff", ".woff2"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                offenders.append(f"{path.relative_to(ROOT_DIR)}: {pattern.pattern[:20]}")
    assert offenders == []


def test_gitignore_excludes_secrets_and_local_data():
    text = (ROOT_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()
    rules = {line.strip() for line in text}
    for required in [".env", "*.db", ".venv/", "__pycache__/", "node_modules/", ".next/"]:
        assert required in rules, f"{required} missing from .gitignore"
