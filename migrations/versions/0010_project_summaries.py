"""Project summaries are client claims only, never release evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0010_project_summaries"
down_revision = "0009_regression_integrations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "project_summaries",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("created_by", sa.String(128), primary_key=True),
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(128), nullable=False, index=True),
        sa.Column("metadata_only", sa.JSON(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE project_summaries ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE project_summaries FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY testos_tenant_isolation ON project_summaries FOR ALL "
            "USING (tenant_id = nullif(current_setting('testos.tenant_id', true), '')) "
            "WITH CHECK (tenant_id = nullif(current_setting('testos.tenant_id', true), ''))"
        )


def downgrade():
    op.drop_table("project_summaries")
