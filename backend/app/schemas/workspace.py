from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


WorkspaceRoleInput = Literal["owner", "member"]


class WorkspaceUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MembershipCreate(BaseModel):
    user_id: UUID
    role: WorkspaceRoleInput = "member"


class MembershipRoleUpdate(BaseModel):
    role: WorkspaceRoleInput


class WorkspaceMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    email: str
    role: WorkspaceRoleInput
    created_at: datetime
