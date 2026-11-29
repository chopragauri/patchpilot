from __future__ import annotations

import hashlib
from pathlib import Path

LOCKFILES = (
    "requirements.txt",
    "requirements-dev.txt",
    "uv.lock",
    "pyproject.toml",
    "Pipfile.lock",
    "poetry.lock",
)

SAFE_ENV = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "PYTHONNOUSERSITE",
    "PYTHONDONTWRITEBYTECODE",
)


def lockfile_hash(workspace: Path) -> str:
    digest = hashlib.sha256()
    found = False
    for name in LOCKFILES:
        path = workspace / name
        if path.is_file():
            found = True
            digest.update(name.encode())
            digest.update(path.read_bytes())
    if not found:
        digest.update(b"no-lockfile")
    return digest.hexdigest()[:16]


def image_tag(base: str, workspace: Path) -> str:
    return f"{base}-{lockfile_hash(workspace)}"


def docker_run_args(
    *,
    image: str,
    workspace: Path,
    command: list[str],
    network: bool,
    cpus: str,
    memory: str,
    pids: int,
    env: dict[str, str],
) -> list[str]:
    """Build a docker run command. Host secrets are not copied into -e flags."""
    args = [
        "docker",
        "run",
        "--rm",
        "--user",
        "1000:1000",
        "--cpus",
        cpus,
        "--memory",
        memory,
        "--pids-limit",
        str(pids),
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--network",
        "bridge" if network else "none",
        "-v",
        f"{workspace.resolve()}:/work:rw",
        "-w",
        "/work",
    ]
    for key in SAFE_ENV:
        if key in env:
            args.extend(["-e", f"{key}={env[key]}"])
    args.extend(["-e", "PYTHONDONTWRITEBYTECODE=1"])
    args.append(image)
    args.extend(command)
    return args
