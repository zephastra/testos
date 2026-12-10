"""Explicit driver connections, configuration and node access."""

import sqlalchemy as sa
from alembic import op

revision = "0007_driver_lifecycle"
down_revision = "0006_driver_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_tasks", sa.Column("payload", sa.JSON(), nullable=False, server_default="{}")
    )
    op.create_table(
        "driver_node_access",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("node_id", sa.String(128), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "driver_installations",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False, index=True),
        sa.Column("driver_id", sa.String(128), nullable=False),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("probe", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "driver_id", "node_id", name="uq_driver_installation"),
    )
    # Preserve existing workspace/node connections. New workspaces require explicit onboarding.
    op.execute(
        "INSERT INTO driver_node_access SELECT t.id,n.id,n.id,true "
        "FROM tenants t CROSS JOIN driver_nodes n"
    )
    op.execute("""INSERT INTO driver_installations
        (id,tenant_id,driver_id,node_id,version,revision,enabled,status,configuration,probe,updated_at)
        SELECT md5(t.id||':'||n.id||':'||(d->'manifest'->>'id')),t.id,d->'manifest'->>'id',n.id,
        d->'manifest'->>'version',1,true,'READY','{}'::json,d->'probe',now()
        FROM tenants t CROSS JOIN driver_nodes n
        CROSS JOIN LATERAL json_array_elements(n.drivers) d""")
    for table in ("driver_installations", "driver_node_access"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY testos_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade() -> None:
    op.drop_table("driver_installations")
    op.drop_table("driver_node_access")
    op.drop_column("driver_tasks", "payload")
