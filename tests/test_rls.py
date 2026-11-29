from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from patchpilot.config import sync_database_url

EXPOSED_TABLES = (
    "installations",
    "repositories",
    "issues",
    "agent_runs",
    "run_events",
    "tool_calls",
    "patches",
    "approvals",
    "pull_requests",
    "eval_runs",
    "eval_results",
    "webhook_deliveries",
)


def test_migration_enables_rls_on_every_exposed_table() -> None:
    source = Path("apps/api/alembic/versions/001_initial.py").read_text(encoding="utf-8")
    assert "ENABLE ROW LEVEL SECURITY" in source
    for table in EXPOSED_TABLES:
        assert f'"{table}"' in source


def _database_url() -> str:
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://gaurichopra@localhost:5432/patchpilot_test",
    )


def test_row_level_security_hides_other_installations() -> None:
    url = _database_url()
    sync_url = sync_database_url(url)
    config = Config("apps/api/alembic.ini")
    config.set_main_option("sqlalchemy.url", sync_url)
    try:
        command.upgrade(config, "head")
    except OperationalError:
        if os.environ.get("DATABASE_URL"):
            raise
        pytest.skip("Postgres is not available for the row level security test")

    engine = create_engine(sync_url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(
                text(
                    """
                    INSERT INTO installations (
                      id, github_installation_id, account_login, account_type,
                      member_github_user_ids, created_at
                    ) VALUES
                      ('i1', 1, 'alpha', 'User', '["111"]'::json, NOW()),
                      ('i2', 2, 'beta', 'User', '["222"]'::json, NOW())
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO repositories (
                      id, installation_id, github_repo_id, owner, name,
                      default_branch, allowlisted, clone_url, created_at
                    ) VALUES
                      ('r1', 'i1', 10, 'alpha', 'one', 'main', true, NULL, NOW()),
                      ('r2', 'i2', 11, 'beta', 'two', 'main', true, NULL, NOW())
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO eval_runs (
                      id, split, baseline, model, provider, prompt_version,
                      commit_hash, status, report, started_at
                    ) VALUES (
                      'e1', 'heldout', 'C', '', '', 'v1', 'abc', 'not_run', '{}'::json, NOW()
                    )
                    """
                )
            )
            connection.execute(text("SELECT set_config('patchpilot.github_user_id', '111', true)"))
            connection.execute(text("SET LOCAL ROLE patchpilot_authenticated"))
            visible = (
                connection.execute(text("SELECT id FROM repositories ORDER BY id")).scalars().all()
            )
            hidden_evals = connection.execute(text("SELECT id FROM eval_runs")).scalars().all()
            transaction.rollback()
    finally:
        engine.dispose()

    assert visible == ["r1"]
    assert hidden_evals == []
