"""Store the on-disk workspace for a run that is waiting on approval.

Revision ID: 002
Revises: 001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("workspace_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "workspace_path")
