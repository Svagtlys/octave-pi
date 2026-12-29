"""agent messages: durable inter-agent inbox (AM #5 write-side)

Revision ID: c4a7e2b9d1f3
Revises: b7c1d4e2f5a8
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import octave.db.models.base

revision: str = "c4a7e2b9d1f3"
down_revision: str | None = "b7c1d4e2f5a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_messages",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("from_agent_id", sa.Text(), nullable=True),
        sa.Column("to_agent_id", sa.Text(), nullable=True),
        sa.Column("from_name", sa.Text(), nullable=False),
        sa.Column("to_name", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "injected_at", octave.db.models.base.UTCDateTime(), nullable=True
        ),
        sa.Column(
            "created_at",
            octave.db.models.base.UTCDateTime(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["from_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["to_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_messages_to_injected",
        "agent_messages",
        ["to_agent_id", "injected_at"],
    )
    op.create_index(
        "ix_agent_messages_from_created",
        "agent_messages",
        ["from_agent_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_agent_messages_from_created", table_name="agent_messages")
    op.drop_index("ix_agent_messages_to_injected", table_name="agent_messages")
    op.drop_table("agent_messages")
