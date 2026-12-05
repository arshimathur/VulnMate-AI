from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class AuthUserResponse(BaseModel):
    id: UUID
    email: str


class AuthWorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    role: str


class AuthResponse(BaseModel):
    user: AuthUserResponse
    workspaces: list[AuthWorkspaceResponse]
    csrf_token: str
