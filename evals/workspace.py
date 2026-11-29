from __future__ import annotations

import shutil
from pathlib import Path

from evals.catalog import Task

REPO_ROOT = Path(__file__).resolve().parents[1]


def repo_source(name: str) -> Path:
    return REPO_ROOT / "evals" / "fixtures" / "repos" / name


def materialize(task: Task, destination: Path, *, buggy: bool) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(repo_source(task.repo), destination)
    target = destination / task.path
    text = target.read_text(encoding="utf-8")
    found = text.count(task.find)
    if found != 1:
        raise RuntimeError(f"{task.id} matched its bug pattern {found} times")
    if buggy:
        target.write_text(text.replace(task.find, task.replace, 1), encoding="utf-8")
    leaked = _contains(destination, task.hidden.strip())
    if leaked:
        raise RuntimeError(f"hidden test leaked into {leaked}")


def _contains(root: Path, needle: str) -> str | None:
    for path in root.rglob("*"):
        if path.is_file() and needle in path.read_text(encoding="utf-8", errors="ignore"):
            return str(path)
    return None
