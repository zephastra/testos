"""Frozen regressions, execution provenance and scoped machine credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0009_regression_integrations"
down_revision = "0008_ai_tasks"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "regressions",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("baseline_run_id", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "regression_executions",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("run_id", sa.String(128), primary_key=True),
        sa.Column("regression_id", sa.String(128), nullable=False, index=True),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("baseline_run_id", sa.String(128)),
        sa.Column("build_ref", sa.String(256), nullable=False),
        sa.Column("commit_sha", sa.String(128), nullable=False),
        sa.Column("submitted_by", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "regression_id", "request_id", name="uq_regression_request"
        ),
    )
    op.create_table(
        "integration_tokens",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("regression_ids", sa.JSON(), nullable=False),
        sa.Column("allow_execute", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    for table in ("regressions", "regression_executions", "integration_tokens"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY testos_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade():
    for table in ("integration_tokens", "regression_executions", "regressions"):
        op.drop_table(table)
