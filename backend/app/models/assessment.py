"""Workspace-scoped assessment orchestration and finding records."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (
        CheckConstraint("status IN ('draft','pending_authorization','queued','running','completed','failed','cancelled')", name="ck_assessments_status"),
        CheckConstraint("assessment_type IN ('web_baseline','tls_observation','configuration_review')", name="ck_assessments_type"),
        UniqueConstraint("workspace_id", "id", name="uq_assessments_workspace_id"),
        ForeignKeyConstraint(["workspace_id", "asset_id"], ["assets.workspace_id", "assets.id"], name="fk_assessment_asset_workspace", ondelete="RESTRICT"),
        Index("ix_assessments_workspace_created", "workspace_id", "created_at"),
        Index("ix_assessments_workspace_status", "workspace_id", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    scope_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("asset_scopes.id", ondelete="RESTRICT"), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    assessment_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_value: Mapped[str] = mapped_column(String(2048), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    authorization_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    risk_summary: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    findings: Mapped[list["Finding"]] = relationship(back_populates="assessment")


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint("severity IN ('critical','high','medium','low','informational','unknown')", name="ck_findings_severity"),
        CheckConstraint("status IN ('open','confirmed','in_progress','fixed','accepted_risk','false_positive')", name="ck_findings_status"),
        CheckConstraint("cvss_score IS NULL OR (cvss_score >= 0 AND cvss_score <= 10)", name="ck_findings_cvss_range"),
        CheckConstraint("cvss_score IS NULL OR cvss_verified = 0", name="ck_findings_user_scores_unverified"),
        ForeignKeyConstraint(["workspace_id", "asset_id"], ["assets.workspace_id", "assets.id"], name="fk_findings_asset_workspace", ondelete="RESTRICT"),
        ForeignKeyConstraint(["workspace_id", "assessment_id"], ["assessments.workspace_id", "assessments.id"], name="fk_findings_assessment_workspace", ondelete="RESTRICT"),
        Index("ix_findings_workspace_status_severity", "workspace_id", "status", "severity"),
        Index("ix_findings_workspace_asset", "workspace_id", "asset_id"),
        Index("ix_findings_workspace_detected", "workspace_id", "last_detected_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    assessment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_source: Mapped[str] = mapped_column(String(20), nullable=False, default="user_reported")
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    cvss_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    cvss_version: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cvss_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cwe_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cwe_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    owasp_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    affected_component: Mapped[str | None] = mapped_column(String(500), nullable=True)
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_guidance: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    remediation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    fix_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    last_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    assessment: Mapped[Assessment | None] = relationship(back_populates="findings")
    events: Mapped[list["FindingEvent"]] = relationship(back_populates="finding", cascade="all, delete-orphan", order_by="FindingEvent.created_at")


class FindingEvent(Base):
    __tablename__ = "finding_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('created','status_changed','remediation_updated','fix_verification_requested')", name="ck_finding_events_type"),
        Index("ix_finding_events_finding_time", "finding_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    finding_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    finding: Mapped[Finding] = relationship(back_populates="events")
