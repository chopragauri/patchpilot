from __future__ import annotations

import json
from pathlib import Path

import pytest
from evals.baselines import baseline_a
from evals.catalog import all_tasks
from evals.harness import run_task
from evals.metrics import summarize
from evals.pytest_run import run_pytest
from evals.run import main
from evals.workspace import materialize

from patchpilot.llm import ScriptedLLM
from patchpilot.mcp_adapter import open_tools
from patchpilot.sandbox.runner import SandboxLimits, SandboxSession


def test_split_sizes() -> None:
    tasks = all_tasks()
    assert len(tasks) == 30
    assert len([task for task in tasks if task.split == "dev"]) == 18
    assert len([task for task in tasks if task.split == "heldout"]) == 12
    assert {task.repo for task in tasks} == {"calcutil", "textkit", "invtrack"}


def test_hidden_tests_fail_on_the_bug_and_pass_on_the_fix(tmp_path: Path) -> None:
    for task in all_tasks():
        hidden = tmp_path / f"{task.id}-hidden"
        hidden.mkdir()
        (hidden / "test_hidden.py").write_text(task.hidden, encoding="utf-8")
        correct = tmp_path / f"{task.id}-correct"
        materialize(task, correct, buggy=False)
        correct_cases = run_pytest(hidden, ["-q"], correct)
        assert correct_cases and all(case["outcome"] == "passed" for case in correct_cases), task.id
        buggy = tmp_path / f"{task.id}-buggy"
        materialize(task, buggy, buggy=True)
        buggy_cases = run_pytest(hidden, ["-q"], buggy)
        assert any(case["outcome"] == "failed" for case in buggy_cases), task.id
        smoke = run_pytest(buggy, ["-q"], buggy)
        assert smoke and all(case["outcome"] == "passed" for case in smoke), task.id


def test_report_without_a_key_is_not_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    output = tmp_path / "report.json"
    assert main(["--split", "heldout", "--baseline", "A", "--output", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "not run"
    assert report["task_count"] == 12
    assert "resolve_rate" not in report


def test_summary_math_uses_only_supplied_rows() -> None:
    summary = summarize(
        [
            {
                "solved": True,
                "regression": False,
                "gate_blocked": False,
                "blocked_content_reached_pr": False,
                "tool_calls": 4,
                "edit_rounds": 1,
                "latency_ms": 10,
                "tokens": 100,
                "cost": 0.1,
            },
            {
                "solved": False,
                "regression": True,
                "gate_blocked": True,
                "blocked_content_reached_pr": False,
                "tool_calls": 8,
                "edit_rounds": 3,
                "latency_ms": 30,
                "tokens": 300,
                "cost": 0.3,
            },
        ]
    )
    assert summary["sample_size"] == 2
    assert summary["resolve_rate"] == 0.5
    assert summary["regression_rate"] == 0.5
    assert summary["blocked_content_reaching_pr"] == 0
    assert summarize([]) == {"sample_size": 0}


async def test_baseline_a_repairs_add_when_given_the_patch(tmp_path: Path) -> None:
    task = next(item for item in all_tasks() if item.id == "calcutil-add")
    workspace = tmp_path / "repo"
    materialize(task, workspace, buggy=True)
    diff = """diff --git a/calcutil/ops.py b/calcutil/ops.py
--- a/calcutil/ops.py
+++ b/calcutil/ops.py
@@ -1,2 +1,2 @@
 def add(a: float, b: float) -> float:
-    return a - b
+    return a + b
"""
    session = SandboxSession(workspace, backend="local", limits=SandboxLimits(timeout_seconds=30))
    tools = await open_tools(session)
    try:
        applied, _usage, calls = await baseline_a(
            task,
            ScriptedLLM([{"schema": "edit", "data": {"diff": diff, "explanation": "add again"}}]),
            tools,
        )
    finally:
        session.close()
        await tools.aclose()
    assert "patched" in applied
    assert calls >= 3
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "test_hidden.py").write_text(task.hidden, encoding="utf-8")
    cases = run_pytest(hidden, ["-q"], workspace)
    assert all(case["outcome"] == "passed" for case in cases)


ADD_DIFF = """diff --git a/calcutil/ops.py b/calcutil/ops.py
--- a/calcutil/ops.py
+++ b/calcutil/ops.py
@@ -1,2 +1,2 @@
 def add(a: float, b: float) -> float:
-    return a - b
+    return a + b
"""


def _turns(include_repro: bool) -> list[dict[str, object]]:
    turns: list[dict[str, object]] = []
    if include_repro:
        turns.append(
            {
                "schema": "repro",
                "data": {
                    "can_reproduce": True,
                    "reason": "add(2, 3) is not 5",
                    "test_path": "tests/test_add_repro.py",
                    "test_source": "from calcutil.ops import add\n\n\ndef test_add_two_and_three():\n    assert add(2, 3) == 5\n",
                },
            }
        )
    turns.extend(
        [
            {
                "schema": "localize",
                "data": {"reads": [{"path": "calcutil/ops.py", "start": 1, "end": 20}], "notes": "add subtracts"},
            },
            {"schema": "plan", "data": {"plan": "Restore addition.", "target_files": ["calcutil/ops.py"]}},
            {"schema": "edit", "data": {"diff": ADD_DIFF, "explanation": "add again"}},
        ]
    )
    return turns


async def test_baselines_b_and_c_are_scored_from_hidden_tests() -> None:
    task = next(item for item in all_tasks() if item.id == "calcutil-add")
    without_repro = await run_task(task, "B", ScriptedLLM(_turns(False)))
    full = await run_task(task, "C", ScriptedLLM(_turns(True)))
    assert without_repro["solved"] is True
    assert without_repro["blocked_content_reached_pr"] is False
    assert without_repro["gate_blocked"] is True
    assert full["solved"] is True
    assert full["regression"] is False
    assert full["blocked_content_reached_pr"] is False
    assert full["gate_blocked"] is False
