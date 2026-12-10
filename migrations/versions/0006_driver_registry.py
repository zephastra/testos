"""Driver configuration, node inventory, self-check tasks and pinned execution."""

import sqlalchemy as sa
from alembic import op

revision = "0006_driver_registry"
down_revision = "0005_test_traceability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("execution_binding", sa.JSON(), nullable=True))
    op.create_table(
        "driver_nodes",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("platform", sa.String(64), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("drivers", sa.JSON(), nullable=False),
    )
    op.create_table(
        "driver_settings",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("driver_id", sa.String(128), primary_key=True),
        sa.Column("settings", sa.JSON(), nullable=False),
    )
    op.create_table(
        "driver_tasks",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False, index=True),
        sa.Column("node_id", sa.String(128), nullable=False, index=True),
        sa.Column("driver_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    for table in ("driver_settings", "driver_tasks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY testos_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade() -> None:
    op.drop_table("driver_tasks")
    op.drop_table("driver_settings")
    op.drop_table("driver_nodes")
    op.drop_column("runs", "execution_binding")
