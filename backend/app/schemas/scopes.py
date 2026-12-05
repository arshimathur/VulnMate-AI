"""API schemas for explicit workspace authorization scopes."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ScopeStatusValue(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"


class ScopeRuleTypeValue(StrEnum):
    DOMAIN = "domain"
    IP = "ip"
    CIDR = "cidr"
    WEB_URL = "web_url"


class ScopeRuleEffectValue(StrEnum):
    INCLUDE = "include"
    EXCLUDE = "exclude"


class EvidenceTypeValue(StrEnum):
    CONTRACT_REFERENCE = "contract_reference"
    TICKET_REFERENCE = "ticket_reference"
    EMAIL_REFERENCE = "email_reference"
    OTHER_REFERENCE = "other_reference"


class ScopeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID | None = None
    expires_at: datetime | None = None


class ScopeMetadataUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID | None = None
    expires_at: datetime | None = None


class ScopeRuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_type: ScopeRuleTypeValue
    effect: ScopeRuleEffectValue
    value: str = Field(min_length=1, max_length=2048)


class ScopeRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_type: ScopeRuleTypeValue | None = None
    effect: ScopeRuleEffectValue | None = None
    value: str | None = Field(default=None, min_length=1, max_length=2048)


class EvidenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_type: EvidenceTypeValue
    reference_code: str = Field(min_length=1, max_length=255)
    valid_from: datetime | None = None
    expires_at: datetime | None = None


class ScopeActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acknowledge_private_networks: bool = False


class ScopeRuleResponse(BaseModel):
    id: UUID
    rule_type: ScopeRuleTypeValue
    effect: ScopeRuleEffectValue
    canonical_value: str
    created_at: datetime


class EvidenceResponse(BaseModel):
    id: UUID
    evidence_type: EvidenceTypeValue
    reference_code: str
    valid_from: datetime | None
    expires_at: datetime | None
    created_by_user_id: UUID
    created_at: datetime


class ScopeResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    asset_id: UUID | None
    status: ScopeStatusValue
    effective_status: ScopeStatusValue
    expires_at: datetime | None
    activated_at: datetime | None
    revoked_at: datetime | None
    private_network_acknowledged_at: datetime | None
    private_network_acknowledged_by_user_id: UUID | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    rules: list[ScopeRuleResponse] = Field(default_factory=list)
    evidence: list[EvidenceResponse] = Field(default_factory=list)


class ScopeListResponse(BaseModel):
    items: list[ScopeResponse]
    total: int
    limit: int
    offset: int

