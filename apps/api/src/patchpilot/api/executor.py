from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from patchpilot.agent import RunContext, RunLimits, build_graph
from patchpilot.api.store import acquire_lease, append_event, new_id
from patchpilot.config import Settings
from patchpilot.db.models import AgentRun, Approval, Issue, Patch, PullRequest, Repository, RunEvent
from patchpilot.github.fake import FakeGitHub
from patchpilot.llm import ScriptedLLM
from patchpilot.local_run import load_script, materialize_local_task
from patchpilot.mcp_adapter import open_tools
from patchpilot.sandbox.runner import SandboxLimits, SandboxSession
from patchpilot.workspace import snapshot


async def execute_run(
    settings: Settings,
    sessionmaker: async_sessionmaker[AsyncSession],
    run_id: str,
    *,
    resume: dict[str, str] | None = None,
    checkpointer: Any | None = None,
    github: FakeGitHub | None = None,
) -> None:
    async with sessionmaker() as session:
        if not await acquire_lease(session, run_id, worker_id=f"worker-{uuid4()}"):
            await session.rollback()
            return
        run = await session.get(AgentRun, run_id)
        if run is None or run.status == "cancelled":
            await session.rollback()
            return
        run.status = "running"
        repo = await session.get(Repository, run.repository_id)
        issue = await session.get(Issue, run.issue_id)
        await session.commit()
        if run is None or repo is None or issue is None:
            return
        workspace = Path(run.workspace_path or "")
        base_commit = run.base_commit
        thread_id = run.thread_id
        owner = repo.owner
        name = repo.name
        default_branch = repo.default_branch
        title = issue.title
        body = issue.body

    if not workspace.exists():
        await _fail(sessionmaker, run_id, "workspace is missing")
        return
    session_box = SandboxSession(workspace, backend=settings.sandbox_backend, limits=SandboxLimits(timeout_seconds=30))
    tools = await open_tools(session_box)
    client = github or FakeGitHub(base_sha=base_commit)
    graph = build_graph(checkpointer or InMemorySaver())
    context = RunContext(
        llm=ScriptedLLM(load_script()),
        tools=tools,
        github=client,
        limits=RunLimits(max_seconds=180),
    )
    config = {"configurable": {"thread_id": thread_id}}
    try:
        if resume is None:
            output = await graph.ainvoke(
                {
                    "run_id": run_id,
                    "issue_title": title,
                    "issue_body": body,
                    "workspace": str(workspace),
                    "base_commit": base_commit,
                    "default_branch": default_branch,
                    "owner": owner,
                    "repo": name,
                    "max_rounds": 3,
                },
                config,
                context=context,
                version="v2",
            )
        else:
            output = await graph.ainvoke(Command(resume=resume), config, context=context, version="v2")
        await _record(sessionmaker, run_id, output, client)
    except Exception as exc:
        await _fail(sessionmaker, run_id, exc.__class__.__name__)
    finally:
        session_box.close()
        await tools.aclose()


async def prepare_fixture_workspace(settings: Settings, run_id: str) -> tuple[Path, str]:
    destination = Path(settings.workspace_root) / run_id
    destination.parent.mkdir(parents=True, exist_ok=True)
    materialize_local_task(destination)
    return destination, snapshot(destination)


async def _record(sessionmaker: async_sessionmaker[AsyncSession], run_id: str, output: Any, github: FakeGitHub) -> None:
    state = dict(output.value)
    async with sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None:
            return
        if output.interrupts:
            run.status = "waiting_approval"
            run.worker_id = None
            run.lease_expires_at = None
            await append_event(session, run_id, "approval_requested", {"payload": output.interrupts[0].value})
        elif state.get("pull_request"):
            pull = state["pull_request"]
            run.status = "completed"
            run.head_branch = str(pull.get("head_branch", ""))
            session.add(
                PullRequest(
                    id=new_id(),
                    run_id=run_id,
                    github_pr_number=pull.get("number"),
                    url=str(pull["url"]),
                    head_branch=str(pull["head_branch"]),
                    base_branch=str(pull["base_branch"]),
                    idempotency_key=str(pull["idempotency_key"]),
                )
            )
            await append_event(session, run_id, "pr_opened", {"url": pull["url"]})
        else:
            run.status = "gave_up"
            run.error = str(state.get("give_up_reason") or "stopped")
            await append_event(session, run_id, "gave_up", {"reason": run.error})
        if state.get("diff"):
            session.add(Patch(id=new_id(), run_id=run_id, diff=str(state["diff"]), base_commit=run.base_commit))
        if state.get("gate"):
            already = await session.scalar(select(RunEvent.id).where(RunEvent.run_id == run_id, RunEvent.event_type == "gate"))
            if already is None:
                await append_event(session, run_id, "gate", state["gate"])
        approval = state.get("approval")
        if isinstance(approval, dict) and approval.get("decision"):
            session.add(
                Approval(
                    id=new_id(),
                    run_id=run_id,
                    decision=str(approval["decision"]),
                    comment=str(approval.get("comment", "")),
                )
            )
        run.token_input = int(state.get("tokens_in") or 0)
        run.token_output = int(state.get("tokens_out") or 0)
        run.step_count = int(state.get("steps") or 0)
        await session.commit()
    del github


async def _fail(sessionmaker: async_sessionmaker[AsyncSession], run_id: str, reason: str) -> None:
    async with sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None:
            return
        run.status = "failed"
        run.error = reason
        await append_event(session, run_id, "error", {"reason": reason})
        await session.commit()
