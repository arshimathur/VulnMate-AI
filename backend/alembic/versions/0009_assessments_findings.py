"""Add assessment orchestration and workspace-scoped findings.

Revision ID: 0009_assessments_findings
Revises: 0008_persistent_learning
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_assessments_findings"
down_revision: Union[str, None] = "0008_persistent_learning"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("asset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("scope_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("assessment_type", sa.String(40), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_value", sa.String(2048), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("authorization_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(60), nullable=True),
        sa.Column("findings_count", sa.Integer(), nullable=False),
        sa.Column("risk_summary", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft','pending_authorization','queued','running','completed','failed','cancelled')", name="ck_assessments_status"),
        sa.CheckConstraint("assessment_type IN ('web_baseline','tls_observation','configuration_review')", name="ck_assessments_type"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id", "asset_id"], ["assets.workspace_id", "assets.id"], ondelete="RESTRICT", name="fk_assessment_asset_workspace"),
        sa.ForeignKeyConstraint(["scope_id"], ["asset_scopes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_assessments_workspace_id"),
    )
    op.create_index("ix_assessments_workspace_created", "assessments", ["workspace_id", "created_at"])
    op.create_index("ix_assessments_workspace_status", "assessments", ["workspace_id", "status"])

    op.create_table(
        "findings",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("assessment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("asset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("evidence_source", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("cvss_score", sa.Float(), nullable=True),
        sa.Column("cvss_version", sa.String(10), nullable=True),
        sa.Column("cvss_verified", sa.Boolean(), nullable=False),
        sa.Column("cwe_id", sa.String(20), nullable=True),
        sa.Column("owasp_category", sa.String(80), nullable=True),
        sa.Column("affected_component", sa.String(500), nullable=True),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("impact", sa.Text(), nullable=True),
        sa.Column("remediation", sa.Text(), nullable=True),
        sa.Column("verification_guidance", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("remediation_notes", sa.Text(), nullable=True),
        sa.Column("fix_verified", sa.Boolean(), nullable=False),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("severity IN ('critical','high','medium','low','informational','unknown')", name="ck_findings_severity"),
        sa.CheckConstraint("status IN ('open','confirmed','in_progress','fixed','accepted_risk','false_positive')", name="ck_findings_status"),
        sa.CheckConstraint("cvss_score IS NULL OR (cvss_score >= 0 AND cvss_score <= 10)", name="ck_findings_cvss_range"),
        sa.CheckConstraint("cvss_score IS NULL OR cvss_verified = 0", name="ck_findings_user_scores_unverified"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id", "asset_id"], ["assets.workspace_id", "assets.id"], ondelete="RESTRICT", name="fk_findings_asset_workspace"),
        sa.ForeignKeyConstraint(["workspace_id", "assessment_id"], ["assessments.workspace_id", "assessments.id"], ondelete="RESTRICT", name="fk_findings_assessment_workspace"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_findings_workspace_status_severity", "findings", ["workspace_id", "status", "severity"])
    op.create_index("ix_findings_workspace_asset", "findings", ["workspace_id", "asset_id"])
    op.create_index("ix_findings_workspace_detected", "findings", ["workspace_id", "last_detected_at"])

    op.create_table(
        "finding_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("finding_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("previous_status", sa.String(30), nullable=True),
        sa.Column("new_status", sa.String(30), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("event_type IN ('created','status_changed','remediation_updated','fix_verification_requested')", name="ck_finding_events_type"),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_finding_events_finding_time", "finding_events", ["finding_id", "created_at"])
    if op.get_bind().dialect.name == "sqlite":
        op.execute("CREATE TRIGGER trg_finding_events_no_update BEFORE UPDATE ON finding_events BEGIN SELECT RAISE(ABORT, 'finding history is append-only'); END")
        op.execute("CREATE TRIGGER trg_finding_events_no_delete BEFORE DELETE ON finding_events BEGIN SELECT RAISE(ABORT, 'finding history is append-only'); END")


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_finding_events_no_delete")
        op.execute("DROP TRIGGER IF EXISTS trg_finding_events_no_update")
    op.drop_index("ix_finding_events_finding_time", table_name="finding_events")
    op.drop_table("finding_events")
    op.drop_index("ix_findings_workspace_detected", table_name="findings")
    op.drop_index("ix_findings_workspace_asset", table_name="findings")
    op.drop_index("ix_findings_workspace_status_severity", table_name="findings")
    op.drop_table("findings")
    op.drop_index("ix_assessments_workspace_status", table_name="assessments")
    op.drop_index("ix_assessments_workspace_created", table_name="assessments")
    op.drop_table("assessments")
