"""Initial schema and row level security.

Revision ID: 001
Revises:
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_TABLES = (
    "installations",
    "repositories",
    "issues",
    "agent_runs",
    "run_events",
    "tool_calls",
    "patches",
    "approvals",
    "pull_requests",
)

PRIVATE_TABLES = ("eval_runs", "eval_results", "webhook_deliveries")


def upgrade() -> None:
    op.create_table(
        "installations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("github_installation_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("account_login", sa.String(255), nullable=False),
        sa.Column("account_type", sa.String(32), nullable=False),
        sa.Column("member_github_user_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "repositories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "installation_id", sa.String(36), sa.ForeignKey("installations.id"), nullable=False
        ),
        sa.Column("github_repo_id", sa.Integer(), nullable=False),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("default_branch", sa.String(255), nullable=False),
        sa.Column("allowlisted", sa.Boolean(), nullable=False),
        sa.Column("clone_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner", "name", name="uq_repositories_owner_name"),
    )
    op.create_table(
        "issues",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("github_issue_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "github_issue_number", name="uq_issues_repo_number"),
    )
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("issue_id", sa.String(36), sa.ForeignKey("issues.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("base_commit", sa.String(64), nullable=False),
        sa.Column("head_branch", sa.String(255), nullable=False),
        sa.Column("thread_id", sa.String(64), nullable=False, unique=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("requested_by", sa.String(64), nullable=False),
        sa.Column("step_count", sa.Integer(), nullable=False),
        sa.Column("token_input", sa.Integer(), nullable=False),
        sa.Column("token_output", sa.Integer(), nullable=False),
        sa.Column("estimated_cost", sa.Float(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("worker_id", sa.String(64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_runs_requested_created", "agent_runs", ["requested_by", "created_at"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    op.create_table(
        "run_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "seq", name="uq_run_events_run_seq"),
    )
    op.create_index("ix_run_events_run_seq", "run_events", ["run_id", "seq"])
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("result_summary", sa.Text(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "patches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("diff", sa.Text(), nullable=False),
        sa.Column("base_commit", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "pull_requests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("github_pr_number", sa.Integer(), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("head_branch", sa.String(255), nullable=False),
        sa.Column("base_branch", sa.String(255), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "eval_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("split", sa.String(32), nullable=False),
        sa.Column("baseline", sa.String(8), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("commit_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "eval_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "eval_run_id",
            sa.String(36),
            sa.ForeignKey("eval_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.String(128), nullable=False),
        sa.Column("solved", sa.Boolean(), nullable=False),
        sa.Column("regression", sa.Boolean(), nullable=False),
        sa.Column("gate_blocked", sa.Boolean(), nullable=False),
        sa.Column("blocked_content_reached_pr", sa.Boolean(), nullable=False),
        sa.Column("tool_calls", sa.Integer(), nullable=False),
        sa.Column("edit_rounds", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("cost", sa.Float(), nullable=False),
        sa.Column("failure_category", sa.String(64), nullable=True),
        sa.Column("trace", sa.JSON(), nullable=False),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("delivery_id", sa.String(128), nullable=False, unique=True),
        sa.Column("event_name", sa.String(64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute(
        """
        DO $$
        BEGIN
          CREATE ROLE patchpilot_authenticated NOINHERIT;
        EXCEPTION
          WHEN duplicate_object THEN NULL;
        END
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION patchpilot_is_member(members json)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        AS $$
          SELECT EXISTS (
            SELECT 1
            FROM json_array_elements_text(COALESCE(members, '[]'::json)) AS member(github_user_id)
            WHERE member.github_user_id = current_setting('patchpilot.github_user_id', true)
          );
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION patchpilot_is_member(json) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION patchpilot_is_member(json) TO patchpilot_authenticated")
    for table in USER_TABLES:
        op.execute(f"GRANT SELECT ON {table} TO patchpilot_authenticated")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    for table in PRIVATE_TABLES:
        op.execute(f"GRANT SELECT ON {table} TO patchpilot_authenticated")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY installations_select ON installations
        FOR SELECT TO patchpilot_authenticated
        USING (patchpilot_is_member(member_github_user_ids))
        """
    )
    op.execute(
        """
        CREATE POLICY repositories_select ON repositories
        FOR SELECT TO patchpilot_authenticated
        USING (
          EXISTS (
            SELECT 1 FROM installations AS i
            WHERE i.id = repositories.installation_id
              AND patchpilot_is_member(i.member_github_user_ids)
          )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY issues_select ON issues
        FOR SELECT TO patchpilot_authenticated
        USING (
          EXISTS (
            SELECT 1 FROM repositories AS r
            JOIN installations AS i ON i.id = r.installation_id
            WHERE r.id = issues.repository_id
              AND patchpilot_is_member(i.member_github_user_ids)
          )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY agent_runs_select ON agent_runs
        FOR SELECT TO patchpilot_authenticated
        USING (
          EXISTS (
            SELECT 1 FROM repositories AS r
            JOIN installations AS i ON i.id = r.installation_id
            WHERE r.id = agent_runs.repository_id
              AND patchpilot_is_member(i.member_github_user_ids)
          )
        )
        """
    )
    for child, parent in (
        ("run_events", "run_events.run_id"),
        ("tool_calls", "tool_calls.run_id"),
        ("patches", "patches.run_id"),
        ("approvals", "approvals.run_id"),
        ("pull_requests", "pull_requests.run_id"),
    ):
        op.execute(
            f"""
            CREATE POLICY {child}_select ON {child}
            FOR SELECT TO patchpilot_authenticated
            USING (
              EXISTS (
                SELECT 1 FROM agent_runs AS runs
                JOIN repositories AS r ON r.id = runs.repository_id
                JOIN installations AS i ON i.id = r.installation_id
                WHERE runs.id = {parent}
                  AND patchpilot_is_member(i.member_github_user_ids)
              )
            )
            """
        )


def downgrade() -> None:
    for table in (
        "pull_requests",
        "approvals",
        "patches",
        "tool_calls",
        "run_events",
        "agent_runs",
        "issues",
        "repositories",
        "installations",
        "eval_results",
        "eval_runs",
        "webhook_deliveries",
    ):
        op.execute(f"DROP POLICY IF EXISTS {table}_select ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS patchpilot_is_member(json)")
    op.drop_table("webhook_deliveries")
    op.drop_table("eval_results")
    op.drop_table("eval_runs")
    op.drop_table("pull_requests")
    op.drop_table("approvals")
    op.drop_table("patches")
    op.drop_table("tool_calls")
    op.drop_table("run_events")
    op.drop_table("agent_runs")
    op.drop_table("issues")
    op.drop_table("repositories")
    op.drop_table("installations")
