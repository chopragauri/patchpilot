from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from patchpilot.sandbox.docker import docker_run_args, image_tag

ENTRYPOINT = Path(__file__).resolve().parents[5] / "sandbox" / "entrypoint.py"
NETWORK_PROFILE = "(version 1)\n(allow default)\n(deny network*)\n"
SECRET_ENV_MARKERS = ("TOKEN", "SECRET", "PASSWORD", "KEY", "DATABASE", "PRIVATE")


@dataclass(frozen=True)
class SandboxLimits:
    timeout_seconds: int = 30
    output_cap: int = 20_000
    disk_cap: int = 20_000_000
    memory: str = "512m"
    cpus: str = "1"
    pids: int = 128


class SandboxError(RuntimeError):
    pass


class SandboxSession:
    def __init__(
        self,
        workspace: Path,
        *,
        backend: str = "local",
        limits: SandboxLimits | None = None,
        image: str = "patchpilot-sandbox:base",
    ) -> None:
        self.workspace = workspace
        self.backend = backend
        self.limits = limits or SandboxLimits()
        self.image = image

    def list_files(self, path: str = ".") -> str:
        return self._text("list", path=path)

    def search(self, query: str, path: str = ".") -> str:
        return self._text("search", query=query, path=path)

    def read_file(self, path: str, start: int = 1, end: int = 200) -> str:
        return self._text("read", path=path, start=start, end=end)

    def apply_patch(self, diff: str) -> str:
        return self._text("apply_patch", diff=diff)

    def install_deps(self) -> str:
        return self._text("install_deps", network=True)

    def run_tests(self, args: list[str] | None = None) -> dict[str, Any]:
        return self._invoke("run_tests", args=args or [], network=False)

    def _text(self, command: str, **payload: Any) -> str:
        result = self._invoke(command, **payload)
        if not result["ok"]:
            raise SandboxError(str(result["output"]))
        return str(result["output"])

    def _invoke(self, command: str, **payload: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "cmd": command,
            "timeout_seconds": self.limits.timeout_seconds,
            "output_cap": self.limits.output_cap,
            "disk_cap": self.limits.disk_cap,
            "pids": self.limits.pids,
        }
        network = bool(payload.pop("network", command == "install_deps"))
        body.update(payload)
        if self.backend == "docker":
            return self._docker(body, network=network)
        if self.backend != "local":
            raise SandboxError(f"unknown sandbox backend: {self.backend}")
        return self._local(body, network=network)

    def _local(self, payload: dict[str, Any], *, network: bool) -> dict[str, Any]:
        command = [sys.executable, str(ENTRYPOINT)]
        if not network and payload["cmd"] == "run_tests" and shutil.which("sandbox-exec"):
            command = ["sandbox-exec", "-p", NETWORK_PROFILE, *command]
        completed = subprocess.run(
            command,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            cwd=self.workspace,
            env=scrub_env(),
            timeout=int(payload["timeout_seconds"]) + 5,
            check=False,
        )
        if not completed.stdout.strip():
            raise SandboxError(completed.stderr.strip() or "sandbox produced no output")
        try:
            parsed = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise SandboxError(completed.stdout[-500:]) from exc
        return cast(dict[str, Any], parsed)

    def _docker(self, payload: dict[str, Any], *, network: bool) -> dict[str, Any]:
        if shutil.which("docker") is None:
            raise SandboxError("docker is not installed")
        tag = image_tag(self.image, self.workspace)
        args = docker_run_args(
            image=tag,
            workspace=self.workspace,
            command=["python", "/opt/patchpilot/entrypoint.py"],
            network=network,
            cpus=self.limits.cpus,
            memory=self.limits.memory,
            pids=self.limits.pids,
            env=scrub_env(),
        )
        completed = subprocess.run(
            args,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=int(payload["timeout_seconds"]) + 15,
            check=False,
        )
        if not completed.stdout.strip():
            raise SandboxError(completed.stderr.strip() or "docker sandbox produced no output")
        return cast(dict[str, Any], json.loads(completed.stdout))


def scrub_env(source: dict[str, str] | None = None) -> dict[str, str]:
    source = source if source is not None else dict(os.environ)
    allowed = {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}
    cleaned = {key: value for key, value in source.items() if key in allowed}
    cleaned["PYTHONDONTWRITEBYTECODE"] = "1"
    cleaned["PYTHONNOUSERSITE"] = "1"
    for key in list(cleaned):
        if any(marker in key.upper() for marker in SECRET_ENV_MARKERS):
            del cleaned[key]
    return cleaned
