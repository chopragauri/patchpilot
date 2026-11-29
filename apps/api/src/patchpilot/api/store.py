from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from patchpilot.db.models import (
    AgentRun,
    Approval,
    Installation,
    Issue,
    Patch,
    PullRequest,
    Repository,
    RunEvent,
)


def new_id() -> str:
    return str(uuid4())


async def list_repositories(session: AsyncSession, user_id: str, *, limit: int, offset: int) -> list[Repository]:
    visible = cast(Installation.member_github_user_ids, String).contains(f'"{user_id}"')
    rows = await session.scalars(
        select(Repository)
        .join(Installation, Repository.installation_id == Installation.id)
        .where(visible)
        .order_by(Repository.created_at)
        .offset(offset)
        .limit(limit)
    )
    return list(rows)


async def list_issues(session: AsyncSession, repository_id: str, user_id: str, *, limit: int, offset: int) -> list[Issue]:
    repo = await session.get(Repository, repository_id)
    if repo is None or not await _user_can_see_repo(session, repo, user_id):
        return []
    rows = await session.scalars(
        select(Issue).where(Issue.repository_id == repository_id).order_by(Issue.updated_at.desc()).offset(offset).limit(limit)
    )
    return list(rows)


async def recent_run_count(session: AsyncSession, user_id: str) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    count = await session.scalar(
        select(func.count()).select_from(AgentRun).where(AgentRun.requested_by == user_id, AgentRun.created_at >= cutoff)
    )
    return int(count or 0)


async def append_event(session: AsyncSession, run_id: str, event_type: str, payload: dict[str, Any]) -> RunEvent:
    current = await session.scalar(select(func.max(RunEvent.seq)).where(RunEvent.run_id == run_id))
    event = RunEvent(
        id=new_id(),
        run_id=run_id,
        seq=int(current or 0) + 1,
        event_type=event_type,
        payload=payload,
        created_at=datetime.now(UTC),
    )
    session.add(event)
    await session.flush()
    return event


async def events_after(session: AsyncSession, run_id: str, seq: int) -> list[RunEvent]:
    rows = await session.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > seq).order_by(RunEvent.seq))
    return list(rows)


async def acquire_lease(session: AsyncSession, run_id: str, worker_id: str, ttl_seconds: int = 30) -> bool:
    now = datetime.now(UTC)
    run = await session.get(AgentRun, run_id, with_for_update=True)
    if run is None or run.status not in {"queued", "running", "waiting_approval"}:
        return False
    if run.lease_expires_at and run.lease_expires_at > now and run.worker_id not in {None, worker_id}:
        return False
    run.worker_id = worker_id
    run.lease_expires_at = now + timedelta(seconds=ttl_seconds)
    await session.flush()
    return True


async def _user_can_see_repo(session: AsyncSession, repo: Repository, user_id: str) -> bool:
    installation = await session.get(Installation, repo.installation_id)
    if installation is None:
        return False
    return user_id in list(installation.member_github_user_ids or [])


def run_summary(run: AgentRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "repository_id": run.repository_id,
        "issue_id": run.issue_id,
        "status": run.status,
        "base_commit": run.base_commit,
        "head_branch": run.head_branch,
        "error": run.error,
        "prompt_version": run.prompt_version,
        "model": run.model,
        "provider": run.provider,
    }


def public_pull(pull: PullRequest) -> dict[str, Any]:
    return {
        "number": pull.github_pr_number,
        "url": pull.url,
        "head_branch": pull.head_branch,
        "base_branch": pull.base_branch,
    }


def public_patch(patch: Patch) -> dict[str, Any]:
    return {"diff": patch.diff, "base_commit": patch.base_commit}


def public_approval(approval: Approval) -> dict[str, Any]:
    return {"decision": approval.decision, "comment": approval.comment}
