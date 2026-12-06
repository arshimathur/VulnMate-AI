"""Workspace-scoped, on-demand reports and real-data dashboard summaries."""
from __future__ import annotations

import csv
import io
import textwrap
from datetime import date, datetime, time as dt_time, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.ai.privacy import redact_if_credential_detected
from app.models.assets import Asset, AssetScope, ScopeRule
from app.models.assessment import Assessment, Finding, FindingEvent
from app.models.identity import AuditEvent
from app.models.learning import LearningActivity, LearningProgress, QuizAttempt, LabAttempt, Achievement
from app.services.authorization import WorkspaceAccess


def _safe(value):
    if value is None:
        return None
    return redact_if_credential_detected(str(value))


def _asset_label(asset: Asset) -> str:
    return _safe(asset.display_name or asset.canonical_value) or "[redacted]"


def list_reports(db: Session, access: WorkspaceAccess, *, limit: int = 50, offset: int = 0) -> dict:
    wid = access.workspace.id
    assessments = db.scalars(select(Assessment).where(Assessment.workspace_id == wid).order_by(Assessment.created_at.desc(), Assessment.id).limit(limit).offset(offset)).all()
    findings = db.scalars(select(Finding).where(Finding.workspace_id == wid).order_by(Finding.created_at.desc(), Finding.id).limit(limit).offset(offset)).all()
    asset_ids = {row.asset_id for row in (*assessments, *findings)}
    assets = {row.id: row for row in db.scalars(select(Asset).where(Asset.workspace_id == wid, Asset.id.in_(asset_ids))).all()} if asset_ids else {}
    assessment_counts = dict(db.execute(select(Finding.assessment_id, func.count()).where(Finding.workspace_id == wid, Finding.assessment_id.is_not(None)).group_by(Finding.assessment_id)).all())
    return {
        "assessment_reports": [{"report_id": str(row.id), "report_type": "assessment", "title": f"Assessment · {_asset_label(assets[row.asset_id])}" if row.asset_id in assets else "Assessment report", "status": row.status, "generated_on_demand": True, "created_at": row.created_at, "asset_id": row.asset_id, "asset_label": _asset_label(assets[row.asset_id]) if row.asset_id in assets else "Workspace asset", "finding_count": assessment_counts.get(row.id, 0)} for row in assessments],
        "finding_reports": [{"report_id": str(row.id), "report_type": "finding", "title": _safe(row.title) or "[redacted]", "status": row.status, "generated_on_demand": True, "created_at": row.created_at, "asset_id": row.asset_id, "asset_label": _asset_label(assets[row.asset_id]) if row.asset_id in assets else "Workspace asset", "finding_count": 1} for row in findings],
    }


def _finding_payload(row: Finding) -> dict:
    return {"id": row.id, "title": _safe(row.title), "description": _safe(row.description), "evidence": _safe(row.evidence), "evidence_source": row.evidence_source, "severity": row.severity, "cvss_score": row.cvss_score, "cvss_version": row.cvss_version, "cvss_verified": row.cvss_verified, "cwe_id": _safe(row.cwe_id), "cwe_verified": row.cwe_verified, "owasp_category": _safe(row.owasp_category), "affected_component": _safe(row.affected_component), "root_cause": _safe(row.root_cause), "impact": _safe(row.impact), "remediation": _safe(row.remediation), "verification_guidance": _safe(row.verification_guidance), "status": row.status, "remediation_notes": _safe(row.remediation_notes), "fix_verified": row.fix_verified, "first_detected_at": row.first_detected_at, "last_detected_at": row.last_detected_at, "history": [{"event_type": event.event_type, "previous_status": event.previous_status, "new_status": event.new_status, "created_at": event.created_at} for event in row.events]}


def get_assessment_report(db: Session, access: WorkspaceAccess, report_id: UUID) -> dict | None:
    row = db.scalar(select(Assessment).where(Assessment.id == report_id, Assessment.workspace_id == access.workspace.id))
    if row is None:
        return None
    asset = db.scalar(select(Asset).where(Asset.id == row.asset_id, Asset.workspace_id == access.workspace.id))
    scope = db.scalar(select(AssetScope).where(AssetScope.id == row.scope_id, AssetScope.workspace_id == access.workspace.id).options(selectinload(AssetScope.evidence), selectinload(AssetScope.rules)))
    findings = db.scalars(select(Finding).where(Finding.workspace_id == access.workspace.id, Finding.assessment_id == row.id).options(selectinload(Finding.events)).order_by(Finding.created_at, Finding.id)).all()
    by_severity = {key: sum(f.severity == key for f in findings) for key in ("critical", "high", "medium", "low", "informational", "unknown")}
    status = scope.effective_status() if scope else "unavailable"
    limitations = []
    if row.failure_code == "scanner_execution_unavailable":
        limitations.append("Assessment execution is disabled. No target request was made and no scan was performed.")
    elif row.status != "completed":
        limitations.append("This assessment is not a completed scanner assessment. Do not interpret it as a scan result.")
    if not findings:
        limitations.append("No findings are associated with this assessment; this does not establish that the asset is vulnerability-free.")
    summary = (f"Assessment execution was blocked before any target request. {len(findings)} finding record(s) are associated with this assessment; their source and verification status are shown below." if row.failure_code == "scanner_execution_unavailable" else f"Assessment status is {row.status}. This report summarizes {len(findings)} associated finding record(s) and does not infer additional results.")
    return {"generated_at": datetime.now(timezone.utc), "report_id": f"assessment:{row.id}", "executive_summary": summary, "assessment": {"id": row.id, "type": row.assessment_type, "status": row.status, "failure_code": row.failure_code, "created_at": row.created_at, "updated_at": row.updated_at, "authorization_confirmed_at": row.authorization_confirmed_at, "started_at": row.started_at, "completed_at": row.completed_at, "target_type": row.target_type, "target_value": _safe(row.target_value)}, "asset": {"id": asset.id if asset else row.asset_id, "type": asset.asset_type if asset else None, "value": _safe(asset.canonical_value) if asset else "Unavailable", "label": _asset_label(asset) if asset else "Unavailable"}, "authorized_scope": {"id": scope.id if scope else row.scope_id, "stored_status": scope.status if scope else "unavailable", "effective_status": status, "expires_at": scope.expires_at if scope else None, "evidence_expiries": [item.expires_at for item in scope.evidence] if scope else [], "included_rule_count": sum(rule.effect == "include" for rule in scope.rules) if scope else 0, "excluded_rule_count": sum(rule.effect == "exclude" for rule in scope.rules) if scope else 0}, "findings_summary": {"total": len(findings), "by_severity": by_severity, "by_status": {key: sum(f.status == key for f in findings) for key in ("open", "confirmed", "in_progress", "fixed", "accepted_risk", "false_positive")}}, "findings": [_finding_payload(f) for f in findings], "recommendations": ["Review each reported finding with an authorized security professional.", "Use only a future isolated scanner workflow after destination pinning and redirect safeguards are implemented."] if findings else ["No findings are recorded. This is not evidence of a clean assessment."], "limitations": limitations, "provenance": {"assessment_execution": "not_performed" if row.failure_code == "scanner_execution_unavailable" else row.status, "finding_sources": sorted({f.evidence_source for f in findings}), "cvss_verified_count": sum(bool(f.cvss_verified) for f in findings), "cwe_verified_count": sum(bool(f.cwe_verified) for f in findings), "ai_generated_content": False}}


def get_finding_report(db: Session, access: WorkspaceAccess, report_id: UUID) -> dict | None:
    row = db.scalar(select(Finding).where(Finding.id == report_id, Finding.workspace_id == access.workspace.id).options(selectinload(Finding.events)))
    if row is None:
        return None
    asset = db.scalar(select(Asset).where(Asset.id == row.asset_id, Asset.workspace_id == access.workspace.id))
    return {"generated_at": datetime.now(timezone.utc), "report_id": f"finding:{row.id}", "finding": _finding_payload(row), "asset": {"id": asset.id if asset else row.asset_id, "type": asset.asset_type if asset else None, "value": _safe(asset.canonical_value) if asset else "Unavailable", "label": _asset_label(asset) if asset else "Unavailable"}, "provenance": {"source": row.evidence_source, "cvss_verified": row.cvss_verified, "cwe_verified": row.cwe_verified, "fix_verified": row.fix_verified, "ai_generated_content": False}}


def export_findings_csv(db: Session, access: WorkspaceAccess, *, severity: str | None = None, status: str | None = None) -> str:
    stmt = select(Finding).where(Finding.workspace_id == access.workspace.id)
    if severity: stmt = stmt.where(Finding.severity == severity)
    if status: stmt = stmt.where(Finding.status == status)
    rows = db.scalars(stmt.order_by(Finding.created_at.desc(), Finding.id).limit(5000)).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["id", "title", "severity", "status", "asset_id", "evidence_source", "cvss_score", "cvss_verified", "cwe_id", "cwe_verified", "remediation", "created_at"])
    def cell(value):
        text = _safe(value) or ""
        # Guard spreadsheet formula execution after CSV quoting.
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text
    for row in rows:
        writer.writerow([str(row.id), cell(row.title), row.severity, row.status, str(row.asset_id), row.evidence_source, row.cvss_score, row.cvss_verified, cell(row.cwe_id), row.cwe_verified, cell(row.remediation_notes), row.created_at.isoformat()])
    return output.getvalue()


def _pdf_text(value: str) -> str:
    return value.encode("cp1252", errors="replace").decode("cp1252").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_pdf(title: str, lines: list[str], generated_at: datetime | None = None) -> bytes:
    """Small dependency-free, paginated text PDF renderer for printable reports."""
    stamp = (generated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    wrapped = [part for line in lines for part in (textwrap.wrap(str(line), width=88) or [""])]
    pages = [wrapped[i:i + 42] for i in range(0, max(1, len(wrapped)), 42)]
    objects: list[bytes] = []
    page_ids = []
    font_id = 3
    page_tree_id = 2
    catalog_id = 1
    next_id = 4
    page_content_pairs = []
    for index, page_lines in enumerate(pages, 1):
        content_id, page_id = next_id, next_id + 1
        next_id += 2
        commands = ["BT", "/F1 18 Tf", "48 750 Td", f"({_pdf_text('VulnMate AI · ' + title)}) Tj", "/F1 9 Tf", "0 -20 Td", f"(Generated {stamp} · Page {index} of {len(pages)}) Tj", "/F1 10 Tf"]
        for line in page_lines:
            commands.extend(["0 -15 Td", f"({_pdf_text(line)}) Tj"])
        commands.append("ET")
        stream = "\n".join(commands).encode("cp1252", errors="replace")
        page_content_pairs.append((content_id, page_id, stream))
        page_ids.append(page_id)
    objects.extend([b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"])
    for content_id, page_id, stream in page_content_pairs:
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent {page_tree_id} 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode())
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{item} 0 R' for item in page_ids)}] /Count {len(page_ids)} >>".encode()
    result = bytearray(b"%PDF-1.4\n% VulnMate AI report\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref_offset = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root {catalog_id} 0 R >>\nstartxref\n{xref_offset}\n%%EOF".encode())
    return bytes(result)


def report_pdf_lines(report: dict, kind: str) -> list[str]:
    lines: list[str] = []
    def add(label, value): lines.append(f"{label}: {_safe(value) or 'Not provided'}")
    if kind == "assessment":
        a = report["assessment"]
        lines += [report["executive_summary"], ""]
        add("Asset", report["asset"]["label"]); add("Assessment type", a["type"]); add("Status", a["status"])
        for label, key in (("Created", "created_at"), ("Authorization confirmed", "authorization_confirmed_at"), ("Started", "started_at"), ("Completed", "completed_at")):
            add(label, a[key])
        add("Execution", report["provenance"]["assessment_execution"]); add("Scope status", report["authorized_scope"]["effective_status"])
        add("Scope expiry", report["authorized_scope"]["expires_at"]); lines += ["", "Finding summary"]
        for key, count in report["findings_summary"]["by_severity"].items(): add(key.title(), count)
        for finding in report["findings"]:
            lines += ["", f"{finding['severity'].upper()} · {finding['title']}"]
            add("Source", finding["evidence_source"]); add("Description", finding["description"]); add("Evidence", finding["evidence"]); add("Remediation", finding["remediation_notes"]); add("Remediation guidance", finding["remediation"]); add("Status", finding["status"])
        lines += ["", "Limitations"] + report["limitations"] + ["", "Recommendations"] + report["recommendations"]
    else:
        f = report["finding"]
        for key in ("title", "description", "severity", "cvss_score", "cvss_verified", "cwe_id", "cwe_verified", "owasp_category", "evidence_source", "evidence", "root_cause", "impact"):
            add(key.replace("_", " ").title(), f.get(key))
        add("Remediation", f.get("remediation_notes"))
        add("Remediation guidance", f.get("remediation"))
        add("Status", f.get("status"))
        add("Fix verified", f.get("fix_verified"))
        add("Affected asset", report["asset"]["label"]); lines += ["", "History"]
        for event in f["history"]: add(event["event_type"], event["created_at"])
        lines.append("A fixed workflow status is not technical verification.")
    return lines


def activity_records(db: Session, access: WorkspaceAccess, *, limit: int, offset: int, category: str | None = None, date_from: date | None = None, date_to: date | None = None) -> tuple[list[dict], int]:
    wid = access.workspace.id
    audit_predicates = [AuditEvent.workspace_id == wid]
    learning_predicates = [LearningActivity.workspace_id == wid, LearningActivity.user_id == access.user.id]
    if date_from:
        lower = datetime.combine(date_from, dt_time.min, tzinfo=timezone.utc)
        audit_predicates.append(AuditEvent.created_at >= lower); learning_predicates.append(LearningActivity.occurred_at >= lower)
    if date_to:
        upper = datetime.combine(date_to, dt_time.max, tzinfo=timezone.utc)
        audit_predicates.append(AuditEvent.created_at <= upper); learning_predicates.append(LearningActivity.occurred_at <= upper)
    if category == "learning":
        audit_predicates.append(AuditEvent.id.is_(None))
    elif category:
        learning_predicates.append(LearningActivity.id.is_(None))
        if category == "assessment": audit_predicates.append(AuditEvent.event_type.like("assessment.%"))
        elif category == "finding": audit_predicates.append(AuditEvent.event_type.like("finding.%"))
        elif category == "workspace": audit_predicates.append(or_(AuditEvent.event_type.like("workspace.%"), AuditEvent.event_type.like("asset.%"), AuditEvent.event_type.like("scope.%")))
        elif category == "security": audit_predicates.append(~or_(AuditEvent.event_type.like("assessment.%"), AuditEvent.event_type.like("finding.%"), AuditEvent.event_type.like("workspace.%"), AuditEvent.event_type.like("asset.%"), AuditEvent.event_type.like("scope.%")))
    audit_total = db.scalar(select(func.count()).select_from(AuditEvent).where(*audit_predicates)) or 0
    learning_total = db.scalar(select(func.count()).select_from(LearningActivity).where(*learning_predicates)) or 0
    fetch_count = limit + offset
    audits = db.scalars(select(AuditEvent).where(*audit_predicates).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(fetch_count)).all() if audit_predicates[-1] is not False else []
    learning = db.scalars(select(LearningActivity).where(*learning_predicates).order_by(LearningActivity.occurred_at.desc(), LearningActivity.id.desc()).limit(fetch_count)).all() if learning_predicates[-1] is not False else []
    items = []
    for row in audits:
        prefix = (row.event_type or "").split(".", 1)[0]
        cat = {"assessment": "assessment", "finding": "finding", "workspace": "workspace", "auth": "security", "asset": "workspace", "scope": "workspace"}.get(prefix, "security")
        items.append({"id": str(row.id), "category": cat, "event_type": _safe(row.event_type) or "security.event", "occurred_at": row.created_at, "target_type": _safe(row.target_type), "target_id": _safe(row.target_id), "actor_user_id": row.actor_user_id, "lesson_id": None, "score": None})
    for row in learning:
        items.append({"id": str(row.id), "category": "learning", "event_type": row.event_type, "occurred_at": row.occurred_at, "target_type": None, "target_id": None, "actor_user_id": row.user_id, "lesson_id": _safe(row.lesson_id), "score": row.score})
    items.sort(key=lambda item: (item["occurred_at"], item["id"]), reverse=True)
    if category == "learning": total = learning_total
    elif category: total = audit_total
    else: total = audit_total + learning_total
    return items[offset:offset + limit], total


def dashboard_analytics(db: Session, access: WorkspaceAccess) -> dict:
    wid = access.workspace.id
    def count(model, *predicates): return db.scalar(select(func.count()).select_from(model).where(model.workspace_id == wid, *predicates)) or 0
    assets = {key: count(Asset, Asset.status == key) for key in ("active", "archived")}
    scopes = db.scalars(select(AssetScope).where(AssetScope.workspace_id == wid).options(selectinload(AssetScope.evidence))).all()
    scope_counts = {key: sum(scope.effective_status() == key for scope in scopes) for key in ("draft", "active", "expired", "revoked")}
    assessment_rows = db.scalars(select(Assessment).where(Assessment.workspace_id == wid)).all()
    assessment_counts = {key: sum(row.status == key for row in assessment_rows) for key in ("draft", "pending_authorization", "queued", "running", "completed", "failed", "cancelled")}
    assessment_counts["blocked"] = sum(row.failure_code == "scanner_execution_unavailable" for row in assessment_rows)
    severity_rows = db.execute(select(Finding.severity, func.count()).where(Finding.workspace_id == wid).group_by(Finding.severity)).all()
    status_rows = db.execute(select(Finding.status, func.count()).where(Finding.workspace_id == wid).group_by(Finding.status)).all()
    status_counts = dict(status_rows)
    progress = db.scalar(select(LearningProgress).where(LearningProgress.workspace_id == wid, LearningProgress.user_id == access.user.id))
    quizzes = count(QuizAttempt, QuizAttempt.user_id == access.user.id)
    labs = count(LabAttempt, LabAttempt.user_id == access.user.id, LabAttempt.status == "completed")
    achievements = count(Achievement, Achievement.user_id == access.user.id)
    activity, _ = activity_records(db, access, limit=8, offset=0)
    return {"assets": assets, "scopes": scope_counts, "assessments": assessment_counts, "findings_by_severity": dict(severity_rows), "findings_by_status": {key: status_counts.get(key, 0) for key in ("open", "confirmed", "in_progress", "fixed", "accepted_risk", "false_positive")}, "remediation": {"total": sum(status_counts.values()), "fixed": status_counts.get("fixed", 0), "fix_verified": count(Finding, Finding.fix_verified.is_(True)), "verification_requested": count(FindingEvent, FindingEvent.event_type == "fix_verification_requested")}, "learning": {"completed_lessons": len(progress.completed_lessons) if progress else 0, "bookmarks": len(progress.bookmarks) if progress else 0, "quiz_attempts": quizzes, "completed_labs": labs, "achievements": achievements}, "recent_activity": activity}
