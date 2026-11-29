from __future__ import annotations

import os
from pathlib import Path

import pytest
from langgraph.types import Command

from patchpilot.agent import RunContext, RunLimits, build_graph
from patchpilot.checkpointer import open_saver
from patchpilot.github.fake import FakeGitHub
from patchpilot.llm import ScriptedLLM
from patchpilot.local_run import load_script, materialize_local_task
from patchpilot.mcp_adapter import open_tools
from patchpilot.sandbox.runner import SandboxLimits, SandboxSession
from patchpilot.workspace import snapshot


async def test_approval_survives_a_new_checkpointer(tmp_path: Path) -> None:
    url = os.environ.get("CHECKPOINT_DATABASE_URL", "postgresql://gaurichopra@localhost:5432/patchpilot_test")
    if url.startswith("postgresql+asyncpg"):
        url = "postgresql://" + url.removeprefix("postgresql+asyncpg://")
    try:
        saver, pool = await open_saver(url)
    except Exception:
        if os.environ.get("CHECKPOINT_DATABASE_URL"):
            raise
        pytest.skip("Postgres is not available for the checkpointer test")
        return
    materialize_local_task(tmp_path)
    base = snapshot(tmp_path)
    session = SandboxSession(tmp_path, backend="local", limits=SandboxLimits(timeout_seconds=30))
    tools = await open_tools(session)
    github = FakeGitHub(base_sha=base)
    graph = build_graph(saver)
    context = RunContext(
        llm=ScriptedLLM(load_script()), tools=tools, github=github, limits=RunLimits(max_seconds=180)
    )
    config = {"configurable": {"thread_id": f"resume-{tmp_path.name}"}}
    initial = {
        "run_id": "resume",
        "issue_title": "increment does not add one",
        "issue_body": "increment(1) should return 2",
        "workspace": str(tmp_path),
        "base_commit": base,
        "default_branch": "main",
        "owner": "chopragauri",
        "repo": "local-task",
        "max_rounds": 3,
    }
    restarted_pool = None
    try:
        paused = await graph.ainvoke(initial, config, context=context, version="v2")
        assert paused.interrupts
        assert github.mutations == []
        await pool.close()
        restarted, restarted_pool = await open_saver(url)
        resumed = await build_graph(restarted).ainvoke(
            Command(resume={"decision": "approve", "comment": "after restart"}),
            config,
            context=context,
            version="v2",
        )
        assert resumed.value["pull_request"]["url"].endswith("/pull/1")
        assert github.mutations == ["create_ref", "create_commit", "create_pull"]
    finally:
        await tools.aclose()
        if restarted_pool is not None:
            await restarted_pool.close()
