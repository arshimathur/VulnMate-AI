from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.session import get_db
from app.main import app
from app.models import Asset, AssetScope, AuditEvent, AuthSession, AuthorizationEvidence, ScopeRule, User, Workspace, WorkspaceMembership
from app.models.assets import utc_now
from app.models.identity import utc_now as identity_utc_now
from app.security.passwords import hash_password
from app.security.session_tokens import create_csrf_token, hash_session_token
from app.services.scopes import evaluator_input
from app.services.scope_evaluator import evaluate_scope_target


def _db_session():
    return next(app.dependency_overrides[get_db]())


def _authenticate_as(client, *, email: str, role: str, workspace_id=None):
    db = _db_session()
    try:
        user = User(email=email, password_hash=hash_password("synthetic scope test password"))
        db.add(user)
        db.flush()
        workspace = (
            db.get(Workspace, UUID(str(workspace_id)))
            if workspace_id is not None
            else Workspace(name=f"{email} workspace")
        )
        if workspace_id is None:
            db.add(workspace)
            db.flush()
        membership = WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role=role)
        raw_token = f"synthetic-scope-session-{user.id}"
        session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            created_at=identity_utc_now(),
            expires_at=identity_utc_now() + timedelta(hours=1),
        )
        db.add_all([membership, session])
        db.flush()
        csrf = create_csrf_token(session, "synthetic-only-test-signing-key-32-bytes")
        user_id, selected_workspace_id = user.id, workspace.id
        db.commit()
    finally:
        db.close()
    client.cookies.set("vulnmate_session", raw_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = csrf
    client.headers["X-Workspace-ID"] = str(selected_workspace_id)
    return user_id, selected_workspace_id


def _create_scope(client, *, asset_id=None, expires_at=None, **extra):
    if expires_at is None:
        expires_at = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    body = {"expires_at": expires_at, **extra}
    if asset_id is not None:
        body["asset_id"] = asset_id
    return client.post("/api/scopes", json=body)


def _add_rule(client, scope_id, *, rule_type="domain", effect="include", value="example.com"):
    return client.post(
        f"/api/scopes/{scope_id}/rules",
        json={"rule_type": rule_type, "effect": effect, "value": value},
    )


def _add_evidence(client, scope_id, *, expires_at=None, valid_from=None, reference="SYNTHETIC-APPROVAL-7"):
    body = {"evidence_type": "ticket_reference", "reference_code": reference}
    if expires_at is not None:
        body["expires_at"] = expires_at
    if valid_from is not None:
        body["valid_from"] = valid_from
    return client.post(f"/api/scopes/{scope_id}/evidence", json=body)


def _prepare_valid_scope(client, *, rule_type="domain", value="example.com", scope_expiry=None):
    scope_expiry = scope_expiry or datetime.now(timezone.utc) + timedelta(days=7)
    created = _create_scope(client, expires_at=scope_expiry.isoformat())
    assert created.status_code == 201
    scope_id = created.json()["id"]
    rule = _add_rule(client, scope_id, rule_type=rule_type, value=value)
    assert rule.status_code == 200
    evidence = _add_evidence(
        client,
        scope_id,
        expires_at=(scope_expiry + timedelta(days=3)).isoformat(),
    )
    assert evidence.status_code == 201
    return scope_id, rule.json()["rules"][0]["id"], evidence.json()["id"], scope_expiry


def test_owner_scope_draft_rule_evidence_crud_and_audit(client):
    created = _create_scope(client)
    assert created.status_code == 201
    scope_id = created.json()["id"]
    assert created.json()["status"] == created.json()["effective_status"] == "draft"
    assert created.json()["workspace_id"] == client.headers["X-Workspace-ID"]
    new_expiry = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    metadata_update = client.patch(f"/api/scopes/{scope_id}", json={"expires_at": new_expiry})
    assert metadata_update.status_code == 200
    assert metadata_update.json()["expires_at"] is not None

    add = _add_rule(client, scope_id, value=" Example.COM. ")
    assert add.status_code == 200
    rule = add.json()["rules"][0]
    assert rule["canonical_value"] == "example.com"
    rule_id = rule["id"]

    update = client.patch(
        f"/api/scopes/{scope_id}/rules/{rule_id}", json={"value": "admin.example.com", "effect": "exclude"}
    )
    assert update.status_code == 200
    assert update.json()["rules"][0]["canonical_value"] == "admin.example.com"
    assert update.json()["rules"][0]["effect"] == "exclude"

    evidence = _add_evidence(client, scope_id, reference="SYNTHETIC-TICKET-8")
    assert evidence.status_code == 201
    evidence_id = evidence.json()["id"]
    fetched = client.get(f"/api/scopes/{scope_id}/evidence/{evidence_id}")
    assert fetched.status_code == 200
    assert fetched.json()["reference_code"] == "SYNTHETIC-TICKET-8"

    deleted_evidence = client.delete(f"/api/scopes/{scope_id}/evidence/{evidence_id}")
    assert deleted_evidence.status_code == 204
    assert client.delete(f"/api/scopes/{scope_id}/rules/{rule_id}").status_code == 204
    assert client.get(f"/api/scopes/{scope_id}").json()["rules"] == []

    db = _db_session()
    try:
        events = db.scalars(select(AuditEvent).where(AuditEvent.workspace_id == UUID(client.headers["X-Workspace-ID"]))).all()
        event_types = {event.event_type for event in events}
        assert {
            "scope.created", "scope.updated", "scope.rule.added", "scope.rule.updated", "scope.rule.deleted",
            "scope.evidence.added", "scope.evidence.deleted",
        } <= event_types
        assert all(event.target_type and event.target_id for event in events)
        assert all("SYNTHETIC-TICKET-8" not in str(event.target_id) for event in events)
    finally:
        db.close()


def test_only_owners_can_manage_scopes_but_members_can_view(client):
    scope_id, rule_id, evidence_id, _ = _prepare_valid_scope(client)
    owner_workspace_id = client.headers["X-Workspace-ID"]
    _authenticate_as(client, email="scope-member@example.invalid", role="member", workspace_id=owner_workspace_id)

    assert client.get("/api/scopes").status_code == 200
    assert client.get(f"/api/scopes/{scope_id}").status_code == 200
    assert client.get(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 200
    assert _create_scope(client).status_code == 403
    assert client.patch(f"/api/scopes/{scope_id}", json={"expires_at": None}).status_code == 403
    assert _add_rule(client, scope_id).status_code == 403
    assert client.patch(f"/api/scopes/{scope_id}/rules/{rule_id}", json={"effect": "exclude"}).status_code == 403
    assert client.delete(f"/api/scopes/{scope_id}/rules/{rule_id}").status_code == 403
    assert _add_evidence(client, scope_id).status_code == 403
    assert client.delete(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 403
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 403
    assert client.post(f"/api/scopes/{scope_id}/revoke").status_code == 403


def test_unknown_workspace_role_is_denied(client):
    db = _db_session()
    try:
        membership = db.scalar(select(WorkspaceMembership))
        db.connection().exec_driver_sql("PRAGMA ignore_check_constraints=ON")
        db.connection().exec_driver_sql(
            "UPDATE workspace_memberships SET role = 'reviewer' WHERE id = ?", (membership.id.hex,)
        )
        db.commit()
    finally:
        db.close()
    assert client.get("/api/scopes").status_code == 403
    assert _create_scope(client).status_code == 403


def test_cross_workspace_scope_rule_and_evidence_ids_return_404(client):
    scope_id, rule_id, evidence_id, _ = _prepare_valid_scope(client)
    _authenticate_as(client, email="scope-outsider@example.invalid", role="member")
    assert client.get("/api/scopes").json()["total"] == 0
    assert client.get(f"/api/scopes/{scope_id}").status_code == 404
    assert client.patch(f"/api/scopes/{scope_id}", json={"expires_at": None}).status_code == 404
    assert _add_rule(client, scope_id).status_code == 404
    assert client.patch(f"/api/scopes/{scope_id}/rules/{rule_id}", json={"effect": "exclude"}).status_code == 404
    assert client.delete(f"/api/scopes/{scope_id}/rules/{rule_id}").status_code == 404
    assert client.get(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 404
    assert client.delete(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 404
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 404
    assert client.post(f"/api/scopes/{scope_id}/revoke").status_code == 404


def test_scope_rejects_untrusted_workspace_body_and_cross_workspace_asset(client):
    other_id = UUID("00000000-0000-0000-0000-000000000001")
    response = _create_scope(client, workspace_id=str(other_id))
    assert response.status_code == 422
    assert str(other_id) not in response.text

    db = _db_session()
    try:
        outsider = User(email="asset-workspace-owner@example.invalid", password_hash=hash_password("synthetic password"))
        workspace = Workspace(name="Other asset workspace")
        db.add_all([outsider, workspace])
        db.flush()
        asset = Asset(
            workspace_id=workspace.id,
            asset_type="domain",
            canonical_value="other.example",
            created_by_user_id=outsider.id,
        )
        db.add(asset)
        db.commit()
        other_asset_id = asset.id
    finally:
        db.close()
    assert _create_scope(client, asset_id=str(other_asset_id)).status_code == 404


def test_activation_requires_include_current_evidence_and_future_expiry(client):
    no_basis = _create_scope(client).json()["id"]
    rejected = client.post(f"/api/scopes/{no_basis}/activate", json={})
    assert rejected.status_code == 422
    assert client.get(f"/api/scopes/{no_basis}").json()["status"] == "draft"

    expired_scope, _, _, _ = _prepare_valid_scope(
        client, scope_expiry=datetime.now(timezone.utc) - timedelta(days=1)
    )
    assert client.post(f"/api/scopes/{expired_scope}/activate", json={}).status_code == 422

    bad_evidence_scope = _create_scope(client).json()["id"]
    _add_rule(client, bad_evidence_scope)
    _add_evidence(
        client,
        bad_evidence_scope,
        valid_from=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        expires_at=(datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
    )
    assert client.post(f"/api/scopes/{bad_evidence_scope}/activate", json={}).status_code == 422

    missing_expiry_scope = _create_scope(client).json()["id"]
    _add_rule(client, missing_expiry_scope)
    assert _add_evidence(client, missing_expiry_scope).status_code == 201
    assert client.post(f"/api/scopes/{missing_expiry_scope}/activate", json={}).status_code == 422

    expired_evidence_scope = _create_scope(client).json()["id"]
    _add_rule(client, expired_evidence_scope)
    _add_evidence(
        client,
        expired_evidence_scope,
        expires_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    )
    assert client.post(f"/api/scopes/{expired_evidence_scope}/activate", json={}).status_code == 422


def test_evidence_expiry_is_rechecked_by_evaluator_detail_and_filters(client, monkeypatch):
    scope_expiry = datetime.now(timezone.utc) + timedelta(days=10)
    evidence_expiry = datetime.now(timezone.utc) + timedelta(days=1)
    created = _create_scope(client, expires_at=scope_expiry.isoformat())
    scope_id = created.json()["id"]
    assert _add_rule(client, scope_id).status_code == 200
    assert _add_evidence(client, scope_id, expires_at=evidence_expiry.isoformat()).status_code == 201
    assert _add_evidence(
        client,
        scope_id,
        reference="SYNTHETIC-SECOND-APPROVAL",
        expires_at=(evidence_expiry + timedelta(days=5)).isoformat(),
    ).status_code == 201
    activated = client.post(f"/api/scopes/{scope_id}/activate", json={})
    assert activated.status_code == 200

    db = _db_session()
    try:
        scope = db.get(AssetScope, UUID(scope_id))
        evaluation_input = evaluator_input(scope)
    finally:
        db.close()

    assert evaluate_scope_target(
        evaluation_input,
        target_type="domain",
        target_value="example.com",
        now=datetime.now(timezone.utc),
    ).authorized
    after_evidence_expiry = evaluate_scope_target(
        evaluation_input,
        target_type="domain",
        target_value="example.com",
        now=evidence_expiry + timedelta(seconds=1),
    )
    assert not after_evidence_expiry.authorized
    assert after_evidence_expiry.reason == "scope_evidence_expired"

    # Simulate the wall clock passing evidence expiry without changing stored lifecycle state.
    from app.models import assets as asset_models
    from app.services import scopes as scope_service

    expired_now = evidence_expiry + timedelta(seconds=1)
    monkeypatch.setattr(asset_models, "utc_now", lambda: expired_now)
    monkeypatch.setattr(scope_service, "utc_now", lambda: expired_now)
    detail = client.get(f"/api/scopes/{scope_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "active"
    assert detail.json()["effective_status"] == "expired"
    assert client.get("/api/scopes?status=active").json()["total"] == 0
    expired_list = client.get("/api/scopes?status=expired")
    assert expired_list.json()["total"] == 1
    assert expired_list.json()["items"][0]["effective_status"] == "expired"


def test_scope_effective_status_handles_missing_and_multiple_evidence_expiry():
    now = datetime.now(timezone.utc)
    scope = AssetScope(status="active", expires_at=now + timedelta(days=10))
    current = AuthorizationEvidence(expires_at=now + timedelta(days=2))
    expired = AuthorizationEvidence(expires_at=now - timedelta(seconds=1))
    scope.evidence = [current, expired]
    assert scope.effective_status(now) == "expired"
    scope.evidence = [current]
    assert scope.effective_status(now) == "active"
    scope.evidence = [AuthorizationEvidence(expires_at=None)]
    assert scope.effective_status(now) == "expired"
    scope.status = "draft"
    assert scope.effective_status(now) == "draft"
    scope.status = "revoked"
    assert scope.effective_status(now) == "revoked"


def test_missing_evidence_expiry_is_excluded_from_active_filter(client, monkeypatch):
    scope_id, _, _, _ = _prepare_valid_scope(client)
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 200
    db = _db_session()
    try:
        evidence = db.scalar(
            select(AuthorizationEvidence).where(
                AuthorizationEvidence.scope_id == UUID(scope_id)
            )
        )
        evidence.expires_at = None
        db.commit()
    finally:
        db.close()

    detail = client.get(f"/api/scopes/{scope_id}")
    assert detail.json()["status"] == "active"
    assert detail.json()["effective_status"] == "expired"
    assert client.get("/api/scopes?status=active").json()["total"] == 0
    assert client.get("/api/scopes?status=expired").json()["total"] == 1


def test_private_ranges_require_explicit_owner_ack_and_evidence(client):
    scope_id, _, _, _ = _prepare_valid_scope(client, rule_type="ip", value="192.168.1.20")
    # Evidence is present, but private network acknowledgement is a separate owner action.
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 422
    active = client.post(
        f"/api/scopes/{scope_id}/activate", json={"acknowledge_private_networks": True}
    )
    assert active.status_code == 200
    assert active.json()["status"] == "active"
    assert active.json()["private_network_acknowledged_at"] is not None
    assert active.json()["private_network_acknowledged_by_user_id"] is not None

    cidr_scope, _, _, _ = _prepare_valid_scope(client, rule_type="cidr", value="192.168.10.0/24")
    cidr_active = client.post(
        f"/api/scopes/{cidr_scope}/activate", json={"acknowledge_private_networks": True}
    )
    assert cidr_active.status_code == 200


def test_ipv6_ula_requires_ack_and_is_recorded_on_activation(client):
    scope_id, _, _, _ = _prepare_valid_scope(client, rule_type="ip", value="fd12:3456:789a::1")
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 422
    response = client.post(
        f"/api/scopes/{scope_id}/activate", json={"acknowledge_private_networks": True}
    )
    assert response.status_code == 200
    assert response.json()["private_network_acknowledged_by_user_id"] is not None


@pytest.mark.parametrize(
    ("rule_type", "value"),
    [
        ("domain", "*.example.com"),
        ("ip", "127.0.0.1"),
        ("ip", "169.254.1.2"),
        ("ip", "224.0.0.1"),
        ("ip", "192.0.2.10"),
        ("ip", "2001:db8::1"),
        ("ip", "fe80::1"),
        ("cidr", "8.8.8.0/23"),
        ("cidr", "10.0.0.0/23"),
        ("web_url", "https://example.com:8443/path"),
        ("web_url", "http://127.0.0.1/"),
    ],
)
def test_scope_rule_activation_rejects_unsafe_boundaries(client, rule_type, value):
    scope_id = _create_scope(client).json()["id"]
    rule = _add_rule(client, scope_id, rule_type=rule_type, value=value)
    if rule.status_code == 422:
        assert value not in rule.text
        return
    assert rule.status_code == 200
    _add_evidence(client, scope_id)
    response = client.post(
        f"/api/scopes/{scope_id}/activate", json={"acknowledge_private_networks": True}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Scope does not meet activation requirements."
    assert value not in response.text


def test_activation_rejects_archived_linked_asset_and_noncanonical_stored_rule(client):
    asset_response = client.post("/api/assets", json={"asset_type": "domain", "value": "linked.example"})
    asset_id = asset_response.json()["id"]
    scope_id, _, _, _ = _prepare_valid_scope(client)
    # A rule stored outside the service must still be checked before activation.
    db = _db_session()
    try:
        rule = db.scalar(select(ScopeRule).where(ScopeRule.scope_id == UUID(scope_id)))
        rule.canonical_value = "Example.com"
        db.commit()
    finally:
        db.close()
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 422

    archived_scope = _create_scope(client, asset_id=asset_id).json()["id"]
    _add_rule(client, archived_scope)
    _add_evidence(client, archived_scope)
    # A draft association does not block archival, but cannot be activated
    # after the asset has been archived.
    assert client.post(f"/api/assets/{asset_id}/archive").status_code == 200
    assert client.post(f"/api/scopes/{archived_scope}/activate", json={}).status_code == 409


def test_active_scopes_are_immutable_revocation_is_terminal_and_expiry_is_visible(client):
    scope_id, rule_id, evidence_id, _ = _prepare_valid_scope(client)
    active = client.post(f"/api/scopes/{scope_id}/activate", json={})
    assert active.status_code == 200
    assert active.json()["effective_status"] == "active"
    assert client.patch(f"/api/scopes/{scope_id}", json={"expires_at": None}).status_code == 409
    assert _add_rule(client, scope_id).status_code == 409
    assert client.patch(f"/api/scopes/{scope_id}/rules/{rule_id}", json={"effect": "exclude"}).status_code == 409
    assert client.delete(f"/api/scopes/{scope_id}/rules/{rule_id}").status_code == 409
    assert _add_evidence(client, scope_id).status_code == 409
    assert client.delete(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 409

    revoked = client.post(f"/api/scopes/{scope_id}/revoke")
    assert revoked.status_code == 200
    assert revoked.json()["effective_status"] == "revoked"
    assert client.post(f"/api/scopes/{scope_id}/revoke").status_code == 409
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 409
    assert client.patch(f"/api/scopes/{scope_id}", json={"expires_at": None}).status_code == 409
    assert client.delete(f"/api/scopes/{scope_id}/rules/{rule_id}").status_code == 409
    assert client.delete(f"/api/scopes/{scope_id}/evidence/{evidence_id}").status_code == 409
    assert client.delete(f"/api/scopes/{scope_id}").status_code == 405
    db = _db_session()
    try:
        events = db.scalars(select(AuditEvent).where(AuditEvent.target_id == scope_id)).all()
        assert {event.event_type for event in events} >= {"scope.activated", "scope.revoked"}
    finally:
        db.close()


def test_scope_audit_failures_roll_back_creation_and_activation(client, monkeypatch):
    import app.services.scopes as scopes_service

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic scope audit failure")

    monkeypatch.setattr(scopes_service, "record_audit_event", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic scope audit failure"):
        _create_scope(client)
    db = _db_session()
    try:
        assert db.scalar(select(AssetScope)) is None
    finally:
        db.close()

    monkeypatch.undo()
    scope_id, _, _, _ = _prepare_valid_scope(client)
    monkeypatch.setattr(scopes_service, "record_audit_event", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic scope audit failure"):
        client.post(f"/api/scopes/{scope_id}/activate", json={})
    db = _db_session()
    try:
        scope = db.get(AssetScope, UUID(scope_id))
        assert scope.status == "draft"
        assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "scope.activated")) is None
    finally:
        db.close()


def test_scope_list_status_filters_and_mutations_require_csrf_origin(client):
    scope_id, _, _, _ = _prepare_valid_scope(client)
    assert client.get("/api/scopes?status=draft").json()["total"] == 1
    assert client.get("/api/scopes?status=active").json()["total"] == 0
    client.headers.pop("X-CSRF-Token")
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 403
    client.headers["X-CSRF-Token"] = "invalid"
    client.headers.pop("Origin")
    assert _add_rule(client, scope_id).status_code == 403


def test_expired_scope_is_reported_and_filtered_without_a_scheduler(client):
    scope_id, _, _, _ = _prepare_valid_scope(client)
    assert client.post(f"/api/scopes/{scope_id}/activate", json={}).status_code == 200
    db = _db_session()
    try:
        scope = db.get(AssetScope, UUID(scope_id))
        scope.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    detail = client.get(f"/api/scopes/{scope_id}")
    assert detail.json()["status"] == "active"
    assert detail.json()["effective_status"] == "expired"
    assert client.get("/api/scopes?status=expired").json()["total"] == 1
    assert client.get("/api/scopes?status=active").json()["total"] == 0


def test_invalid_evidence_date_order_is_rejected_without_persisting_metadata(client):
    scope_id = _create_scope(client).json()["id"]
    bad_start = datetime.now(timezone.utc) + timedelta(days=3)
    bad_end = datetime.now(timezone.utc) + timedelta(days=2)
    response = _add_evidence(
        client, scope_id, valid_from=bad_start.isoformat(), expires_at=bad_end.isoformat()
    )
    assert response.status_code == 422
    db = _db_session()
    try:
        assert db.scalar(select(AuthorizationEvidence).where(AuthorizationEvidence.scope_id == UUID(scope_id))) is None
    finally:
        db.close()

