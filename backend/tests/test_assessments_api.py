from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.session import get_db
from app.main import app
from app.models import Assessment, Asset, AssetScope, AuditEvent, AuthorizationEvidence, Finding, FindingEvent, ScopeRule, User, Workspace, WorkspaceMembership
from app.services import assessments as assessment_service


def _db():
    return next(app.dependency_overrides[get_db]())


def _authorized_asset_and_scope(client, value="assessment.example"):
    asset_response = client.post("/api/assets", json={"asset_type": "domain", "value": value})
    assert asset_response.status_code == 201
    asset = asset_response.json()
    expiry = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
    scope = client.post("/api/scopes", json={"asset_id": asset["id"], "expires_at": expiry})
    assert scope.status_code == 201
    scope_id = scope.json()["id"]
    assert client.post(f"/api/scopes/{scope_id}/rules", json={"rule_type": "domain", "effect": "include", "value": value}).status_code == 200
    evidence = client.post(f"/api/scopes/{scope_id}/evidence", json={"evidence_type": "contract_reference", "reference_code": "SYNTHETIC-TEST-REF", "expires_at": expiry})
    assert evidence.status_code == 201
    activated = client.post(f"/api/scopes/{scope_id}/activate", json={"acknowledge_private_networks": False})
    assert activated.status_code == 200
    return asset, activated.json()


def test_assessment_authorization_is_rechecked_and_execution_fails_closed(client, monkeypatch):
    asset, scope = _authorized_asset_and_scope(client)
    created = client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope["id"], "assessment_type": "web_baseline"})
    assert created.status_code == 201
    assessment_id = created.json()["id"]
    assert created.json()["status"] == "draft"
    authorized = client.post(f"/api/assessments/{assessment_id}/authorize", json={"confirm_authorization": True})
    assert authorized.status_code == 200
    assert authorized.json()["status"] == "queued"

    def network_must_not_run(*_args, **_kwargs):
        pytest.fail("Assessment execution must not contact a target in this phase.")

    monkeypatch.setattr("socket.create_connection", network_must_not_run)
    started = client.post(f"/api/assessments/{assessment_id}/start")
    assert started.status_code == 503
    assert "No target request was made" in started.json()["detail"]
    detail = client.get(f"/api/assessments/{assessment_id}").json()
    assert detail["status"] == "failed"
    assert detail["failure_code"] == "scanner_execution_unavailable"
    assert detail["started_at"] is None
    assert detail["findings_count"] == 0
    db = _db()
    try:
        assert db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.event_type == "assessment.execution_blocked")) == 1
    finally:
        db.close()


def test_assessment_rejects_asset_scope_mismatch_and_cross_workspace_ids(client):
    asset, scope = _authorized_asset_and_scope(client)
    other_asset, _ = _authorized_asset_and_scope(client, "other-assessment.example")
    mismatch = client.post("/api/assessments", json={"asset_id": other_asset["id"], "scope_id": scope["id"], "assessment_type": "web_baseline"})
    assert mismatch.status_code == 409

    db = _db()
    try:
        other_user = User(email=f"other-{uuid4()}@example.invalid", password_hash="test-only")
        other_workspace = Workspace(name="Other workspace")
        db.add_all([other_user, other_workspace]); db.flush()
        db.add(WorkspaceMembership(user_id=other_user.id, workspace_id=other_workspace.id, role="owner"))
        foreign_asset = Asset(workspace_id=other_workspace.id, asset_type="domain", canonical_value="foreign.example", status="active", created_by_user_id=other_user.id)
        db.add(foreign_asset); db.flush()
        foreign_scope = AssetScope(workspace_id=other_workspace.id, asset_id=foreign_asset.id, status="draft", created_by_user_id=other_user.id)
        db.add(foreign_scope); db.flush()
        foreign_assessment = Assessment(workspace_id=other_workspace.id, asset_id=foreign_asset.id, scope_id=foreign_scope.id, created_by_user_id=other_user.id, assessment_type="web_baseline", target_type="domain", target_value="foreign.example", status="draft")
        db.add(foreign_assessment); db.commit(); foreign_id = foreign_asset.id; foreign_assessment_id = foreign_assessment.id
    finally:
        db.close()
    foreign = client.post("/api/assessments", json={"asset_id": str(foreign_id), "scope_id": scope["id"], "assessment_type": "web_baseline"})
    assert foreign.status_code == 404
    assert client.get(f"/api/assessments/{foreign_assessment_id}").status_code == 404
    assert client.post(f"/api/assessments/{foreign_assessment_id}/authorize", json={"confirm_authorization": True}).status_code == 404
    assert client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope["id"], "assessment_type": "arbitrary_scan"}).status_code == 422


def _seed_scope(db, *, user_id, workspace_id, asset_id, value, status="active", scope_expiry=None, evidence_expiry=None, include_value=None, exclude_value=None, add_evidence=True):
    now = datetime.now(timezone.utc)
    scope_expiry = scope_expiry or now + timedelta(days=10)
    evidence_expiry = evidence_expiry or now + timedelta(days=10)
    row = AssetScope(
        workspace_id=workspace_id, asset_id=asset_id, status=status, expires_at=scope_expiry,
        created_by_user_id=user_id, activated_at=now if status in {"active", "revoked"} else None,
        revoked_at=now if status == "revoked" else None,
    )
    db.add(row); db.flush()
    db.add(ScopeRule(scope_id=row.id, rule_type="domain", effect="include", canonical_value=include_value or value))
    if exclude_value:
        db.add(ScopeRule(scope_id=row.id, rule_type="domain", effect="exclude", canonical_value=exclude_value))
    if add_evidence:
        db.add(AuthorizationEvidence(scope_id=row.id, evidence_type="contract_reference", reference_code=f"SYNTHETIC-{uuid4()}", valid_from=now - timedelta(days=1), expires_at=evidence_expiry, created_by_user_id=user_id))
    db.flush()
    return row


def test_eligible_scope_list_and_creation_fail_closed_for_ineligible_cases(client):
    asset, eligible = _authorized_asset_and_scope(client, "eligible.example")
    other_asset_response = client.post("/api/assets", json={"asset_type": "domain", "value": "other-linked.example"})
    assert other_asset_response.status_code == 201
    other_asset = other_asset_response.json()
    db = _db()
    try:
        user = db.scalar(select(User)); workspace = db.scalar(select(Workspace))
        expired = datetime.now(timezone.utc) - timedelta(days=1)
        invalid = [
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", status="draft"),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", status="revoked"),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", scope_expiry=expired),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", evidence_expiry=expired),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", add_evidence=False),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", include_value="different.example"),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(asset["id"]), value="eligible.example", exclude_value="eligible.example"),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=None, value="eligible.example"),
            _seed_scope(db, user_id=user.id, workspace_id=workspace.id, asset_id=UUID(other_asset["id"]), value="eligible.example"),
        ]
        db.commit()
        invalid_ids = [str(scope.id) for scope in invalid]
    finally:
        db.close()

    listed = client.get(f"/api/scopes/eligible-for-asset?asset_id={asset['id']}")
    assert listed.status_code == 200
    assert [scope["id"] for scope in listed.json()] == [eligible["id"]]
    assert client.get(f"/api/scopes/eligible-for-asset?asset_id={uuid4()}").status_code == 404
    for scope_id in invalid_ids:
        response = client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope_id, "assessment_type": "web_baseline"})
        assert response.status_code == 409


@pytest.mark.parametrize("invalidated_by", ["draft", "revoked", "expired_scope", "expired_evidence", "mismatched_asset"])
def test_assessment_authorization_revalidates_scope_and_association(client, invalidated_by):
    asset, scope = _authorized_asset_and_scope(client, f"recheck-{invalidated_by.replace('_', '-')}.example")
    created = client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope["id"], "assessment_type": "web_baseline"})
    assert created.status_code == 201
    if invalidated_by == "revoked":
        assert client.post(f"/api/scopes/{scope['id']}/revoke").status_code == 200
    else:
        db = _db()
        try:
            row = db.scalar(select(AssetScope).where(AssetScope.id == UUID(scope["id"])))
            if invalidated_by == "draft":
                row.status = "draft"; row.activated_at = None; row.revoked_at = None
            elif invalidated_by == "expired_scope": row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
            elif invalidated_by == "expired_evidence": row.evidence[0].expires_at = datetime.now(timezone.utc) - timedelta(days=1)
            else:
                other_asset = Asset(workspace_id=row.workspace_id, asset_type="domain", canonical_value=f"mismatch-{uuid4().hex[:8]}.example", status="active", created_by_user_id=row.created_by_user_id)
                db.add(other_asset); db.flush(); row.asset_id = other_asset.id
            db.commit()
        finally:
            db.close()
    response = client.post(f"/api/assessments/{created.json()['id']}/authorize", json={"confirm_authorization": True})
    assert response.status_code == 409


def test_assessment_cancellation_and_workspace_history(client):
    asset, scope = _authorized_asset_and_scope(client)
    created = client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope["id"], "assessment_type": "tls_observation"})
    assert created.status_code == 201
    assessment_id = created.json()["id"]
    assert client.post(f"/api/assessments/{assessment_id}/cancel").json()["status"] == "cancelled"
    history = client.get("/api/assessments?status=cancelled")
    assert history.status_code == 200 and history.json()["total"] == 1
    assert client.get(f"/api/assessments/{uuid4()}").status_code == 404


def test_assessment_owner_authorization_and_audit_are_atomic(client):
    asset, scope = _authorized_asset_and_scope(client)
    created = client.post("/api/assessments", json={"asset_id": asset["id"], "scope_id": scope["id"], "assessment_type": "configuration_review"})
    assessment_id = created.json()["id"]
    db = _db()
    try:
        membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.role == "owner"))
        membership.role = "member"; db.commit()
    finally:
        db.close()
    assert client.post(f"/api/assessments/{assessment_id}/authorize", json={"confirm_authorization": True}).status_code == 403
    assert client.post(f"/api/assessments/{assessment_id}/cancel").status_code == 403

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(assessment_service, "record_audit_event", fail_audit)
    try:
        db = _db()
        try:
            user = db.scalar(select(User)); ws = db.scalar(select(Workspace))
            from app.services.authorization import WorkspaceAccess
            access = WorkspaceAccess(user=user, workspace=ws, membership=db.scalar(select(WorkspaceMembership)))
            with pytest.raises(RuntimeError):
                assessment_service.create_assessment(db, access, asset_id=UUID(asset["id"]), scope_id=UUID(scope["id"]), assessment_type="web_baseline")
            assert db.scalar(select(func.count(Assessment.id))) == 1
        finally:
            db.close()
    finally:
        monkeypatch.undo()


def test_finding_crud_history_filter_and_fixed_is_not_verified(client):
    asset, _ = _authorized_asset_and_scope(client)
    created = client.post("/api/findings", json={"asset_id": asset["id"], "title": "Missing security header", "description": "A synthetic review reports that a recommended response header was not observed.", "evidence": "Synthetic header observation", "severity": "medium", "cwe_id": "CWE-693", "remediation": "Set the header at the application boundary."})
    assert created.status_code == 201, created.text
    finding = created.json(); finding_id = finding["id"]
    assert finding["evidence_source"] == "user_reported"
    assert finding["cvss_verified"] is False and finding["cvss_score"] is None
    assert len(finding["events"]) == 1
    listed = client.get("/api/findings?severity=medium&search=security%20header")
    assert listed.status_code == 200 and listed.json()["total"] == 1
    assert listed.json()["counts"]["medium"] == 1
    updated = client.patch(f"/api/findings/{finding_id}", json={"status": "fixed", "remediation_notes": "Change staged for review."})
    assert updated.status_code == 200
    assert updated.json()["status"] == "fixed" and updated.json()["fix_verified"] is False
    requested = client.post(f"/api/findings/{finding_id}/request-verification")
    assert requested.status_code == 200
    assert requested.json()["fix_verified"] is False
    assert requested.json()["events"][-1]["event_type"] == "fix_verification_requested"
    assert client.post(f"/api/findings/{uuid4()}/request-verification").status_code == 404
    assert client.post(f"/api/findings/{finding_id}/analysis", json={"mode": "expert", "external_data_confirmed": False}).status_code == 200


def test_finding_rejects_credentials_and_cross_workspace_access(client):
    asset, _ = _authorized_asset_and_scope(client)
    response = client.post("/api/findings", json={"asset_id": asset["id"], "title": "Credentials", "description": "api_key=synthetic-secret-value-1234"})
    assert response.status_code == 422
    assert "synthetic-secret" not in response.text
    incomplete_score = client.post("/api/findings", json={"asset_id": asset["id"], "title": "Reported score", "description": "Synthetic score must carry a version.", "cvss_score": 7.1})
    assert incomplete_score.status_code == 422

    db = _db()
    try:
        owner = db.scalar(select(User)); foreign_workspace = Workspace(name="Finding isolation")
        db.add(foreign_workspace); db.flush()
        foreign_asset = Asset(workspace_id=foreign_workspace.id, asset_type="domain", canonical_value="isolated.example", status="active", created_by_user_id=owner.id)
        db.add(foreign_asset); db.flush()
        foreign_finding = Finding(workspace_id=foreign_workspace.id, asset_id=foreign_asset.id, created_by_user_id=owner.id, title="Isolated report", description="Synthetic foreign workspace record", severity="low", evidence_source="user_reported")
        db.add(foreign_finding); db.commit(); foreign_id = foreign_finding.id
    finally:
        db.close()
    assert client.get(f"/api/findings/{foreign_id}").status_code == 404


def test_finding_analysis_sends_only_advisory_content_with_fake_provider(client, monkeypatch):
    asset, _ = _authorized_asset_and_scope(client)
    response = client.post("/api/findings", json={"asset_id": asset["id"], "title": "Synthetic issue", "description": "A reported control requires review."})
    finding_id = response.json()["id"]

    class FakeProvider:
        metadata = type("Metadata", (), {"provider": "mock", "model": "simulated-test", "simulated": True})()
        async def generate(self, **kwargs):
            assert "untrusted" in kwargs["system_prompt"].lower()
            return "Simulated advisory: validate the control and verify the fix in an authorized environment."

    monkeypatch.setattr(assessment_service, "get_ai_provider", lambda: FakeProvider())
    analyzed = client.post(f"/api/findings/{finding_id}/analysis", json={"mode": "beginner"})
    assert analyzed.status_code == 200
    assert analyzed.json()["advisory"] is True and analyzed.json()["simulated"] is True
    assert "Simulated advisory" in analyzed.json()["analysis"]
    async def secret_response(self, **kwargs):
        return "api_key=synthetic-private-value-123456"

    monkeypatch.setattr(FakeProvider, "generate", secret_response)
    redacted = client.post(f"/api/findings/{finding_id}/analysis", json={"mode": "expert"})
    assert redacted.status_code == 200
    assert "synthetic-private-value" not in redacted.text


def test_finding_analysis_provider_failure_is_normalized_without_mock_fallback(client, monkeypatch):
    from app.ai.base import ProviderUnavailableError
    asset, _ = _authorized_asset_and_scope(client)
    response = client.post("/api/findings", json={"asset_id": asset["id"], "title": "Synthetic issue", "description": "A reported control requires review."})
    finding_id = response.json()["id"]
    called = []

    def configured_provider_failure():
        called.append(True)
        raise ProviderUnavailableError("The AI provider is temporarily unavailable. Please try again.")

    monkeypatch.setattr(assessment_service, "get_ai_provider", configured_provider_failure)
    failed = client.post(f"/api/findings/{finding_id}/analysis", json={"mode": "expert"})
    assert called and failed.status_code == 503
    assert failed.json()["detail"]["error_code"] == "provider_unavailable"
    assert "api_key" not in failed.text.lower()


def test_unauthenticated_assessment_and_findings_are_protected(client):
    client.cookies.clear(); client.headers.pop("X-Workspace-ID", None)
    assert client.get("/api/assessments").status_code == 401
    assert client.get("/api/findings").status_code == 401
