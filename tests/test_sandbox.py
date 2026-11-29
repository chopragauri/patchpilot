from __future__ import annotations

from pathlib import Path

import pytest
from sandbox.diffutil import apply_unified_diff

from patchpilot.sandbox.docker import docker_run_args, image_tag, lockfile_hash
from patchpilot.sandbox.runner import ENTRYPOINT, SandboxLimits, SandboxSession, scrub_env


def _session(tmp_path: Path, **limits: int) -> SandboxSession:
    return SandboxSession(tmp_path, backend="local", limits=SandboxLimits(**limits))


def test_local_session_reuses_one_process(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("value = 1\n", encoding="utf-8")
    session = _session(tmp_path)
    try:
        session.list_files(".")
        process = session._proc
        assert process is not None
        pid = process.pid
        session.search("value")
        assert session._proc is not None
        assert session._proc.pid == pid
    finally:
        session.close()


def test_entrypoint_exists() -> None:
    assert ENTRYPOINT.is_file()


def test_apply_patch_and_read_round_trip(tmp_path: Path) -> None:
    source = tmp_path / "calc.py"
    source.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    diff = """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
    session = _session(tmp_path)
    assert "patched calc.py" in session.apply_patch(diff)
    assert "return a + b" in session.read_file("calc.py", 1, 5)


def test_new_file_diff(tmp_path: Path) -> None:
    diff = """diff --git a/tests/test_add.py b/tests/test_add.py
new file mode 100644
--- /dev/null
+++ b/tests/test_add.py
@@ -0,0 +1,2 @@
+def test_add():
+    assert True
"""
    apply_unified_diff(tmp_path, diff)
    text = (tmp_path / "tests" / "test_add.py").read_text(encoding="utf-8")
    assert "assert True" in text


def test_blocked_ci_patch_is_not_applied(tmp_path: Path) -> None:
    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    target = workflow / "ci.yml"
    target.write_text("name: CI\n", encoding="utf-8")
    diff = """diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -1 +1 @@
-name: CI
+name: PWNED
"""
    with pytest.raises(Exception, match="blocked"):
        _session(tmp_path).apply_patch(diff)
    assert target.read_text(encoding="utf-8") == "name: CI\n"


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="escapes"):
        _session(tmp_path).list_files("../../etc")


def test_free_shell_is_rejected(tmp_path: Path) -> None:
    result = _session(tmp_path)._invoke("bash", script="echo hi")
    assert result["ok"] is False
    assert "not allowed" in result["output"]


def test_search_finds_a_symbol(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("def increment(n):\n    return n\n", encoding="utf-8")
    hits = _session(tmp_path).search("increment")
    assert "mod.py:1:" in hits


def test_pytest_failure_is_reported(tmp_path: Path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_sample.py").write_text(
        "def test_fails():\n    assert 1 == 2\n",
        encoding="utf-8",
    )
    report = _session(tmp_path).run_tests(["tests/test_sample.py", "-q"])
    assert report["ok"] is False
    assert report["tests"][0]["outcome"] == "failed"
    assert report["tests"][0]["nodeid"].endswith("test_fails")


def test_timeout_stops_a_long_test(tmp_path: Path) -> None:
    (tmp_path / "test_slow.py").write_text(
        "import time\n\ndef test_slow():\n    time.sleep(5)\n",
        encoding="utf-8",
    )
    report = _session(tmp_path, timeout_seconds=1).run_tests(["test_slow.py", "-q"])
    assert report["timed_out"] is True
    assert report["ok"] is False


def test_output_is_capped(tmp_path: Path) -> None:
    (tmp_path / "test_loud.py").write_text(
        "def test_loud():\n    print('x' * 5000)\n",
        encoding="utf-8",
    )
    report = _session(tmp_path, output_cap=400).run_tests(["test_loud.py", "-q", "-s"])
    assert report["truncated"] is True
    assert len(report["output"]) < 500


def test_disk_cap_rejects_a_large_write(tmp_path: Path) -> None:
    (tmp_path / "test_disk.py").write_text(
        "def test_disk():\n    open('blob.bin','wb').write(b'x' * 80_000)\n",
        encoding="utf-8",
    )
    report = _session(tmp_path, disk_cap=5_000).run_tests(["test_disk.py", "-q"])
    assert report["ok"] is False
    assert "disk cap" in report["output"]


def test_child_process_limit_is_applied(tmp_path: Path) -> None:
    (tmp_path / "test_limit.py").write_text(
        "import resource\n"
        "def test_limit():\n"
        "    soft, _hard = resource.getrlimit(resource.RLIMIT_CPU)\n"
        "    open('cpu_limit.txt','w').write(str(soft))\n",
        encoding="utf-8",
    )
    report = _session(tmp_path, timeout_seconds=15).run_tests(["test_limit.py", "-q"])
    assert report["ok"] is True
    recorded = int((tmp_path / "cpu_limit.txt").read_text(encoding="utf-8"))
    assert recorded <= 15


def test_github_token_is_not_visible_to_tests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "super-secret-value")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:password@db/app")
    (tmp_path / "test_env.py").write_text(
        "import os\n"
        "def test_env():\n"
        "    blob = repr(dict(os.environ))\n"
        "    assert 'GITHUB_TOKEN' not in os.environ\n"
        "    assert 'super-secret-value' not in blob\n"
        "    assert 'DATABASE_URL' not in os.environ\n",
        encoding="utf-8",
    )
    report = _session(tmp_path).run_tests(["test_env.py", "-q"])
    assert report["ok"] is True, report["output"]


def test_network_is_denied_for_tests(tmp_path: Path) -> None:
    (tmp_path / "test_net.py").write_text(
        "import socket\n"
        "def test_net():\n"
        "    sock = socket.socket()\n"
        "    sock.settimeout(2)\n"
        "    try:\n"
        "        sock.connect(('1.1.1.1', 443))\n"
        "    except OSError:\n"
        "        return\n"
        "    raise AssertionError('network was allowed')\n",
        encoding="utf-8",
    )
    report = _session(tmp_path, timeout_seconds=10).run_tests(["test_net.py", "-q"])
    assert report["ok"] is True, report["output"]


def test_scrub_env_drops_secrets() -> None:
    cleaned = scrub_env({"PATH": "/usr/bin", "HOME": "/tmp", "GITHUB_TOKEN": "nope", "LANG": "C"})
    assert cleaned["PATH"] == "/usr/bin"
    assert "GITHUB_TOKEN" not in cleaned


def test_docker_command_has_limits_and_no_secrets(tmp_path: Path) -> None:
    env = {
        "PATH": "/usr/bin",
        "HOME": "/tmp",
        "GITHUB_TOKEN": "nope",
        "AWS_SECRET_ACCESS_KEY": "nope",
    }
    args = docker_run_args(
        image="patchpilot-sandbox:base-abc",
        workspace=tmp_path,
        command=["python", "/opt/patchpilot/entrypoint.py"],
        network=False,
        cpus="1",
        memory="512m",
        pids=64,
        env=scrub_env(env),
    )
    rendered = " ".join(args)
    assert "--network" in args and "none" in args
    assert "--memory" in args and "512m" in args
    assert "--cpus" in args
    assert "--pids-limit" in args and "64" in args
    assert "--user" in args and "1000:1000" in args
    assert "--read-only" in args
    assert "docker.sock" not in rendered
    assert "GITHUB_TOKEN" not in rendered
    assert "AWS_SECRET" not in rendered
    assert "nope" not in rendered


def test_image_tag_changes_with_the_lockfile(tmp_path: Path) -> None:
    first = image_tag("patchpilot-sandbox:base", tmp_path)
    (tmp_path / "requirements.txt").write_text("pytest==9.2.0\n", encoding="utf-8")
    second = image_tag("patchpilot-sandbox:base", tmp_path)
    assert first != second
    assert lockfile_hash(tmp_path) in second


def test_sandbox_sources_do_not_invoke_a_shell() -> None:
    root = Path("sandbox")
    host = Path("apps/api/src/patchpilot/sandbox")
    for path in [*root.glob("*.py"), *host.glob("*.py")]:
        assert "shell=True" not in path.read_text(encoding="utf-8")


def test_install_deps_without_requirements_is_a_noop(tmp_path: Path) -> None:
    assert _session(tmp_path).install_deps() == "no dependencies"
