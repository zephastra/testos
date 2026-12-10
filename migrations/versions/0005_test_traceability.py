"""Versioned requirements, cases, datasets and immutable run bindings."""

import sqlalchemy as sa
from alembic import op

revision = "0005_test_traceability"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "test_assets",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("kind", sa.String(32), primary_key=True),
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("owner_principal_id", sa.String(128), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "run_traceability",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("run_id", sa.String(128), primary_key=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
    )
    for table in ("test_assets", "run_traceability"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY testos_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade() -> None:
    op.drop_table("run_traceability")
    op.drop_table("test_assets")
