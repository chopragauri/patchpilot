from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from patchpilot.api.store import new_id
from patchpilot.db.models import Installation, Issue, Repository


async def apply_webhook(session: AsyncSession, event: str, payload: dict[str, Any]) -> None:
    """Store installations, repositories, and issues from a verified webhook."""
    if event == "installation":
        await _upsert_installation(session, payload.get("installation") or {}, payload.get("repositories") or [])
    elif event == "installation_repositories":
        await _upsert_installation(session, payload.get("installation") or {}, payload.get("repositories_added") or [])
    elif event == "issues":
        await _upsert_issue(session, payload)


async def _upsert_installation(session: AsyncSession, installation: dict[str, Any], repositories: list[dict[str, Any]]) -> None:
    github_id = installation.get("id")
    if not isinstance(github_id, int):
        return
    account = installation.get("account") or {}
    login = str(account.get("login") or "")
    account_id = account.get("id")
    members = [str(account_id)] if account_id is not None else []
    row = await session.scalar(select(Installation).where(Installation.github_installation_id == github_id))
    if row is None:
        row = Installation(
            id=new_id(),
            github_installation_id=github_id,
            account_login=login,
            account_type=str(account.get("type") or "User"),
            member_github_user_ids=members,
            created_at=datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
    elif members and str(account_id) not in row.member_github_user_ids:
        row.member_github_user_ids = [*row.member_github_user_ids, str(account_id)]
    for repo in repositories:
        await _upsert_repository(session, row, repo)


async def _upsert_repository(session: AsyncSession, installation: Installation, repo: dict[str, Any]) -> None:
    full_name = str(repo.get("full_name") or "")
    owner, _, name = full_name.partition("/")
    if not owner or not name:
        owner = installation.account_login
        name = str(repo.get("name") or "")
    if not name:
        return
    github_repo_id = int(repo.get("id") or 0)
    existing = await session.scalar(select(Repository).where(Repository.owner == owner, Repository.name == name))
    if existing is None:
        session.add(
            Repository(
                id=new_id(),
                installation_id=installation.id,
                github_repo_id=github_repo_id,
                owner=owner,
                name=name,
                default_branch="main",
                allowlisted=True,
                clone_url=f"https://github.com/{owner}/{name}.git",
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()
        return
    existing.allowlisted = True
    existing.github_repo_id = github_repo_id or existing.github_repo_id
    existing.clone_url = f"https://github.com/{owner}/{name}.git"


async def _upsert_issue(session: AsyncSession, payload: dict[str, Any]) -> None:
    repository = payload.get("repository") or {}
    issue = payload.get("issue") or {}
    full_name = str(repository.get("full_name") or "")
    owner, _, name = full_name.partition("/")
    number = issue.get("number")
    if not owner or not name or not isinstance(number, int):
        return
    await _upsert_installation(session, payload.get("installation") or {}, [repository])
    repo = await session.scalar(select(Repository).where(Repository.owner == owner, Repository.name == name))
    if repo is None:
        return
    existing = await session.scalar(select(Issue).where(Issue.repository_id == repo.id, Issue.github_issue_number == number))
    title = str(issue.get("title") or "")
    body = str(issue.get("body") or "")
    state = str(issue.get("state") or "open")
    if existing is None:
        session.add(
            Issue(
                id=new_id(),
                repository_id=repo.id,
                github_issue_number=number,
                title=title,
                body=body,
                state=state,
                updated_at=datetime.now(UTC),
            )
        )
        return
    existing.title = title
    existing.body = body
    existing.state = state
    existing.updated_at = datetime.now(UTC)
