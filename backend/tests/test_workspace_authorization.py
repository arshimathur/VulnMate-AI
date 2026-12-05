from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import get_db
from app.main import app
from app.models import AuthSession, AuditEvent, ChatMessage, ChatSession, User, Workspace, WorkspaceMembership
from app.models.identity import utc_now
from app.security.passwords import hash_password
from app.security.session_tokens import create_csrf_token, hash_session_token


def _db_session():
    return next(app.dependency_overrides[get_db]())


def _add_user(client: TestClient, *, email: str, role: str = "member", workspace_id=None):
    db = _db_session()
    try:
        user = User(email=email, password_hash=hash_password("synthetic test-only password"))
        workspace = db.get(Workspace, UUID(str(workspace_id))) if workspace_id else None
        db.add(user)
        db.flush()
        if workspace is None:
            workspace = Workspace(name=f"{email} workspace")
            db.add(workspace)
            db.flush()
        membership = WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role=role)
        raw_token = f"synthetic-session-{uuid4()}"
        auth_session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            created_at=utc_now(),
            expires_at=utc_now() + timedelta(hours=1),
        )
        db.add_all([membership, auth_session])
        db.flush()
        csrf = create_csrf_token(auth_session, "synthetic-only-test-signing-key-32-bytes")
        user_id, workspace_id = user.id, workspace.id
        db.commit()
    finally:
        db.close()
    client.cookies.clear()
    client.cookies.set("vulnmate_session", raw_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = csrf
    client.headers["X-Workspace-ID"] = str(workspace_id)
    return user_id, workspace_id, raw_token, csrf


def _owner_workspace_id(client: TestClient):
    return client.headers["X-Workspace-ID"]


def test_member_can_use_chats_but_cannot_delete_or_administer(client: TestClient):
    owner_workspace_id = _owner_workspace_id(client)
    member_id, _, member_token, member_csrf = _add_user(
        client, email="member@example.invalid", workspace_id=owner_workspace_id
    )
    # Switch back to the existing owner identity after adding a member.
    owner_raw_token = "test-session-token-that-is-never-used-outside-this-test"
    db = _db_session()
    try:
        owner_session = db.scalar(select(AuthSession).where(AuthSession.user_id != member_id))
        assert owner_session is not None
        owner_csrf = create_csrf_token(owner_session, "synthetic-only-test-signing-key-32-bytes")
        db.commit()
    finally:
        db.close()
    client.cookies.set("vulnmate_session", owner_raw_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = owner_csrf
    client.headers["X-Workspace-ID"] = owner_workspace_id
    created = client.post("/api/chat/sessions", json={"mode": "beginner", "workspace_id": "00000000-0000-0000-0000-000000000000"})
    assert created.status_code == 201
    session_id = created.json()["id"]
    client.cookies.set("vulnmate_session", member_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = member_csrf
    assert client.get("/api/chat/sessions").status_code == 200
    assert client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "member can message"}).status_code == 200
    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 403
    assert client.get("/api/workspaces/current/members").status_code == 403


def test_unknown_role_is_denied_by_default(client: TestClient):
    db = _db_session()
    try:
        membership = db.scalar(select(WorkspaceMembership))
        connection = db.connection()
        connection.exec_driver_sql("PRAGMA ignore_check_constraints=ON")
        connection.exec_driver_sql(
            "UPDATE workspace_memberships SET role = 'auditor' WHERE id = ?", (membership.id.hex,)
        )
        db.commit()
    finally:
        db.close()
    assert client.get("/api/chat/sessions").status_code == 403


def test_last_workspace_owner_cannot_be_demoted_or_removed(client: TestClient):
    db = _db_session()
    try:
        owner = db.scalar(select(WorkspaceMembership))
        owner_id = owner.user_id
    finally:
        db.close()
    assert client.patch(f"/api/workspaces/current/members/{owner_id}", json={"role": "member"}).status_code == 409
    assert client.delete(f"/api/workspaces/current/members/{owner_id}").status_code == 409
    assert client.get("/api/workspaces/current/members").json()[0]["role"] == "owner"


def test_multiple_workspace_selection_and_stale_membership(client: TestClient):
    db = _db_session()
    try:
        owner = db.scalar(select(User).where(User.email == "test-owner@example.invalid"))
        workspace = Workspace(name="Second workspace")
        db.add(workspace)
        db.flush()
        membership = WorkspaceMembership(user_id=owner.id, workspace_id=workspace.id, role="member")
        db.add(membership)
        db.flush()
        second_workspace_id = workspace.id
        membership_id = membership.id
        db.commit()
    finally:
        db.close()
    original = client.headers.pop("X-Workspace-ID")
    assert client.get("/api/chat/sessions").status_code == 400
    client.headers["X-Workspace-ID"] = str(second_workspace_id)
    assert client.get("/api/chat/sessions").status_code == 200
    db = _db_session()
    try:
        stale = db.get(WorkspaceMembership, membership_id)
        db.delete(stale)
        db.commit()
    finally:
        db.close()
    assert client.get("/api/chat/sessions").status_code == 404
    client.headers["X-Workspace-ID"] = original


def test_cross_workspace_chat_idor_returns_not_found(client: TestClient):
    db = _db_session()
    try:
        outsider = User(email="other@example.invalid", password_hash=hash_password("synthetic test-only password"))
        workspace = Workspace(name="Private workspace")
        db.add_all([outsider, workspace])
        db.flush()
        db.add(WorkspaceMembership(user_id=outsider.id, workspace_id=workspace.id, role="owner"))
        chat = ChatSession(title="Private conversation", mode="beginner", workspace_id=workspace.id)
        db.add(chat)
        db.flush()
        message = ChatMessage(session_id=chat.id, role="user", content="private", provider="mock", model="simulated-v1")
        db.add(message)
        session_id = chat.id
        db.commit()
    finally:
        db.close()
    assert all(item["id"] != str(session_id) for item in client.get("/api/chat/sessions").json())
    assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404
    assert client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "probe"}).status_code == 404
    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 404


def test_adopted_chat_history_regression_and_audit_events(client: TestClient):
    db = _db_session()
    try:
        membership = db.scalar(select(WorkspaceMembership))
        sessions = []
        for index in range(12):
            session = ChatSession(
                title=f"Adopted {index}", mode="beginner", workspace_id=membership.workspace_id
            )
            db.add(session)
            db.flush()
            db.add(ChatMessage(
                session_id=session.id, role="user", content=f"synthetic history {index}",
                provider="mock", model="simulated-v1",
            ))
            sessions.append(session.id)
        db.commit()
    finally:
        db.close()
    listed = client.get("/api/chat/sessions")
    assert listed.status_code == 200
    assert len(listed.json()) == 12
    for session_id in sessions:
        detail = client.get(f"/api/chat/sessions/{session_id}")
        assert detail.status_code == 200
        assert len(detail.json()["messages"]) == 1
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 201
    assert client.post("/api/audit-events", json={"event_type": "forged"}).status_code == 404
    db = _db_session()
    try:
        assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "chat.session.created")) is not None
        row = db.scalar(select(AuditEvent))
        row.event_type = "tampered"
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()
    finally:
        db.close()


def test_chat_creation_and_audit_are_one_transaction(client: TestClient, monkeypatch):
    from app.api.routes import chat as chat_routes

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(chat_routes, "record_audit_event", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        client.post("/api/chat/sessions", json={"mode": "beginner"})
    db = _db_session()
    try:
        assert db.scalar(select(ChatSession)) is None
    finally:
        db.close()
