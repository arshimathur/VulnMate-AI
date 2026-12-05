from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ReportSummary(BaseModel):
    report_id: str
    report_type: Literal["assessment", "finding"]
    title: str
    status: str
    generated_on_demand: bool = True
    created_at: datetime
    asset_id: UUID
    asset_label: str
    finding_count: int = 0


class ReportIndexResponse(BaseModel):
    assessment_reports: list[ReportSummary]
    finding_reports: list[ReportSummary]


class ReportListResponse(BaseModel):
    items: list[ReportSummary]
    total: int
    limit: int
    offset: int


class ActivityRecord(BaseModel):
    id: str
    category: Literal["assessment", "finding", "workspace", "learning", "security"]
    event_type: str
    occurred_at: datetime
    target_type: str | None = None
    target_id: str | None = None
    actor_user_id: UUID | None = None
    lesson_id: str | None = None
    score: int | None = None


class ActivityResponse(BaseModel):
    items: list[ActivityRecord]
    total: int
    limit: int
    offset: int


class AnalyticsResponse(BaseModel):
    assets: dict[str, int]
    scopes: dict[str, int]
    assessments: dict[str, int]
    findings_by_severity: dict[str, int]
    findings_by_status: dict[str, int]
    remediation: dict[str, int]
    learning: dict[str, int | str | None]
    recent_activity: list[ActivityRecord]


class ReportFinding(BaseModel):
    id: UUID
    title: str
    description: str
    evidence: str | None
    evidence_source: str
    severity: str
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
    status: str
    remediation_notes: str | None
    fix_verified: bool
    first_detected_at: datetime
    last_detected_at: datetime
    history: list[dict]


class AssessmentReportResponse(BaseModel):
    generated_at: datetime
    report_id: str
    executive_summary: str
    assessment: dict
    asset: dict
    authorized_scope: dict
    findings_summary: dict
    findings: list[ReportFinding]
    recommendations: list[str]
    limitations: list[str]
    provenance: dict


class FindingReportResponse(BaseModel):
    generated_at: datetime
    report_id: str
    finding: ReportFinding
    asset: dict
    provenance: dict
