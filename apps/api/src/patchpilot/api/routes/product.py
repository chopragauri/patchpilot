from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.run import build_report
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from patchpilot.api.executor import execute_run
from patchpilot.api.store import (
    append_event,
    events_after,
    list_issues,
    list_repositories,
    new_id,
    public_patch,
    public_pull,
    recent_run_count,
    run_summary,
)
from patchpilot.auth import AuthError, issue_dev_token, principal_from_token
from patchpilot.checkout import CheckoutError, prepare_checkout
from patchpilot.db.models import (
    AgentRun,
    Installation,
    Issue,
    Patch,
    PullRequest,
    Repository,
)
from patchpilot.local_run import repo_root
from patchpilot.prompts import PROMPT_VERSION

router = APIRouter()


@router.get("/evals/report")
async def eval_report(request: Request) -> dict[str, Any]:
    _principal(request)
    saved = Path(request.app.state.settings.workspace_root).parent / "eval-report.json"
    if saved.is_file():
        try:
            loaded = json.loads(saved.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, dict) and loaded.get("status"):
            return loaded
    return build_report("heldout", "C")


class DevTokenBody(BaseModel):
    github_user_id: str
    github_login: str


class ApprovalBody(BaseModel):
    decision: str = Field(pattern="^(approve|changes|reject)$")
    comment: str = ""


class RunBody(BaseModel):
    repository_id: str
    issue_id: str


def _principal(request: Request) -> Any:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    try:
        return principal_from_token(header.removeprefix("Bearer ").strip(), request.app.state.settings)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _page(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, 100)), max(0, offset)


def _schedule(request: Request, coroutine: Any) -> None:
    task = asyncio.create_task(coroutine)
    request.app.state.tasks.add(task)
    task.add_done_callback(request.app.state.tasks.discard)


@router.post("/auth/dev/token")
async def dev_token(body: DevTokenBody, request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    if not settings.dev_auth_allowed():
        raise HTTPException(status_code=404, detail="not found")
    try:
        token = issue_dev_token(settings, body.github_user_id, body.github_login)
    except AuthError as exc:
        raise HTTPException(status_code=404, detail="not found") from exc
    return {"token": token}


@router.post("/dev/seed")
async def seed(request: Request) -> dict[str, str]:
    if not request.app.state.settings.dev_auth_allowed():
        raise HTTPException(status_code=404, detail="not found")
    principal = _principal(request)
    maker = request.app.state.sessionmaker
    async with maker() as session:
        installation = Installation(
            id=new_id(),
            github_installation_id=1,
            account_login=principal.github_login or "local",
            account_type="User",
            member_github_user_ids=[principal.github_user_id],
            created_at=datetime.now(UTC),
        )
        repository = Repository(
            id=new_id(),
            installation_id=installation.id,
            github_repo_id=1,
            owner="chopragauri",
            name="local-task",
            default_branch="main",
            allowlisted=True,
            clone_url="fixture:local-task",
            created_at=datetime.now(UTC),
        )
        issue_text = (repo_root() / "evals" / "fixtures" / "local_task" / "issue.md").read_text(encoding="utf-8")
        issue = Issue(
            id=new_id(),
            repository_id=repository.id,
            github_issue_number=1,
            title="increment does not add one",
            body=issue_text,
            state="open",
            updated_at=datetime.now(UTC),
        )
        session.add(installation)
        await session.flush()
        session.add(repository)
        await session.flush()
        session.add(issue)
        await session.commit()
    return {"repository_id": repository.id, "issue_id": issue.id}


@router.get("/repos")
async def repos(request: Request, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    principal = _principal(request)
    limit, offset = _page(limit, offset)
    async with request.app.state.sessionmaker() as session:
        rows = await list_repositories(session, principal.github_user_id, limit=limit, offset=offset)
    return {
        "repositories": [{"id": row.id, "owner": row.owner, "name": row.name, "allowlisted": row.allowlisted} for row in rows]
    }


@router.get("/repos/{repository_id}/issues")
async def issues(repository_id: str, request: Request, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    principal = _principal(request)
    limit, offset = _page(limit, offset)
    async with request.app.state.sessionmaker() as session:
        rows = await list_issues(session, repository_id, principal.github_user_id, limit=limit, offset=offset)
    return {"issues": [{"id": row.id, "number": row.github_issue_number, "title": row.title, "state": row.state} for row in rows]}


@router.post("/runs", status_code=202)
async def start_run(body: RunBody, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    settings = request.app.state.settings
    async with request.app.state.sessionmaker() as session:
        if await recent_run_count(session, principal.github_user_id) >= settings.max_runs_per_hour:
            raise HTTPException(status_code=429, detail="run rate limit")
        repository = await session.get(Repository, body.repository_id)
        issue = await session.get(Issue, body.issue_id)
        if repository is None or issue is None or not repository.allowlisted:
            raise HTTPException(status_code=404, detail="not found")
        visible = await list_issues(session, repository.id, principal.github_user_id, limit=100, offset=0)
        if issue.id not in {row.id for row in visible}:
            raise HTTPException(status_code=403, detail="forbidden")
        run_id = new_id()
        try:
            workspace, base = prepare_checkout(settings, run_id, repository.clone_url or "")
        except CheckoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        run = AgentRun(
            id=run_id,
            repository_id=repository.id,
            issue_id=issue.id,
            status="queued",
            base_commit=base,
            head_branch="",
            thread_id=run_id,
            idempotency_key=f"run:{run_id}",
            prompt_version=PROMPT_VERSION,
            model="scripted",
            provider="fake",
            requested_by=principal.github_user_id,
            workspace_path=str(workspace),
            created_at=datetime.now(UTC),
        )
        session.add(run)
        await append_event(session, run_id, "queued", {"issue_id": issue.id})
        await session.commit()
    _schedule(
        request,
        execute_run(settings, request.app.state.sessionmaker, run_id, checkpointer=request.app.state.checkpointer),
    )
    return {"id": run_id, "status": "queued"}


@router.post("/runs/{run_id}/cancel")
async def cancel(run_id: str, request: Request) -> dict[str, str]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        if run.status in {"completed", "failed", "gave_up"}:
            return {"status": run.status}
        run.status = "cancelled"
        await append_event(session, run_id, "cancelled", {})
        await session.commit()
    return {"status": "cancelled"}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        pull = await session.scalar(select(PullRequest).where(PullRequest.run_id == run_id))
        summary = run_summary(run)
        summary["pull_request"] = public_pull(pull) if pull else None
    return summary


@router.get("/runs/{run_id}/diff")
async def get_diff(run_id: str, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        patch = await session.scalar(select(Patch).where(Patch.run_id == run_id).order_by(Patch.created_at.desc()))
    if patch is None:
        return {"diff": ""}
    return public_patch(patch)


@router.post("/runs/{run_id}/approval")
async def approve(run_id: str, body: ApprovalBody, request: Request) -> dict[str, str]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        if run.status != "waiting_approval":
            raise HTTPException(status_code=409, detail=run.status)
    _schedule(
        request,
        execute_run(
            request.app.state.settings,
            request.app.state.sessionmaker,
            run_id,
            resume={"decision": body.decision, "comment": body.comment},
            checkpointer=request.app.state.checkpointer,
        ),
    )
    return {"status": "accepted"}


@router.get("/runs/{run_id}/view")
async def run_view(run_id: str, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        pull = await session.scalar(select(PullRequest).where(PullRequest.run_id == run_id))
        patch = await session.scalar(select(Patch).where(Patch.run_id == run_id).order_by(Patch.created_at.desc()))
        rows = await events_after(session, run_id, 0)
        summary = run_summary(run)
        summary["pull_request"] = public_pull(pull) if pull else None
        summary["diff"] = patch.diff if patch else ""
        summary["events"] = [{"seq": row.seq, "type": row.event_type, "payload": row.payload} for row in rows]
    return summary


@router.get("/runs/{run_id}/log")
async def event_log(run_id: str, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")
        rows = await events_after(session, run_id, 0)
    return {"events": [{"seq": row.seq, "type": row.event_type, "payload": row.payload} for row in rows]}


@router.get("/runs/{run_id}/events")
async def events(run_id: str, request: Request, last_event_id: str | None = Header(default=None)) -> StreamingResponse:
    principal = _principal(request)
    async with request.app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        if run is None or run.requested_by != principal.github_user_id:
            raise HTTPException(status_code=404, detail="not found")

    async def generate() -> Any:
        seq = int(last_event_id or "0")
        while True:
            if await request.is_disconnected():
                break
            async with request.app.state.sessionmaker() as session:
                current = await session.get(AgentRun, run_id)
                rows = await events_after(session, run_id, seq)
                status = current.status if current else "failed"
            for row in rows:
                seq = row.seq
                data = json.dumps({"type": row.event_type, "payload": row.payload})
                yield f"id: {row.seq}\nevent: {row.event_type}\ndata: {data}\n\n"
            if status in {"completed", "failed", "gave_up", "cancelled"} and not rows:
                yield "event: end\ndata: {}\n\n"
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(generate(), media_type="text/event-stream")
