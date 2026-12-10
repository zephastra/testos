"""persist object-level grants

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "audit_events",
        sa.Column("sequence", sa.BigInteger(), sa.Identity(), nullable=False),
    )
    op.create_unique_constraint(
        "uq_audit_events_sequence",
        "audit_events",
        ["sequence"],
    )
    op.create_table(
        "object_grants",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("resource_kind", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(128), nullable=False),
        sa.Column("principal_id", sa.String(128), nullable=False),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            "resource_kind",
            "resource_id",
            "principal_id",
            name="pk_object_grants",
        ),
    )
    op.create_index(
        "ix_object_grants_principal_id",
        "object_grants",
        ["principal_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_audit_events_sequence", "audit_events", type_="unique")
    op.drop_column("audit_events", "sequence")
    op.drop_index("ix_object_grants_principal_id", table_name="object_grants")
    op.drop_table("object_grants")
