from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from patchpilot.config import Settings
from patchpilot.local_run import materialize_local_task
from patchpilot.workspace import snapshot


class CheckoutError(RuntimeError):
    pass


def prepare_checkout(settings: Settings, run_id: str, clone_url: str, token: str | None = None) -> tuple[Path, str]:
    """Copy the fixture or clone a git URL. A token is removed from the saved remote."""
    destination = Path(settings.workspace_root) / run_id
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if clone_url == "fixture:local-task":
        materialize_local_task(destination)
        return destination, snapshot(destination)
    if clone_url.startswith("file://") or clone_url.startswith("/"):
        source = Path(clone_url.removeprefix("file://"))
        if not source.is_dir():
            raise CheckoutError("local repository does not exist")
        shutil.copytree(source, destination, ignore=shutil.ignore_patterns(".git"))
        return destination, snapshot(destination)
    if not clone_url.startswith("https://"):
        raise CheckoutError("unsupported repository URL")
    _clone(clone_url, destination, token)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=destination, text=True).strip()
    return destination, sha


def redact_secret(text: str, secret: str | None) -> str:
    if not secret:
        return text
    return text.replace(secret, "[redacted]")


def _clone(url: str, destination: Path, token: str | None) -> None:
    clone_url = url
    if token and url.startswith("https://github.com/"):
        clone_url = "https://x-access-token:" + token + "@" + url.removeprefix("https://")
    completed = subprocess.run(
        ["git", "clone", "--depth", "1", clone_url, str(destination)],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = redact_secret(completed.stderr, token)
        raise CheckoutError(detail.strip() or "git clone failed")
    if token:
        subprocess.run(["git", "remote", "set-url", "origin", url], cwd=destination, check=True, capture_output=True)
        config = (destination / ".git" / "config").read_text(encoding="utf-8")
        if token in config:
            raise CheckoutError("refusing to leave the GitHub token in git config")
