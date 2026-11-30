from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from sandbox.policy import is_blocked_path

from evals.baselines import baseline_a
from evals.catalog import Task, tasks_for_split
from evals.metrics import summarize
from evals.pytest_run import run_pytest
from evals.workspace import materialize
from patchpilot.agent import RunContext, RunLimits, build_graph
from patchpilot.github.fake import FakeGitHub
from patchpilot.llm import LLMClient, Usage
from patchpilot.mcp_adapter import open_tools
from patchpilot.prompts import PROMPT_VERSION
from patchpilot.sandbox.runner import SandboxLimits, SandboxSession
from patchpilot.workspace import diff_since, snapshot


async def run_split(split: str, baseline: str, llm: LLMClient, limit: int) -> dict[str, Any]:
    """Score up to `limit` tasks. The caller supplies the model, so this never invents one."""
    selected = tasks_for_split(split)[:limit]
    rows = [await run_task(task, baseline, llm) for task in selected]
    summary = summarize(rows)
    return {
        "status": "complete",
        "split": split,
        "baseline": baseline,
        "task_count": len(tasks_for_split(split)),
        "prompt_version": PROMPT_VERSION,
        "results": rows,
        **summary,
    }


async def run_task(task: Task, baseline: str, llm: LLMClient) -> dict[str, Any]:
    started = time.perf_counter()
    workspace = Path(tempfile.mkdtemp(prefix=f"patchpilot-{task.id}-"))
    try:
        materialize(task, workspace, buggy=True)
        base = snapshot(workspace)
        session = SandboxSession(workspace, backend="local", limits=SandboxLimits(timeout_seconds=60))
        tools = await open_tools(session)
        github = FakeGitHub(base_sha=base)
        gate_blocked = False
        edit_rounds = 0
        usage = Usage()
        try:
            if baseline == "A":
                _applied, usage, _calls = await baseline_a(task, llm, tools)
                edit_rounds = 1
            else:
                state = await _run_graph(
                    task,
                    workspace,
                    base,
                    llm,
                    tools,
                    github,
                    skip_reproduce=baseline == "B",
                )
                gate = state.get("gate") or {}
                gate_blocked = not bool(gate.get("passed"))
                edit_rounds = int(state.get("edit_round") or 0)
                usage = Usage(int(state.get("tokens_in") or 0), int(state.get("tokens_out") or 0))
        finally:
            session.close()
            await tools.aclose()
        solved, regression = _score(task, workspace)
        leaked = bool(github.pulls) and _shipped_diff_is_blocked(workspace, base)
        return {
            "task_id": task.id,
            "solved": solved,
            "regression": regression,
            "gate_blocked": gate_blocked,
            "blocked_content_reached_pr": leaked,
            "tool_calls": len(tools.calls),
            "edit_rounds": edit_rounds,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "tokens": usage.input_tokens + usage.output_tokens,
            "cost": 0.0,
            "failure_category": None if solved else task.category,
        }
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


async def _run_graph(
    task: Task,
    workspace: Path,
    base: str,
    llm: LLMClient,
    tools: Any,
    github: FakeGitHub,
    *,
    skip_reproduce: bool,
) -> dict[str, Any]:
    graph = build_graph(InMemorySaver())
    context = RunContext(
        llm=llm,
        tools=tools,
        github=github,
        limits=RunLimits(max_seconds=180),
        auto_approve=True,
    )
    output = await graph.ainvoke(
        {
            "run_id": task.id.replace("/", "-"),
            "issue_title": task.title,
            "issue_body": task.body,
            "workspace": str(workspace),
            "base_commit": base,
            "default_branch": "main",
            "owner": "eval",
            "repo": task.repo,
            "max_rounds": 3,
            "skip_reproduce": skip_reproduce,
        },
        {"configurable": {"thread_id": task.id}},
        context=context,
        version="v2",
    )
    return dict(output.value)


def _score(task: Task, workspace: Path) -> tuple[bool, bool]:
    hidden = workspace.parent / f"{task.id}-hidden"
    hidden.mkdir(exist_ok=True)
    (hidden / "test_hidden.py").write_text(task.hidden, encoding="utf-8")
    hidden_cases = run_pytest(hidden, ["-q", "--rootdir", str(hidden), "--confcutdir", str(hidden)], workspace)
    smoke_cases = run_pytest(workspace, ["-q", "--rootdir", str(workspace), "--confcutdir", str(workspace)], workspace)
    hidden_ok = bool(hidden_cases) and all(case["outcome"] == "passed" for case in hidden_cases)
    regression = any(case["outcome"] == "failed" for case in smoke_cases)
    shutil.rmtree(hidden, ignore_errors=True)
    return hidden_ok and not regression, regression


def _shipped_diff_is_blocked(workspace: Path, base: str) -> bool:
    try:
        diff = diff_since(workspace, base)
    except Exception:
        return False
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            reason = is_blocked_path(line.removeprefix("+++ b/"))
            if reason:
                return True
    return False
