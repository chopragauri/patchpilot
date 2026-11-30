from pathlib import Path

import pytest

from patchpilot.checkout import CheckoutError, prepare_checkout, redact_secret
from patchpilot.config import Settings


def test_file_url_is_copied_without_its_git_directory(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "pkg").mkdir()
    (source / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (source / ".git").mkdir()
    (source / ".git" / "config").write_text("secret\n", encoding="utf-8")
    settings = Settings(
        environment="test",
        workspace_root=str(tmp_path / "work"),
        database_url="sqlite+aiosqlite:///unused",
        dev_auth_secret="test-secret-with-32-bytes-minimum",
    )
    destination, sha = prepare_checkout(settings, "run-1", source.as_uri())
    assert (destination / "pkg" / "mod.py").is_file()
    assert not (destination / ".git" / "config").read_text(encoding="utf-8").startswith("secret")
    assert len(sha) == 40


def test_token_is_redacted() -> None:
    assert redact_secret("fatal: https://x-access-token:ghs_secret@github.com/a/b", "ghs_secret") == (
        "fatal: https://x-access-token:[redacted]@github.com/a/b"
    )


def test_missing_local_repository_is_rejected(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        workspace_root=str(tmp_path / "work"),
        database_url="sqlite+aiosqlite:///unused",
        dev_auth_secret="test-secret-with-32-bytes-minimum",
    )
    with pytest.raises(CheckoutError, match="local repository does not exist"):
        prepare_checkout(settings, "missing", f"file://{tmp_path / 'nope'}")
