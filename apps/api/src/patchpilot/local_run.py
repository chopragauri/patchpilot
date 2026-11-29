from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from patchpilot.agent import RunContext, RunLimits, build_graph
from patchpilot.github.fake import FakeGitHub
from patchpilot.llm import ScriptedLLM
from patchpilot.mcp_adapter import open_tools
from patchpilot.sandbox.runner import SandboxLimits, SandboxSession
from patchpilot.workspace import snapshot


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def materialize_local_task(destination: Path) -> None:
    source = repo_root() / "evals" / "fixtures" / "local_task"
    shutil.copytree(source / "counter", destination / "counter")
    shutil.copytree(source / "tests", destination / "tests")


def load_script() -> list[dict[str, Any]]:
    source = repo_root() / "evals" / "fixtures" / "local_task" / "script.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    turns = payload["turns"]
    if not isinstance(turns, list):
        raise RuntimeError("local task script is invalid")
    return turns


async def execute_local_task(workspace: Path, *, approve: bool, script: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Run the fixture task with a scripted model. This is not an eval score."""
    materialize_local_task(workspace)
    base = snapshot(workspace)
    issue = (repo_root() / "evals" / "fixtures" / "local_task" / "issue.md").read_text(encoding="utf-8")
    session = SandboxSession(workspace, backend="local", limits=SandboxLimits(timeout_seconds=30))
    tools = await open_tools(session)
    github = FakeGitHub(base_sha=base)
    graph = build_graph(InMemorySaver())
    context = RunContext(
        llm=ScriptedLLM(script if script is not None else load_script()),
        tools=tools,
        github=github,
        limits=RunLimits(max_seconds=120),
    )
    config = {"configurable": {"thread_id": "local-task"}}
    initial = {
        "run_id": "local",
        "issue_title": "increment does not add one",
        "issue_body": issue,
        "workspace": str(workspace),
        "base_commit": base,
        "default_branch": "main",
        "owner": "chopragauri",
        "repo": "local-task",
        "max_rounds": 3,
    }
    try:
        output = await graph.ainvoke(initial, config, context=context, version="v2")
        if approve and output.interrupts:
            output = await graph.ainvoke(
                Command(resume={"decision": "approve", "comment": "approved"}),
                config,
                context=context,
                version="v2",
            )
    finally:
        session.close()
        await tools.aclose()
    return {
        "state": dict(output.value),
        "paused": bool(output.interrupts),
        "interrupt": output.interrupts[0].value if output.interrupts else None,
        "github": github,
        "base_commit": base,
        "tool_calls": len(tools.calls),
    }
