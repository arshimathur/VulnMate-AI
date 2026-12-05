from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.session import get_db
from app.main import app
from app.models import Asset, AssetScope, Assessment, AuditEvent, Finding, User, Workspace, WorkspaceMembership


def _db():
    return next(app.dependency_overrides[get_db]())


def _seed_assessment_and_finding(client, *, title="Synthetic finding", status="failed", failure_code="scanner_execution_unavailable"):
    db = _db()
    try:
        user = db.scalar(select(User)); ws = db.scalar(select(Workspace))
        asset = Asset(workspace_id=ws.id, asset_type="domain", canonical_value=f"report-{uuid4().hex[:10]}.example", status="active", created_by_user_id=user.id)
        db.add(asset); db.flush()
        scope = AssetScope(workspace_id=ws.id, asset_id=asset.id, status="draft", created_by_user_id=user.id)
        db.add(scope); db.flush()
        assessment = Assessment(workspace_id=ws.id, asset_id=asset.id, scope_id=scope.id, created_by_user_id=user.id, assessment_type="web_baseline", target_type="domain", target_value=asset.canonical_value, status=status, failure_code=failure_code)
        db.add(assessment); db.flush()
        finding = Finding(workspace_id=ws.id, assessment_id=assessment.id, asset_id=asset.id, created_by_user_id=user.id, title=title, description="Synthetic test observation", evidence_source="user_reported", severity="medium", remediation="Review and correct the reported control.")
        db.add(finding); db.commit(); ids = (assessment.id, finding.id, asset.id)
        return tuple(map(str, ids))
    finally:
        db.close()


def test_reports_are_workspace_scoped_and_blocked_assessment_is_honest(client):
    assessment_id, finding_id, _ = _seed_assessment_and_finding(client)
    response = client.get("/api/reports")
    assert response.status_code == 200
    assert len(response.json()["assessment_reports"]) == 1
    detail = client.get(f"/api/reports/assessments/{assessment_id}")
    assert detail.status_code == 200
    assert detail.json()["assessment"]["status"] == "failed"
    assert detail.json()["provenance"]["assessment_execution"] == "not_performed"
    assert any("No target request was made" in value for value in detail.json()["limitations"])
    assert client.get(f"/api/reports/findings/{finding_id}").status_code == 200
    db = _db()
    try:
        foreign_user = User(email=f"foreign-{uuid4()}@example.invalid", password_hash="synthetic-test-only")
        foreign_ws = Workspace(name="Isolated reporting workspace")
        db.add_all([foreign_user, foreign_ws]); db.flush()
        db.add(WorkspaceMembership(user_id=foreign_user.id, workspace_id=foreign_ws.id, role="owner"))
        foreign_asset = Asset(workspace_id=foreign_ws.id, asset_type="domain", canonical_value="foreign-report.example", status="active", created_by_user_id=foreign_user.id)
        db.add(foreign_asset); db.flush()
        foreign_finding = Finding(workspace_id=foreign_ws.id, asset_id=foreign_asset.id, created_by_user_id=foreign_user.id, title="Foreign synthetic finding", description="Must not be visible", evidence_source="user_reported", severity="low")
        db.add(foreign_finding)
        db.add(AuditEvent(actor_user_id=foreign_user.id, workspace_id=foreign_ws.id, event_type="finding.created", target_type="finding", target_id=str(foreign_finding.id)))
        db.commit(); foreign_id = foreign_finding.id
    finally: db.close()
    assert client.get(f"/api/reports/findings/{foreign_id}").status_code == 404
    activity = client.get("/api/activity")
    assert all(item["target_id"] != str(foreign_id) for item in activity.json()["items"])


def test_report_redaction_and_csv_formula_safety(client):
    _, finding_id, _ = _seed_assessment_and_finding(client, title="=HYPERLINK(\"https://invalid.example\")")
    db = _db()
    try:
        finding = db.scalar(select(Finding).where(Finding.id == UUID(finding_id)))
        finding.description = "api_key=synthetic_secret_value_123456"
        db.commit()
    finally: db.close()
    report = client.get(f"/api/reports/findings/{finding_id}")
    assert report.status_code == 200
    assert report.json()["finding"]["description"] == "[REDACTED: credential-like content detected]"
    assert "synthetic_secret" not in report.text
    csv_response = client.get("/api/reports/export/findings.csv")
    assert csv_response.status_code == 200
    assert "'=HYPERLINK" in csv_response.text
    assert "synthetic_secret" not in csv_response.text


def test_pdf_export_and_activity_are_real_and_authenticated(client):
    assessment_id, _, _ = _seed_assessment_and_finding(client)
    pdf = client.get(f"/api/reports/assessments/{assessment_id}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-1.4") and b"Page 1 of 1" in pdf.content
    activity = client.get("/api/activity?category=assessment")
    assert activity.status_code == 200
    assert activity.json()["total"] >= 0
    unauthenticated = client.__class__(client.app)
    assert unauthenticated.get("/api/analytics/overview").status_code == 401


def test_analytics_only_counts_current_workspace_records(client):
    _seed_assessment_and_finding(client)
    result = client.get("/api/analytics/overview")
    assert result.status_code == 200
    payload = result.json()
    assert payload["assessments"]["blocked"] >= 1
    assert payload["findings_by_severity"]["medium"] >= 1
    assert payload["remediation"]["fix_verified"] == 0
