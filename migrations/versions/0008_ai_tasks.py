"""AI provider secrets, immutable reviewed plans and isolated data leases."""

import sqlalchemy as sa
from alembic import op

revision = "0008_ai_tasks"
down_revision = "0007_driver_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_providers",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=True),
    )
    op.create_table(
        "ai_tasks",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False, index=True),
        sa.Column("principal_id", sa.String(128), nullable=False),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, index=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "data_leases",
        sa.Column("run_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False, index=True),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ai_targets",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("configuration", sa.JSON(), nullable=False),
    )
    for table in ("ai_providers", "ai_tasks", "data_leases", "ai_targets"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY testos_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade() -> None:
    for table in ("ai_targets", "data_leases", "ai_tasks", "ai_providers"):
        op.drop_table(table)
