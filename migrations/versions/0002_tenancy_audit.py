"""add tenant ownership and audit chain

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "scenarios",
        sa.Column("owner_principal_id", sa.String(128), nullable=False, server_default="system"),
    )
    op.create_index(
        "ix_scenarios_owner_principal_id",
        "scenarios",
        ["owner_principal_id"],
    )
    op.alter_column("scenarios", "owner_principal_id", server_default=None)

    op.add_column(
        "runs",
        sa.Column("created_by", sa.String(128), nullable=False, server_default="system"),
    )
    op.create_index("ix_runs_created_by", "runs", ["created_by"])
    op.alter_column("runs", "created_by", server_default=None)

    op.drop_constraint("runs_idempotency_key_key", "runs", type_="unique")
    op.create_unique_constraint("uq_runs_tenant_key", "runs", ["tenant_id", "idempotency_key"])

    op.create_table(
        "audit_events",
        sa.Column("event_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_principal_id", sa.String(128), nullable=False),
        sa.Column("actor_kind", sa.String(32), nullable=False),
        sa.Column("action", sa.String(128), nullable=False),
        sa.Column("resource_kind", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(128), nullable=False),
        sa.Column("resource_owner_principal_id", sa.String(128), nullable=True),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.String(64), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=True),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("event_hash", name="uq_audit_events_event_hash"),
    )
    op.create_index("ix_audit_events_tenant_id", "audit_events", ["tenant_id"])
    op.create_index("ix_audit_events_occurred_at", "audit_events", ["occurred_at"])
    op.create_index("ix_audit_events_actor_principal_id", "audit_events", ["actor_principal_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_resource_id", "audit_events", ["resource_id"])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_constraint("uq_runs_tenant_key", "runs", type_="unique")
    op.create_unique_constraint("runs_idempotency_key_key", "runs", ["idempotency_key"])
    op.drop_index("ix_runs_created_by", table_name="runs")
    op.drop_column("runs", "created_by")
    op.drop_index("ix_scenarios_owner_principal_id", table_name="scenarios")
    op.drop_column("scenarios", "owner_principal_id")
