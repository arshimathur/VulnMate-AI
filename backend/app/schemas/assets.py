"""API schemas for workspace asset inventory."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AssetTypeValue(StrEnum):
    DOMAIN = "domain"
    IP = "ip"
    WEB_APP = "web_app"


class AssetStatusValue(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class AssetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_type: AssetTypeValue
    value: str = Field(min_length=1, max_length=2048)
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)


class AssetMetadataUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    asset_type: AssetTypeValue
    canonical_value: str
    display_value: str
    display_name: str | None
    description: str | None
    status: AssetStatusValue
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class AssetListResponse(BaseModel):
    items: list[AssetResponse]
    total: int
    limit: int
    offset: int


class AssetScopeSummary(BaseModel):
    id: UUID
    asset_id: UUID | None
    status: str
    expires_at: datetime | None
    effective_status: str
    created_at: datetime
    updated_at: datetime

