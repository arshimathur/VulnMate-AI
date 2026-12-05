from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.session import get_db
from app.main import app
from app.models import Asset, AssetScope, AuditEvent, AuthSession, AuthorizationEvidence, User, Workspace, WorkspaceMembership
from app.models.assets import utc_now
from app.models.identity import utc_now as identity_utc_now
from app.security.passwords import hash_password
from app.security.session_tokens import create_csrf_token, hash_session_token


def _db_session():
    return next(app.dependency_overrides[get_db]())


def _authenticate_as(client, *, email: str, role: str, workspace_id=None):
    db = _db_session()
    try:
        user = User(email=email, password_hash=hash_password("synthetic asset test password"))
        db.add(user)
        db.flush()
        if workspace_id is None:
            workspace = Workspace(name=f"{email} workspace")
            db.add(workspace)
            db.flush()
        else:
            workspace = db.get(Workspace, UUID(str(workspace_id)))
        membership = WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role=role)
        raw_token = f"synthetic-asset-session-{user.id}"
        session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            created_at=identity_utc_now(),
            expires_at=identity_utc_now() + timedelta(hours=1),
        )
        db.add_all([membership, session])
        db.flush()
        csrf = create_csrf_token(session, "synthetic-only-test-signing-key-32-bytes")
        user_id = user.id
        selected_workspace = workspace.id
        db.commit()
    finally:
        db.close()
    client.cookies.set("vulnmate_session", raw_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = csrf
    client.headers["X-Workspace-ID"] = str(selected_workspace)
    return user_id, selected_workspace


def _create_asset(client, *, asset_type="domain", value="example.com", **extra):
    return client.post("/api/assets", json={"asset_type": asset_type, "value": value, **extra})


@pytest.mark.parametrize(
    ("asset_type", "value", "canonical"),
    [
        ("domain", " Example.COM. ", "example.com"),
        ("ip", "2001:0db8::1", "2001:db8::1"),
        ("ip", "192.0.2.25", "192.0.2.25"),
        ("web_app", "HTTPS://Example.COM:443/admin", "https://example.com/admin"),
    ],
)
def test_asset_creation_normalizes_supported_types_and_never_creates_scope(
    client, asset_type, value, canonical
):
    response = _create_asset(
        client, asset_type=asset_type, value=value, display_name="  Public portal  ", description="  Synthetic asset  "
    )
    assert response.status_code == 201
    body = response.json()
    assert body["asset_type"] == asset_type
    assert body["canonical_value"] == canonical
    assert body["display_name"] == "Public portal"
    assert body["display_value"] == "Public portal"
    assert body["description"] == "Synthetic asset"
    assert body["status"] == "active"
    assert client.get(f"/api/assets/{body['id']}/scopes").json() == []


@pytest.mark.parametrize(
    ("asset_type", "value"),
    [
        ("domain", "*.example.com"),
        ("domain", "https://example.com"),
        ("ip", "not an ip"),
        ("web_app", "https://example.com:8443/path"),
        ("web_app", "https://user@example.com/path"),
        ("web_app", "https://example.com/path?secret=value"),
    ],
)
def test_invalid_asset_values_return_safe_validation_error(client, asset_type, value):
    response = _create_asset(client, asset_type=asset_type, value=value)
    assert response.status_code == 422
    assert response.json()["detail"] == "Asset value is invalid for the selected type."
    assert value not in response.text


def test_duplicate_identity_conflicts_only_within_selected_workspace(client):
    first = _create_asset(client, value="DUPLICATE.example.")
    assert first.status_code == 201
    duplicate = _create_asset(client, value="duplicate.example")
    assert duplicate.status_code == 409

    _, second_workspace_id = _authenticate_as(
        client, email="second-owner@example.invalid", role="owner"
    )
    other_workspace = _create_asset(client, value="duplicate.example")
    assert other_workspace.status_code == 201
    assert other_workspace.json()["workspace_id"] == str(second_workspace_id)


def test_asset_list_filters_paginates_deterministically_and_scopes_workspace(client):
    first = _create_asset(client, value="first.example", display_name="First site").json()
    second = _create_asset(client, value="second.example", display_name="Second site").json()
    third = _create_asset(client, asset_type="ip", value="192.0.2.44").json()
    # Stable ordering uses creation time descending and UUID as tie-breaker.
    page = client.get("/api/assets?limit=2&offset=0")
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert page.json()["limit"] == 2
    assert page.json()["offset"] == 0
    assert [item["id"] for item in page.json()["items"]] == [third["id"], second["id"]]
    filtered = client.get("/api/assets?asset_type=domain&search=first")
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == first["id"]

    _, other_workspace_id = _authenticate_as(client, email="list-outsider@example.invalid", role="owner")
    other_list = client.get("/api/assets")
    assert other_list.json()["total"] == 0
    assert other_workspace_id != first["workspace_id"]


def test_member_can_register_and_edit_metadata_but_cannot_archive(client):
    owner_workspace_id = client.headers["X-Workspace-ID"]
    _authenticate_as(
        client, email="asset-member@example.invalid", role="member", workspace_id=owner_workspace_id
    )
    created = _create_asset(client, value="member.example")
    assert created.status_code == 201
    asset_id = created.json()["id"]
    changed = client.patch(f"/api/assets/{asset_id}", json={"display_name": "Member edited"})
    assert changed.status_code == 200
    assert changed.json()["display_name"] == "Member edited"
    assert client.post(f"/api/assets/{asset_id}/archive").status_code == 403


def test_unknown_membership_role_is_denied(client):
    db = _db_session()
    try:
        membership = db.scalar(select(WorkspaceMembership))
        db.connection().exec_driver_sql("PRAGMA ignore_check_constraints=ON")
        db.connection().exec_driver_sql(
            "UPDATE workspace_memberships SET role = 'auditor' WHERE id = ?", (membership.id.hex,)
        )
        db.commit()
    finally:
        db.close()
    assert client.get("/api/assets").status_code == 403
    assert _create_asset(client).status_code == 403


def test_cross_workspace_asset_idor_returns_not_found_for_all_resource_operations(client):
    created = _create_asset(client, value="private.example")
    asset_id = created.json()["id"]
    _authenticate_as(client, email="asset-outsider@example.invalid", role="member")
    assert all(item["id"] != asset_id for item in client.get("/api/assets").json()["items"])
    assert client.get(f"/api/assets/{asset_id}").status_code == 404
    assert client.patch(f"/api/assets/{asset_id}", json={"description": "probe"}).status_code == 404
    assert client.post(f"/api/assets/{asset_id}/archive").status_code == 404
    assert client.get(f"/api/assets/{asset_id}/scopes").status_code == 404


def test_metadata_update_cannot_change_asset_identity_or_type(client):
    created = _create_asset(client, value="fixed.example")
    asset_id = created.json()["id"]
    response = client.patch(
        f"/api/assets/{asset_id}", json={"canonical_value": "other.example", "asset_type": "ip"}
    )
    assert response.status_code == 422
    current = client.get(f"/api/assets/{asset_id}").json()
    assert current["canonical_value"] == "fixed.example"
    assert current["asset_type"] == "domain"


def test_owner_archive_is_soft_and_scope_endpoint_lists_associated_records(client):
    created = _create_asset(client, value="archive.example")
    asset_id = created.json()["id"]
    db = _db_session()
    try:
        owner_id = db.scalar(select(WorkspaceMembership.user_id))
        db.add(
            AssetScope(
                workspace_id=UUID(client.headers["X-Workspace-ID"]),
                asset_id=UUID(asset_id),
                status="draft",
                created_by_user_id=owner_id,
            )
        )
        db.commit()
    finally:
        db.close()
    scopes = client.get(f"/api/assets/{asset_id}/scopes")
    assert scopes.status_code == 200
    assert len(scopes.json()) == 1
    archived = client.post(f"/api/assets/{asset_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert client.get(f"/api/assets/{asset_id}").json()["status"] == "archived"
    assert client.get("/api/assets?status=archived").json()["total"] == 1
    assert client.patch(f"/api/assets/{asset_id}", json={"description": "after archive"}).status_code == 409
    db = _db_session()
    try:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.target_id == asset_id).order_by(AuditEvent.event_type)
        ).all()
        assert {event.event_type for event in events} == {"asset.created", "asset.archived"}
    finally:
        db.close()


def test_archive_is_blocked_for_active_unexpired_scope_but_allowed_after_expiry(client):
    created = _create_asset(client, value="scoped.example")
    asset_id = UUID(created.json()["id"])
    db = _db_session()
    try:
        owner_id = db.scalar(select(WorkspaceMembership.user_id))
        now = utc_now()
        scope = AssetScope(
            workspace_id=UUID(client.headers["X-Workspace-ID"]),
            asset_id=asset_id,
            status="active",
            expires_at=now + timedelta(days=1),
            activated_at=now,
            created_by_user_id=owner_id,
        )
        db.add(scope)
        db.flush()
        db.add(
            AuthorizationEvidence(
                scope_id=scope.id,
                evidence_type="ticket_reference",
                reference_code="SYNTHETIC-ARCHIVE-TEST",
                expires_at=now + timedelta(days=1),
                created_by_user_id=owner_id,
            )
        )
        db.commit()
    finally:
        db.close()
    blocked = client.post(f"/api/assets/{asset_id}/archive")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Asset has an active, unexpired scope."

    db = _db_session()
    try:
        scope = db.scalar(select(AssetScope).where(AssetScope.asset_id == asset_id))
        scope.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert client.post(f"/api/assets/{asset_id}/archive").status_code == 200


def test_audit_event_contains_only_ids_and_asset_creation_rolls_back_on_audit_failure(client, monkeypatch):
    import app.services.assets as assets_service

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(assets_service, "record_audit_event", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        _create_asset(client, value="rollback.example", description="synthetic private metadata")
    db = _db_session()
    try:
        assert db.scalar(select(Asset).where(Asset.canonical_value == "rollback.example")) is None
        assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "asset.created")) is None
    finally:
        db.close()

    monkeypatch.undo()
    created = _create_asset(client, value="audited.example", description="do not audit this text")
    assert created.status_code == 201
    db = _db_session()
    try:
        event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "asset.created"))
        assert event is not None
        assert event.target_type == "asset"
        assert event.target_id == created.json()["id"]
        assert "do not audit" not in str(event.target_id)
    finally:
        db.close()

    monkeypatch.setattr(assets_service, "record_audit_event", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        client.patch(f"/api/assets/{created.json()['id']}", json={"description": "uncommitted metadata"})
    db = _db_session()
    try:
        asset = db.scalar(select(Asset).where(Asset.id == UUID(created.json()["id"])))
        assert asset.description == "do not audit this text"
    finally:
        db.close()


def test_mutations_require_csrf_and_origin(client):
    client.headers.pop("X-CSRF-Token")
    assert _create_asset(client).status_code == 403
    client.headers["X-CSRF-Token"] = "invalid"
    client.headers.pop("Origin")
    assert _create_asset(client).status_code == 403


def test_workspace_id_in_request_body_is_not_accepted(client):
    forbidden_workspace_id = "00000000-0000-0000-0000-000000000001"
    response = _create_asset(client, workspace_id=forbidden_workspace_id)
    assert response.status_code == 422
    assert forbidden_workspace_id not in response.text

