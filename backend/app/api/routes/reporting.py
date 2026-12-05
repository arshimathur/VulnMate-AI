from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_workspace_access
from app.db.session import get_db
from app.schemas.reporting import ActivityResponse, AnalyticsResponse, AssessmentReportResponse, FindingReportResponse, ReportIndexResponse
from app.services.authorization import WorkspaceAccess
from app.services.reporting import activity_records, dashboard_analytics, export_findings_csv, get_assessment_report, get_finding_report, list_reports, render_pdf, report_pdf_lines

router = APIRouter(tags=["reporting"])


@router.get("/analytics/overview", response_model=AnalyticsResponse)
def analytics_overview(db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return dashboard_analytics(db, access)


@router.get("/activity", response_model=ActivityResponse)
def list_activity(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), category: str | None = Query(None, pattern="^(assessment|finding|workspace|learning|security)$"), date_from: date | None = None, date_to: date | None = None, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="Date range is invalid.")
    items, total = activity_records(db, access, limit=limit, offset=offset, category=category, date_from=date_from, date_to=date_to)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/reports", response_model=ReportIndexResponse)
def reports_index(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return list_reports(db, access, limit=limit, offset=offset)


@router.get("/reports/assessments/{report_id}", response_model=AssessmentReportResponse)
def assessment_report(report_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    value = get_assessment_report(db, access, report_id)
    if value is None: raise HTTPException(status_code=404, detail="Report not found.")
    return value


@router.get("/reports/assessments/{report_id}/pdf")
def assessment_report_pdf(report_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    value = get_assessment_report(db, access, report_id)
    if value is None: raise HTTPException(status_code=404, detail="Report not found.")
    body = render_pdf("Assessment report", report_pdf_lines(value, "assessment"), value["generated_at"])
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="assessment-{report_id}.pdf"'})


@router.get("/reports/findings/{report_id}", response_model=FindingReportResponse)
def finding_report(report_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    value = get_finding_report(db, access, report_id)
    if value is None: raise HTTPException(status_code=404, detail="Report not found.")
    return value


@router.get("/reports/findings/{report_id}/pdf")
def finding_report_pdf(report_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    value = get_finding_report(db, access, report_id)
    if value is None: raise HTTPException(status_code=404, detail="Report not found.")
    body = render_pdf("Vulnerability report", report_pdf_lines(value, "finding"), value["generated_at"])
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="finding-{report_id}.pdf"'})


@router.get("/reports/export/findings.csv")
def findings_csv(severity: str | None = Query(None, pattern="^(critical|high|medium|low|informational|unknown)$"), status: str | None = Query(None, pattern="^(open|confirmed|in_progress|fixed|accepted_risk|false_positive)$"), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    content = export_findings_csv(db, access, severity=severity, status=status)
    return Response(content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="vulnmate-findings.csv"'})
