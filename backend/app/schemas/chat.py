from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Mode = Literal["beginner", "expert"]


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    mode: Mode = "beginner"


class MessageCreate(BaseModel):
    role: Literal["user"] = "user"
    content: str = Field(min_length=1, max_length=8000)
    external_data_confirmed: bool = False


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    session_id: UUID
    role: str
    content: str
    provider: str
    model: str
    created_at: datetime


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    mode: Mode
    created_at: datetime
    updated_at: datetime


class SessionResponse(SessionSummary):
    messages: list[MessageResponse]


class AIStatusResponse(BaseModel):
    provider: str
    model: str
    simulated: bool
    ready: bool
