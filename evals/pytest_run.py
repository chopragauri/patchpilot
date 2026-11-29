from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sandbox.entrypoint import _parse_junit


def run_pytest(cwd: Path, args: list[str], pythonpath: Path) -> list[dict[str, str]]:
    junit = cwd / ".patchpilot-junit.xml"
    env = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(pythonpath)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--junitxml", str(junit), *args],
        cwd=cwd,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    try:
        return _parse_junit(str(junit)) if junit.exists() else []
    finally:
        junit.unlink(missing_ok=True)
