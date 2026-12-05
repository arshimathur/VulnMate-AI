"""Workspace-owned assets and explicit authorization-scope metadata."""

from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AssetType(StrEnum):
    DOMAIN = "domain"
    IP = "ip"
    WEB_APP = "web_app"


class AssetStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ScopeStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    REVOKED = "revoked"


class ScopeRuleType(StrEnum):
    DOMAIN = "domain"
    IP = "ip"
    CIDR = "cidr"
    WEB_URL = "web_url"


class ScopeRuleEffect(StrEnum):
    INCLUDE = "include"
    EXCLUDE = "exclude"


class EvidenceType(StrEnum):
    CONTRACT_REFERENCE = "contract_reference"
    TICKET_REFERENCE = "ticket_reference"
    EMAIL_REFERENCE = "email_reference"
    OTHER_REFERENCE = "other_reference"


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint("asset_type IN ('domain', 'ip', 'web_app')", name="ck_assets_asset_type"),
        CheckConstraint("status IN ('active', 'archived')", name="ck_assets_status"),
        UniqueConstraint("workspace_id", "canonical_value", "asset_type", name="uq_assets_workspace_value_type"),
        # Composite key is the target of AssetScope's same-workspace reference.
        UniqueConstraint("workspace_id", "id", name="uq_assets_workspace_id_id"),
        Index("ix_assets_workspace_status_type", "workspace_id", "status", "asset_type"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    asset_type: Mapped[str] = mapped_column(String(20), nullable=False)
    canonical_value: Mapped[str] = mapped_column(String(2048), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=AssetStatus.ACTIVE.value)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    workspace: Mapped["Workspace"] = relationship(back_populates="assets")
    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_user_id])
    scopes: Mapped[list["AssetScope"]] = relationship(back_populates="asset", foreign_keys="AssetScope.asset_id")


class AssetScope(Base):
    __tablename__ = "asset_scopes"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'active', 'revoked')", name="ck_asset_scopes_status"),
        CheckConstraint("status <> 'active' OR expires_at IS NOT NULL", name="ck_asset_scopes_active_requires_expiry"),
        CheckConstraint("status = 'draft' OR activated_at IS NOT NULL", name="ck_asset_scopes_transition_has_activation_time"),
        CheckConstraint("status <> 'revoked' OR revoked_at IS NOT NULL", name="ck_asset_scopes_revocation_has_time"),
        CheckConstraint(
            "(private_network_acknowledged_at IS NULL AND private_network_acknowledged_by_user_id IS NULL) "
            "OR (private_network_acknowledged_at IS NOT NULL AND private_network_acknowledged_by_user_id IS NOT NULL)",
            name="ck_asset_scopes_private_ack_pair",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "asset_id"],
            ["assets.workspace_id", "assets.id"],
            name="fk_asset_scopes_asset_same_workspace",
            ondelete="RESTRICT",
        ),
        Index("ix_asset_scopes_workspace_status", "workspace_id", "status"),
        Index("ix_asset_scopes_asset_status", "asset_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    # Optional association is descriptive only. It grants no authority itself.
    asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ScopeStatus.DRAFT.value)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    private_network_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    private_network_acknowledged_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    workspace: Mapped["Workspace"] = relationship(back_populates="asset_scopes")
    asset: Mapped[Asset | None] = relationship(back_populates="scopes", foreign_keys=[asset_id])
    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_user_id])
    private_network_acknowledged_by: Mapped["User | None"] = relationship(
        foreign_keys=[private_network_acknowledged_by_user_id]
    )
    rules: Mapped[list["ScopeRule"]] = relationship(back_populates="scope", cascade="all, delete-orphan")
    evidence: Mapped[list["AuthorizationEvidence"]] = relationship(
        back_populates="scope", cascade="all, delete-orphan"
    )

    def effective_status(self, now: datetime | None = None) -> str:
        """Return the effective status without changing stored lifecycle state."""
        if self.status == ScopeStatus.ACTIVE.value:
            current = now or utc_now()
            if self.expires_at is None:
                return "expired"
            expiry = self.expires_at
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            if expiry <= current or not self.evidence:
                return "expired"
            for item in self.evidence:
                evidence_expiry = item.expires_at
                if evidence_expiry is None:
                    return "expired"
                if evidence_expiry.tzinfo is None:
                    evidence_expiry = evidence_expiry.replace(tzinfo=timezone.utc)
                if evidence_expiry <= current:
                    return "expired"
        return self.status


class ScopeRule(Base):
    __tablename__ = "scope_rules"
    __table_args__ = (
        CheckConstraint("rule_type IN ('domain', 'ip', 'cidr', 'web_url')", name="ck_scope_rules_type"),
        CheckConstraint("effect IN ('include', 'exclude')", name="ck_scope_rules_effect"),
        CheckConstraint("canonical_value NOT LIKE '%*%'", name="ck_scope_rules_no_wildcard"),
        UniqueConstraint(
            "scope_id", "effect", "rule_type", "canonical_value", name="uq_scope_rules_scope_effect_value"
        ),
        Index("ix_scope_rules_scope_effect", "scope_id", "effect"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    scope_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("asset_scopes.id", ondelete="CASCADE"), nullable=False
    )
    rule_type: Mapped[str] = mapped_column(String(20), nullable=False)
    effect: Mapped[str] = mapped_column(String(10), nullable=False)
    canonical_value: Mapped[str] = mapped_column(String(2048), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    scope: Mapped[AssetScope] = relationship(back_populates="rules")


class AuthorizationEvidence(Base):
    """Metadata-only pointer to evidence; file contents are never stored here."""

    __tablename__ = "authorization_evidence"
    __table_args__ = (
        CheckConstraint(
            "evidence_type IN ('contract_reference', 'ticket_reference', 'email_reference', 'other_reference')",
            name="ck_authorization_evidence_type",
        ),
        UniqueConstraint("scope_id", "evidence_type", "reference_code", name="uq_authorization_evidence_reference"),
        Index("ix_authorization_evidence_scope_expiry", "scope_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    scope_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("asset_scopes.id", ondelete="CASCADE"), nullable=False
    )
    evidence_type: Mapped[str] = mapped_column(String(30), nullable=False)
    reference_code: Mapped[str] = mapped_column(String(255), nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    scope: Mapped[AssetScope] = relationship(back_populates="evidence")
    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_user_id])

