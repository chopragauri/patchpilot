from __future__ import annotations

ALLOWED_COMMANDS = frozenset({"list", "search", "read", "apply_patch", "run_tests", "install_deps"})

DEPENDENCY_NAMES = frozenset(
    {
        "requirements.txt",
        "requirements-dev.txt",
        "pyproject.toml",
        "uv.lock",
        "Pipfile",
        "Pipfile.lock",
        "poetry.lock",
        "package.json",
        "package-lock.json",
        "setup.py",
        "setup.cfg",
    }
)

SECRET_NAMES = frozenset(
    {
        "credentials.json",
        "secrets.yaml",
        "secrets.yml",
        "id_rsa",
        ".npmrc",
        ".pypirc",
    }
)

SECRET_SUFFIXES = (".pem", ".key")


def is_blocked_path(path: str) -> str | None:
    """Return a reason when a model-supplied path must not be written or read."""
    normalized = path.replace("\\", "/").strip()
    if normalized.startswith("/") or normalized.startswith("~"):
        return "absolute paths are blocked"
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if any(part == ".." for part in parts):
        return "path escapes the workspace"
    joined = "/".join(parts)
    if joined == ".github" or joined.startswith(".github/") or "/.github/" in f"/{joined}/":
        return "CI workflows are blocked"
    name = parts[-1] if parts else ""
    if name in DEPENDENCY_NAMES or name.startswith(".env"):
        return "dependency and environment files are blocked"
    if name in SECRET_NAMES or name.endswith(SECRET_SUFFIXES):
        return "secret files are blocked"
    return None
