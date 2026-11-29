from __future__ import annotations

import subprocess
from pathlib import Path


def snapshot(workspace: Path) -> str:
    _git(workspace, ["init"])
    _git(workspace, ["add", "-A"])
    _git(
        workspace,
        [
            "-c",
            "user.name=PatchPilot Fixture",
            "-c",
            "user.email=fixture@patchpilot.local",
            "commit",
            "-m",
            "base",
            "--allow-empty",
        ],
    )
    return _git(workspace, ["rev-parse", "HEAD"], capture=True).strip()


def diff_since(workspace: Path, base: str) -> str:
    """Stage the workspace so a new regression test is part of the shipped diff."""
    _git(workspace, ["add", "-A"])
    return _git(workspace, ["diff", "--cached", base], capture=True)


def _git(workspace: Path, args: list[str], capture: bool = False) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=workspace,
        check=True,
        text=True,
        capture_output=True,
    )
    return completed.stdout if capture else ""
