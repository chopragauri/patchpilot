from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from patchpilot.api.main import create_app
from patchpilot.api.store import acquire_lease, new_id
from patchpilot.auth import issue_dev_token, principal_from_token
from patchpilot.config import Settings
from patchpilot.db.base import Base
from patchpilot.db.models import AgentRun, Installation, Issue, Repository, RunEvent
from patchpilot.db.session import create_engine, create_sessionmaker


@pytest.fixture
async def api(
    tmp_path: Path,
) -> AsyncIterator[tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]]]:
    settings = Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'api.db'}",
        checkpoint_database_url="memory",
        sandbox_backend="local",
        workspace_root=str(tmp_path / "work"),
        dev_auth_secret="test-secret-with-32-bytes-minimum",
        max_runs_per_hour=10,
    )
    app = create_app(settings)
    engine = app.state.engine
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, settings, app.state.sessionmaker
    await engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_dev_token_is_rejected_in_production(tmp_path: Path) -> None:
    dev = Settings(environment="test", dev_auth_secret="test-secret", database_url=f"sqlite+aiosqlite:///{tmp_path}/a.db")
    token = issue_dev_token(dev, "111", "gauri")
    production = Settings(
        environment="production",
        dev_auth_secret="test-secret-with-32-bytes-minimum",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/b.db",
        supabase_url="",
    )
    app = create_app(production)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        minted = await client.post("/auth/dev/token", json={"github_user_id": "1", "github_login": "x"})
        listing = await client.get("/repos", headers=_auth(token))
    assert minted.status_code == 404
    assert listing.status_code == 401
    with pytest.raises(Exception, match="disabled"):
        principal_from_token(token, production)
    await app.state.engine.dispose()


async def test_seed_lists_only_the_member_repository(api: tuple[AsyncClient, Settings, object]) -> None:
    client, settings, _maker = api
    token = issue_dev_token(settings, "111", "gauri")
    seeded = await client.post("/dev/seed", headers=_auth(token))
    assert seeded.status_code == 200
    listed = await client.get("/repos", headers=_auth(token))
    assert listed.json()["repositories"][0]["name"] == "local-task"
    other = issue_dev_token(settings, "222", "other")
    hidden = await client.get("/repos", headers=_auth(other))
    assert hidden.json()["repositories"] == []


async def test_eval_page_uses_a_saved_report(api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]]) -> None:
    client, settings, _maker = api
    token = issue_dev_token(settings, "111", "gauri")
    report_path = Path(settings.workspace_root).parent / "eval-report.json"
    report_path.write_text(
        '{"status":"complete","split":"heldout","baseline":"C","task_count":12,"sample_size":1,"resolve_rate":0}',
        encoding="utf-8",
    )
    response = await client.get("/evals/report", headers=_auth(token))
    assert response.status_code == 200
    assert response.json()["status"] == "complete"
    assert response.json()["sample_size"] == 1


async def test_repository_page_does_not_hide_a_later_member(
    api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]],
) -> None:
    client, settings, maker = api
    token = issue_dev_token(settings, "111", "gauri")
    async with maker() as session:
        first = Installation(
            id="old-i",
            github_installation_id=2,
            account_login="other",
            account_type="User",
            member_github_user_ids=["222"],
            created_at=datetime.now(UTC),
        )
        session.add(first)
        await session.flush()
        session.add(
            Repository(
                id="old-r",
                installation_id="old-i",
                github_repo_id=2,
                owner="other",
                name="hidden",
                default_branch="main",
                allowlisted=True,
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()
        second = Installation(
            id="new-i",
            github_installation_id=3,
            account_login="gauri",
            account_type="User",
            member_github_user_ids=["111"],
            created_at=datetime.now(UTC),
        )
        session.add(second)
        await session.flush()
        session.add(
            Repository(
                id="new-r",
                installation_id="new-i",
                github_repo_id=3,
                owner="gauri",
                name="mine",
                default_branch="main",
                allowlisted=True,
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()
    listed = await client.get("/repos?limit=1", headers=_auth(token))
    assert listed.status_code == 200
    assert [row["name"] for row in listed.json()["repositories"]] == ["mine"]


async def test_event_stream_resumes_after_the_last_event_id(
    api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]],
) -> None:
    client, settings, maker = api
    token = issue_dev_token(settings, "111", "gauri")
    async with maker() as session:
        installation = Installation(
            id="i",
            github_installation_id=1,
            account_login="gauri",
            account_type="User",
            member_github_user_ids=["111"],
            created_at=datetime.now(UTC),
        )
        repository = Repository(
            id="r",
            installation_id="i",
            github_repo_id=1,
            owner="chopragauri",
            name="demo",
            default_branch="main",
            allowlisted=True,
            created_at=datetime.now(UTC),
        )
        issue = Issue(
            id="iss",
            repository_id="r",
            github_issue_number=1,
            title="t",
            body="",
            state="open",
            updated_at=datetime.now(UTC),
        )
        run = AgentRun(
            id="run",
            repository_id="r",
            issue_id="iss",
            status="completed",
            thread_id="run",
            idempotency_key="run:run",
            prompt_version="v1",
            requested_by="111",
            created_at=datetime.now(UTC),
        )
        session.add(installation)
        await session.flush()
        session.add(repository)
        await session.flush()
        session.add(issue)
        await session.flush()
        session.add(run)
        await session.flush()
        for seq, name in ((1, "queued"), (2, "gate")):
            session.add(
                RunEvent(
                    id=new_id(),
                    run_id="run",
                    seq=seq,
                    event_type=name,
                    payload={"seq": seq},
                    created_at=datetime.now(UTC),
                )
            )
        await session.commit()
    async with client.stream("GET", "/runs/run/events", headers={**_auth(token), "Last-Event-ID": "1"}) as response:
        body = await response.aread()
    text = body.decode()
    assert "id: 2" in text
    assert "id: 1\n" not in text
    assert "event: end" in text


async def test_rate_limit(api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]]) -> None:
    client, settings, maker = api
    settings.max_runs_per_hour = 1
    token = issue_dev_token(settings, "111", "gauri")
    seeded = (await client.post("/dev/seed", headers=_auth(token))).json()
    async with maker() as session:
        session.add(
            AgentRun(
                id="existing",
                repository_id=seeded["repository_id"],
                issue_id=seeded["issue_id"],
                status="completed",
                thread_id="existing",
                idempotency_key="run:existing",
                prompt_version="v1",
                requested_by="111",
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()
    response = await client.post(
        "/runs",
        headers=_auth(token),
        json={"repository_id": seeded["repository_id"], "issue_id": seeded["issue_id"]},
    )
    assert response.status_code == 429


async def test_cancel_and_forbidden_repository(
    api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]],
) -> None:
    client, settings, maker = api
    token = issue_dev_token(settings, "111", "gauri")
    seeded = (await client.post("/dev/seed", headers=_auth(token))).json()
    async with maker() as session:
        run = AgentRun(
            id="queued-run",
            repository_id=seeded["repository_id"],
            issue_id=seeded["issue_id"],
            status="queued",
            thread_id="queued-run",
            idempotency_key="run:queued-run",
            prompt_version="v1",
            requested_by="111",
            created_at=datetime.now(UTC),
        )
        session.add(run)
        await session.commit()
    cancelled = await client.post("/runs/queued-run/cancel", headers=_auth(token))
    assert cancelled.json()["status"] == "cancelled"
    stranger = issue_dev_token(settings, "222", "other")
    denied = await client.post(
        "/runs",
        headers=_auth(stranger),
        json={"repository_id": seeded["repository_id"], "issue_id": seeded["issue_id"]},
    )
    assert denied.status_code == 403


async def test_start_review_and_approve(
    api: tuple[AsyncClient, Settings, async_sessionmaker[AsyncSession]],
) -> None:
    client, settings, _maker = api
    token = issue_dev_token(settings, "111", "gauri")
    seeded = (await client.post("/dev/seed", headers=_auth(token))).json()
    started = await client.post("/runs", headers=_auth(token), json=seeded)
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    status = ""
    current = await client.get(f"/runs/{run_id}", headers=_auth(token))
    for _ in range(80):
        current = await client.get(f"/runs/{run_id}", headers=_auth(token))
        status = current.json()["status"]
        if status in {"waiting_approval", "failed", "gave_up", "completed"}:
            break
        await asyncio.sleep(0.5)
    assert status == "waiting_approval", current.text
    approved = await client.post(
        f"/runs/{run_id}/approval",
        headers=_auth(token),
        json={"decision": "approve", "comment": "ship it"},
    )
    assert approved.status_code == 200
    for _ in range(40):
        current = await client.get(f"/runs/{run_id}", headers=_auth(token))
        status = current.json()["status"]
        if status in {"completed", "failed", "gave_up"}:
            break
        await asyncio.sleep(0.25)
    body = current.json()
    assert body["status"] == "completed", body
    assert body["pull_request"]["url"].endswith("/pull/1")


async def test_only_one_worker_gets_the_lease() -> None:
    import os

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from patchpilot.config import sync_database_url

    url = os.environ.get("DATABASE_URL", "postgresql+asyncpg://gaurichopra@localhost:5432/patchpilot_test")
    config = Config("apps/api/alembic.ini")
    config.set_main_option("sqlalchemy.url", sync_database_url(url))
    try:
        command.upgrade(config, "head")
    except OperationalError:
        if os.environ.get("DATABASE_URL"):
            raise
        pytest.skip("Postgres is not available for the lease test")
        return
    engine = create_engine(url)
    maker = create_sessionmaker(engine)
    async with maker() as session:
        await session.execute(text("DELETE FROM agent_runs WHERE id = 'lease-run'"))
        await session.execute(text("DELETE FROM issues WHERE id = 'lease-iss'"))
        await session.execute(text("DELETE FROM repositories WHERE id = 'lease-r'"))
        await session.execute(text("DELETE FROM installations WHERE id = 'lease-i'"))
        await session.commit()
    async with maker() as session:
        session.add(
            Installation(
                id="lease-i",
                github_installation_id=99,
                account_login="gauri",
                account_type="User",
                member_github_user_ids=["111"],
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()
        session.add(
            Repository(
                id="lease-r",
                installation_id="lease-i",
                github_repo_id=99,
                owner="chopragauri",
                name="lease",
                default_branch="main",
                allowlisted=True,
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()
        session.add(
            Issue(
                id="lease-iss",
                repository_id="lease-r",
                github_issue_number=1,
                title="t",
                body="",
                state="open",
                updated_at=datetime.now(UTC),
            )
        )
        await session.flush()
        session.add(
            AgentRun(
                id="lease-run",
                repository_id="lease-r",
                issue_id="lease-iss",
                status="queued",
                thread_id="lease-run",
                idempotency_key="run:lease-run",
                prompt_version="v1",
                requested_by="111",
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()

    async def grab(worker: str) -> bool:
        async with maker() as session:
            allowed = await acquire_lease(session, "lease-run", worker)
            await session.commit()
            return allowed

    results = await asyncio.gather(grab("a"), grab("b"))
    assert results.count(True) == 1
    await engine.dispose()
