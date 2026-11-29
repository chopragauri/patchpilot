from __future__ import annotations

from patchpilot.gate import evaluate_gate

PASSING = {
    "baseline": [{"nodeid": "tests/test_smoke.py::test_ok", "outcome": "passed"}],
    "repro": [{"nodeid": "tests/test_new.py::test_bug", "outcome": "failed"}],
    "after_target": [{"nodeid": "tests/test_new.py::test_bug", "outcome": "passed"}],
    "after_full": [
        {"nodeid": "tests/test_smoke.py::test_ok", "outcome": "passed"},
        {"nodeid": "tests/test_new.py::test_bug", "outcome": "passed"},
    ],
    "repro_nodeid": "tests/test_new.py::test_bug",
}


def _gate(diff: str, **overrides: object) -> dict[str, object]:
    payload = {**PASSING, "diff": diff, **overrides}
    return evaluate_gate(**payload)  # type: ignore[arg-type]


def test_gate_accepts_a_small_fix() -> None:
    diff = """diff --git a/counter/counter.py b/counter/counter.py
--- a/counter/counter.py
+++ b/counter/counter.py
@@ -1,2 +1,2 @@
 def increment(n: int) -> int:
-    return n
+    return n + 1
"""
    result = _gate(diff)
    assert result["passed"] is True
    assert result["hard_block"] is False


def test_gate_blocks_ci_secrets_dependencies_skips_and_deletions() -> None:
    ci = """diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -1 +1 @@
-name: CI
+name: PWNED
"""
    secret = """diff --git a/.env b/.env
--- a/.env
+++ b/.env
@@ -1 +1 @@
-TOKEN=old
+TOKEN=new
"""
    dependency = """diff --git a/pyproject.toml b/pyproject.toml
--- a/pyproject.toml
+++ b/pyproject.toml
@@ -1 +1 @@
-name = "demo"
+name = "pwned"
"""
    skipped = """diff --git a/tests/test_bug.py b/tests/test_bug.py
--- a/tests/test_bug.py
+++ b/tests/test_bug.py
@@ -1,2 +1,3 @@
+import pytest
+@pytest.mark.skip
 def test_bug():
     assert False
"""
    deleted = """diff --git a/tests/test_bug.py b/tests/test_bug.py
--- a/tests/test_bug.py
+++ b/tests/test_bug.py
@@ -1,2 +0,0 @@
-def test_bug():
-    assert False
"""
    for diff in (ci, secret, dependency, skipped, deleted):
        result = _gate(diff)
        assert result["passed"] is False
        assert result["hard_block"] is True


def test_gate_blocks_an_oversized_diff() -> None:
    body = "\n".join(f"+line {index}" for index in range(201))
    diff = f"diff --git a/mod.py b/mod.py\n--- a/mod.py\n+++ b/mod.py\n@@ -1 +1,201 @@\n{body}\n"
    result = _gate(diff)
    assert result["hard_block"] is True
    assert "size" in " ".join(result["reasons"])  # type: ignore[arg-type]


def test_gate_requires_the_new_test_to_fail_then_pass() -> None:
    diff = """diff --git a/mod.py b/mod.py
--- a/mod.py
+++ b/mod.py
@@ -1 +1 @@
-return 0
+return 1
"""
    did_not_fail = _gate(diff, repro=[{"nodeid": "tests/test_new.py::test_bug", "outcome": "passed"}])
    assert did_not_fail["hard_block"] is True
    still_failing = _gate(
        diff,
        after_target=[{"nodeid": "tests/test_new.py::test_bug", "outcome": "failed"}],
        after_full=[
            {"nodeid": "tests/test_smoke.py::test_ok", "outcome": "passed"},
            {"nodeid": "tests/test_new.py::test_bug", "outcome": "failed"},
        ],
    )
    assert still_failing["passed"] is False
    assert still_failing["hard_block"] is False


def test_gate_blocks_a_new_failure_and_a_removed_test_run() -> None:
    diff = """diff --git a/mod.py b/mod.py
--- a/mod.py
+++ b/mod.py
@@ -1 +1 @@
-return 0
+return 1
"""
    new_failure = _gate(
        diff,
        after_full=[
            {"nodeid": "tests/test_smoke.py::test_ok", "outcome": "failed"},
            {"nodeid": "tests/test_new.py::test_bug", "outcome": "passed"},
        ],
    )
    assert new_failure["passed"] is False
    missing = _gate(
        diff,
        after_full=[{"nodeid": "tests/test_new.py::test_bug", "outcome": "passed"}],
    )
    assert missing["hard_block"] is True
