"""identity, memberships, workspaces, approvals and optional RLS

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenants_status", "tenants", ["status"])
    op.execute(
        sa.text(
            "INSERT INTO tenants (id, name, status) VALUES ('default', 'Default Tenant', 'ACTIVE') "
            "ON CONFLICT (id) DO NOTHING"
        )
    )
    op.create_table(
        "users",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(256), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(512), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "subject", name="uq_users_provider_subject"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("provider IN ('local', 'oidc')", name="ck_users_provider"),
        sa.CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="ck_users_status"),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_status", "users", ["status"])
    op.create_table(
        "memberships",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("principal_id", sa.String(128), nullable=False),
        sa.Column("roles", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("tenant_id", "user_id"),
        sa.UniqueConstraint("tenant_id", "principal_id", name="uq_memberships_tenant_principal"),
        sa.CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="ck_memberships_status"),
    )
    op.create_index("ix_memberships_principal_id", "memberships", ["principal_id"])
    op.create_index("ix_memberships_status", "memberships", ["status"])
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_table(
        "projects",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("workspace_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "workspace_id"], ["workspaces.tenant_id", "workspaces.id"]
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index("ix_projects_workspace_id", "projects", ["workspace_id"])
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("principal_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_token_hash", "sessions", ["token_hash"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table(
        "approvals",
        sa.Column("approval_id", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("requester_principal_id", sa.String(128), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approved_by", sa.String(128), nullable=True),
        sa.Column("approver_kind", sa.String(32), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("tenant_id", "approval_id"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'CONSUMED')",
            name="ck_approvals_status",
        ),
    )
    op.create_index("ix_approvals_request_hash", "approvals", ["request_hash"])
    op.create_index("ix_approvals_status", "approvals", ["status"])
    op.create_table(
        "audit_anchors",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("anchor_hash", sa.String(64), nullable=False),
        sa.Column("anchored_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("external_reference", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("anchor_hash", name="uq_audit_anchors_hash"),
        sa.UniqueConstraint("tenant_id", "sequence", name="uq_audit_anchors_tenant_sequence"),
    )
    op.create_index("ix_audit_anchors_tenant_id", "audit_anchors", ["tenant_id"])
    op.create_index("ix_audit_anchors_sequence", "audit_anchors", ["sequence"])

    # RLS is defense in depth. The application must use a non-superuser,
    # non-BYPASSRLS role and TESTOS_RLS_ENABLED=true before it has effect.
    op.execute(
        """
        DO $$
        DECLARE table_name text;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'scenarios', 'runs', 'artifacts', 'object_grants', 'audit_events',
                'experiments', 'memberships', 'workspaces', 'projects', 'approvals', 'audit_anchors'
            ] LOOP
                EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
                EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
                EXECUTE format(
                    'CREATE POLICY testos_tenant_isolation ON %I FOR ALL '
                    'USING (tenant_id = nullif(current_setting(''testos.tenant_id'', true), '''')) '
                    'WITH CHECK (tenant_id = '
                    'nullif(current_setting(''testos.tenant_id'', true), ''''))',
                    table_name
                );
            END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE table_name text;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'scenarios', 'runs', 'artifacts', 'object_grants', 'audit_events',
                'experiments', 'memberships', 'workspaces', 'projects', 'approvals', 'audit_anchors'
            ] LOOP
                EXECUTE format('DROP POLICY IF EXISTS testos_tenant_isolation ON %I', table_name);
                EXECUTE format('ALTER TABLE %I NO FORCE ROW LEVEL SECURITY', table_name);
                EXECUTE format('ALTER TABLE %I DISABLE ROW LEVEL SECURITY', table_name);
            END LOOP;
        END $$;
        """
    )
    for table in (
        "audit_anchors",
        "approvals",
        "sessions",
        "projects",
        "workspaces",
        "memberships",
        "users",
        "tenants",
    ):
        op.drop_table(table)
