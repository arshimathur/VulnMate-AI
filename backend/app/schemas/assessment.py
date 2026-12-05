from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.privacy import contains_credential

AssessmentType = Literal["web_baseline", "tls_observation", "configuration_review"]
AssessmentStatus = Literal["draft", "pending_authorization", "queued", "running", "completed", "failed", "cancelled"]
FindingSeverity = Literal["critical", "high", "medium", "low", "informational", "unknown"]
FindingStatus = Literal["open", "confirmed", "in_progress", "fixed", "accepted_risk", "false_positive"]


class AssessmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    scope_id: UUID
    assessment_type: AssessmentType


class AuthorizationConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_authorization: bool


class AssessmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    workspace_id: UUID
    asset_id: UUID
    scope_id: UUID
    created_by_user_id: UUID
    assessment_type: AssessmentType
    target_type: str
    target_value: str
    status: AssessmentStatus
    authorization_confirmed_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    failure_code: str | None
    findings_count: int
    risk_summary: str | None
    created_at: datetime
    updated_at: datetime


class AssessmentListResponse(BaseModel):
    items: list[AssessmentResponse]
    total: int
    limit: int
    offset: int


class FindingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    assessment_id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=12000)
    evidence: str | None = Field(default=None, max_length=12000)
    severity: FindingSeverity = "unknown"
    cvss_score: float | None = Field(default=None, ge=0, le=10)
    cvss_version: Literal["3.0", "3.1", "4.0"] | None = None
    cwe_id: str | None = Field(default=None, pattern=r"^CWE-[0-9]{1,6}$", max_length=10)
    owasp_category: str | None = Field(default=None, max_length=80)
    affected_component: str | None = Field(default=None, max_length=500)
    root_cause: str | None = Field(default=None, max_length=8000)
    impact: str | None = Field(default=None, max_length=8000)
    remediation: str | None = Field(default=None, max_length=8000)
    verification_guidance: str | None = Field(default=None, max_length=8000)

    @model_validator(mode="after")
    def reject_credential_content(self):
        for value in (self.title, self.description, self.evidence, self.affected_component, self.root_cause, self.impact, self.remediation, self.verification_guidance):
            if value is not None and contains_credential(value):
                raise ValueError("Finding content is invalid.")
        if (self.cvss_score is None) != (self.cvss_version is None):
            raise ValueError("A CVSS score and version must be provided together.")
        return self


class FindingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: FindingStatus | None = None
    remediation_notes: str | None = Field(default=None, max_length=8000)

    @field_validator("remediation_notes")
    @classmethod
    def reject_credentials(cls, value: str | None) -> str | None:
        if value is not None and contains_credential(value):
            raise ValueError("Finding content is invalid.")
        return value

    @model_validator(mode="after")
    def require_change(self):
        if self.status is None and self.remediation_notes is None:
            raise ValueError("At least one supported finding update is required.")
        return self


class FindingEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    event_type: str
    previous_status: str | None
    new_status: str | None
    created_at: datetime


class FindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    workspace_id: UUID
    assessment_id: UUID | None
    asset_id: UUID
    created_by_user_id: UUID
    title: str
    description: str
    evidence: str | None
    evidence_source: str
    severity: FindingSeverity
    cvss_score: float | None
    cvss_version: str | None
    cvss_verified: bool
    cwe_id: str | None
    cwe_verified: bool
    owasp_category: str | None
    affected_component: str | None
    root_cause: str | None
    impact: str | None
    remediation: str | None
    verification_guidance: str | None
    status: FindingStatus
    remediation_notes: str | None
    fix_verified: bool
    first_detected_at: datetime
    last_detected_at: datetime
    created_at: datetime
    updated_at: datetime
    events: list[FindingEventResponse] = Field(default_factory=list)


class FindingListResponse(BaseModel):
    items: list[FindingResponse]
    total: int
    counts: dict[str, int]
    limit: int
    offset: int


class FindingAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["beginner", "expert"] = "beginner"
    external_data_confirmed: bool = False


class FindingAnalysisResponse(BaseModel):
    provider: str
    model: str
    simulated: bool
    advisory: Literal[True] = True
    analysis: str
