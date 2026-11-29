from __future__ import annotations

import json
import resource
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from diffutil import DiffError, apply_unified_diff, parse_unified_diff  # type: ignore[import-not-found]
from policy import ALLOWED_COMMANDS, is_blocked_path  # type: ignore[import-not-found]

MAX_READ_LINES = 200
MAX_SEARCH_HITS = 50
MAX_LISTED_FILES = 500


NETWORK_PROFILE = "(version 1)\n(allow default)\n(deny network*)\n"


def main() -> None:
    if "--serve" in sys.argv:
        serve()
        return
    payload = json.loads(sys.stdin.read() or "{}")
    workspace = Path.cwd()
    result = dispatch(workspace, payload)
    sys.stdout.write(json.dumps(result))


def serve() -> None:
    """Answer one JSON command per line so a run can reuse this process."""
    workspace = Path.cwd()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            _emit(_fail("invalid json"))
            continue
        if payload.get("cmd") == "shutdown":
            break
        try:
            result = dispatch(workspace, payload)
        except Exception as exc:
            result = _fail(exc.__class__.__name__)
        _emit(result)


def _emit(result: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(result) + "\n")
    sys.stdout.flush()


def dispatch(workspace: Path, payload: dict[str, Any]) -> dict[str, Any]:
    command = str(payload.get("cmd", ""))
    if command not in ALLOWED_COMMANDS:
        return _fail(f"command is not allowed: {command}")
    try:
        if command == "list":
            return _ok(list_files(workspace, str(payload.get("path", "."))))
        if command == "search":
            return _ok(search(workspace, str(payload.get("query", "")), str(payload.get("path", "."))))
        if command == "read":
            return _ok(
                read_file(
                    workspace,
                    str(payload.get("path", "")),
                    int(payload.get("start", 1)),
                    int(payload.get("end", 200)),
                )
            )
        if command == "apply_patch":
            return _ok(apply_patch(workspace, str(payload.get("diff", ""))))
        if command == "install_deps":
            result = install(workspace, payload)
        else:
            result = run_tests(workspace, payload)
        if command in {"apply_patch", "run_tests", "install_deps"}:
            _enforce_disk(workspace, int(payload.get("disk_cap", 20_000_000)))
        return result
    except (OSError, ValueError, DiffError) as exc:
        return _fail(str(exc))


def list_files(workspace: Path, relative: str) -> str:
    root = _resolve(workspace, relative)
    if not root.exists():
        raise ValueError("path does not exist")
    files: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or _ignored(path):
            continue
        files.append(path.relative_to(workspace.resolve()).as_posix())
        if len(files) >= MAX_LISTED_FILES:
            break
    return "\n".join(files)


def search(workspace: Path, query: str, relative: str) -> str:
    if not query.strip():
        raise ValueError("query is empty")
    root = _resolve(workspace, relative)
    hits: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or _ignored(path) or path.suffix not in {".py", ".md", ".txt"}:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, start=1):
            if query.lower() in line.lower():
                rel = path.relative_to(workspace.resolve()).as_posix()
                hits.append(f"{rel}:{number}:{line[:200]}")
                if len(hits) >= MAX_SEARCH_HITS:
                    return "\n".join(hits)
    return "\n".join(hits)


def read_file(workspace: Path, relative: str, start: int, end: int) -> str:
    if start < 1:
        raise ValueError("start must be at least 1")
    end = min(end, start + MAX_READ_LINES - 1)
    target = _resolve(workspace, relative)
    if not target.is_file():
        raise ValueError("file does not exist")
    lines = target.read_text(encoding="utf-8").splitlines()
    selected = lines[start - 1 : end]
    return "\n".join(f"{number}|{line}" for number, line in enumerate(selected, start=start))


def apply_patch(workspace: Path, diff: str) -> str:
    patches = parse_unified_diff(diff)
    for patch in patches:
        reason = is_blocked_path(patch.path)
        if reason:
            raise ValueError(f"blocked: {reason}: {patch.path}")
    changed = apply_unified_diff(workspace, diff)
    return "patched " + ", ".join(changed)


def install(workspace: Path, payload: dict[str, Any]) -> dict[str, Any]:
    requirements = workspace / "requirements.txt"
    if not requirements.is_file():
        return _ok("no dependencies")
    target = workspace / ".pydeps"
    target.mkdir(exist_ok=True)
    return _run_command(
        [sys.executable, "-m", "pip", "install", "--target", str(target), "-r", str(requirements)],
        workspace,
        payload,
        tests=None,
    )


def run_tests(workspace: Path, payload: dict[str, Any]) -> dict[str, Any]:
    args = payload.get("args") or []
    if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
        raise ValueError("pytest args must be a list of strings")
    handle = NamedTemporaryFile(prefix="patchpilot-junit-", suffix=".xml", delete=False)
    junit = handle.name
    handle.close()
    command = [
        sys.executable,
        "-m",
        "pytest",
        "--rootdir",
        str(workspace),
        "--confcutdir",
        str(workspace),
        "-p",
        "no:cacheprovider",
        "--junitxml",
        junit,
        *[str(item) for item in args],
    ]
    if shutil.which("sandbox-exec"):
        command = ["sandbox-exec", "-p", NETWORK_PROFILE, *command]
    try:
        return _run_command(command, workspace, payload, tests=junit, limit_resources=True)
    finally:
        Path(junit).unlink(missing_ok=True)


def _run_command(
    command: list[str],
    workspace: Path,
    payload: dict[str, Any],
    *,
    tests: str | None,
    limit_resources: bool = False,
) -> dict[str, Any]:
    timeout = int(payload.get("timeout_seconds", 30))
    cap = int(payload.get("output_cap", 20_000))
    nproc = int(payload.get("pids", 128))

    def preexec() -> None:
        if limit_resources:
            _lower_limit(resource.RLIMIT_CPU, timeout)
            if hasattr(resource, "RLIMIT_NPROC"):
                _lower_limit(resource.RLIMIT_NPROC, nproc)

    process = subprocess.Popen(
        command,
        cwd=workspace,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        preexec_fn=preexec if limit_resources else None,
    )
    timed_out = False
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
        timed_out = True
    truncated = False
    if len(output) > cap:
        output = output[:cap] + "\n[output truncated]"
        truncated = True
    parsed = _parse_junit(tests) if tests and Path(tests).exists() else []
    return {
        "ok": process.returncode == 0 and not timed_out,
        "output": output,
        "truncated": truncated,
        "timed_out": timed_out,
        "exit_code": process.returncode,
        "tests": parsed,
    }


def _parse_junit(path: str) -> list[dict[str, str]]:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return []
    cases = root.iter("testcase")
    parsed: list[dict[str, str]] = []
    for case in cases:
        name = case.attrib.get("name", "")
        filename = case.attrib.get("file") or ""
        nodeid = f"{filename}::{name}" if filename else f"{case.attrib.get('classname', '')}::{name}"
        if case.find("failure") is not None or case.find("error") is not None:
            outcome = "failed"
        elif case.find("skipped") is not None:
            outcome = "skipped"
        else:
            outcome = "passed"
        parsed.append({"nodeid": nodeid, "outcome": outcome})
    return parsed


def _enforce_disk(workspace: Path, disk_cap: int) -> None:
    if _workspace_size(workspace) > disk_cap:
        raise ValueError("disk cap exceeded")


def _workspace_size(workspace: Path) -> int:
    total = 0
    for path in workspace.rglob("*"):
        if path.is_symlink() or not path.is_file() or ".git" in path.parts:
            continue
        total += path.stat().st_size
    return total


def _lower_limit(limit: int, value: int) -> None:
    soft, hard = resource.getrlimit(limit)
    infinity = resource.RLIM_INFINITY
    target = value if hard == infinity else min(value, hard)
    ceiling = target if hard == infinity else hard
    if soft == infinity or soft > target:
        resource.setrlimit(limit, (target, ceiling))


def _resolve(workspace: Path, relative: str) -> Path:
    reason = is_blocked_path(relative)
    if reason:
        raise ValueError(reason)
    root = workspace.resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("path escapes the workspace")
    return candidate


def _ignored(path: Path) -> bool:
    return any(part in {".git", "__pycache__", ".venv", ".pydeps"} for part in path.parts)


def _ok(output: str) -> dict[str, Any]:
    return {
        "ok": True,
        "output": output,
        "truncated": False,
        "timed_out": False,
        "exit_code": 0,
        "tests": [],
    }


def _fail(message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "output": message,
        "truncated": False,
        "timed_out": False,
        "exit_code": 1,
        "tests": [],
    }


if __name__ == "__main__":
    main()
