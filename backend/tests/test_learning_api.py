from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select

from app.db.session import get_db
from app.models import Achievement, AuditEvent, AuthSession, LearningActivity, LearningProgress, LearningProgressImport, LabAttempt, QuizAttempt, User, Workspace, WorkspaceMembership
from app.models.identity import utc_now
from app.security.passwords import hash_password
from app.security.session_tokens import create_csrf_token, hash_session_token


def _db(client):
    return next(client.app.dependency_overrides[get_db]())


def _switch_identity(client, *, workspace_id=None):
    db = _db(client)
    try:
        user = User(email=f"student-{uuid4()}@example.invalid", password_hash=hash_password("synthetic learning test password"))
        workspace = db.get(Workspace, workspace_id) if workspace_id else Workspace(name="Student private workspace")
        db.add_all([user, workspace]); db.flush()
        membership = WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="member")
        token = f"synthetic-learning-token-{uuid4()}"
        session = AuthSession(user_id=user.id, token_hash=hash_session_token(token), created_at=utc_now(), expires_at=utc_now() + timedelta(hours=1))
        db.add_all([membership, session]); db.flush()
        csrf = create_csrf_token(session, "synthetic-only-test-signing-key-32-bytes")
        user_id, ws_id = user.id, workspace.id
        db.commit()
    finally:
        db.close()
    client.cookies.set("vulnmate_session", token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = csrf
    client.headers["X-Workspace-ID"] = str(ws_id)
    return user_id, ws_id


def test_authenticated_progress_lesson_access_and_completion(client):
    initial = client.get("/api/learning/progress")
    assert initial.status_code == 200
    assert initial.json()["completed_lessons"] == []
    event_id = str(uuid4())
    access = client.post("/api/learning/lessons/intro-cybersecurity/access", json={"event_id": event_id})
    assert access.status_code == 200
    assert access.json()["last_lesson_id"] == "intro-cybersecurity"
    completed = client.post("/api/learning/lessons/intro-cybersecurity/complete")
    assert completed.status_code == 200
    assert "intro-cybersecurity" in completed.json()["completed_lessons"]
    assert client.post("/api/learning/lessons/unknown-lesson/complete").status_code == 404
    db = _db(client)
    try:
        assert db.scalar(select(func.count(LearningActivity.id))) == 2
        assert db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.event_type == "learning.lesson.completed")) == 1
        assert db.scalar(select(func.count(Achievement.id)).where(Achievement.achievement_id == "first-lesson-completed")) == 1
    finally:
        db.close()


def test_learning_mutations_require_csrf(client):
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/learning/lessons/intro-cybersecurity/complete").status_code == 403


def test_guided_exercise_progress_is_server_persisted_and_bounded(client):
    saved = client.put("/api/learning/progress/exercises/injection", json={"completed_steps": 2})
    assert saved.status_code == 200
    assert saved.json()["exercise_steps"] == {"injection": 2}
    replay = client.put("/api/learning/progress/exercises/injection", json={"completed_steps": 2})
    assert replay.status_code == 200
    assert replay.json()["exercise_steps"]["injection"] == 2
    assert client.put("/api/learning/progress/exercises/injection", json={"completed_steps": 4}).status_code == 422
    assert client.put("/api/learning/progress/exercises/not-a-catalog-item", json={"completed_steps": 1}).status_code == 422


def test_learning_completion_rolls_back_with_audit_failure(client, monkeypatch):
    from app.services import learning as learning_service

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit insertion failure")

    monkeypatch.setattr(learning_service, "record_audit_event", fail_audit)
    try:
        client.post("/api/learning/lessons/intro-cybersecurity/complete")
    except RuntimeError as exc:
        assert "synthetic audit insertion failure" in str(exc)
    db = _db(client)
    try:
        assert db.scalar(select(func.count(LearningProgress.id))) == 0
        assert db.scalar(select(func.count(LearningActivity.id))) == 0
        assert db.scalar(select(func.count(Achievement.id))) == 0
    finally:
        db.close()


def test_learning_progress_is_user_and_workspace_scoped(client):
    owner_workspace = client.headers["X-Workspace-ID"]
    client.post("/api/learning/lessons/intro-cybersecurity/complete")
    original_token = "test-session-token-that-is-never-used-outside-this-test"
    owner_db = _db(client)
    try:
        owner = owner_db.scalar(select(User).where(User.email == "test-owner@example.invalid"))
        owner_session = owner_db.scalar(select(AuthSession).where(AuthSession.user_id == owner.id))
        owner_csrf = create_csrf_token(owner_session, "synthetic-only-test-signing-key-32-bytes")
    finally:
        owner_db.close()
    member_id, _ = _switch_identity(client, workspace_id=__import__("uuid").UUID(owner_workspace))
    assert client.get("/api/learning/progress").json()["completed_lessons"] == []
    assert client.put("/api/learning/progress/exercises/injection", json={"completed_steps": 2}).status_code == 200
    client.post("/api/learning/lessons/http-https/complete")
    client.cookies.set("vulnmate_session", original_token, domain="testserver.local", path="/api")
    client.headers["X-CSRF-Token"] = owner_csrf
    owner_progress = client.get("/api/learning/progress").json()
    assert owner_progress["completed_lessons"] == ["intro-cybersecurity"]
    assert owner_progress["exercise_steps"] == {}
    db = _db(client)
    try:
        assert db.scalar(select(func.count(LearningProgress.id)).where(LearningProgress.user_id == member_id)) == 1
    finally:
        db.close()
    _, other_workspace = _switch_identity(client)
    assert client.get("/api/learning/progress").json()["completed_lessons"] == []
    assert str(other_workspace) != owner_workspace


def test_quiz_is_server_scored_and_idempotent(client):
    request_id = str(uuid4())
    correct = client.post("/api/learning/quizzes/injection/attempts", json={"request_id": request_id, "selected_options": [1]})
    assert correct.status_code == 201
    assert correct.json()["score"] == 100
    replay = client.post("/api/learning/quizzes/injection/attempts", json={"request_id": request_id, "selected_options": [0]})
    assert replay.status_code == 201
    assert replay.json()["id"] == correct.json()["id"]
    assert replay.json()["score"] == 100
    wrong = client.post("/api/learning/quizzes/injection/attempts", json={"request_id": str(uuid4()), "selected_options": [0]})
    assert wrong.status_code == 201
    assert wrong.json()["score"] == 0
    assert client.post("/api/learning/quizzes/not-a-quiz/attempts", json={"request_id": str(uuid4()), "selected_options": [0]}).status_code == 404
    assert client.post("/api/learning/quizzes/injection/attempts", json={"request_id": str(uuid4()), "selected_options": [1], "score": 100}).status_code == 422
    assert len(client.get("/api/learning/quizzes/history?topic_id=injection").json()["items"]) == 2
    assert client.get("/api/learning/quizzes/performance").json()[0]["best_score"] == 100
    db = _db(client)
    try:
        assert db.scalar(select(func.count(QuizAttempt.id))) == 2
        assert db.scalar(select(func.count(Achievement.id)).where(Achievement.achievement_id == "first-perfect-quiz")) == 1
    finally:
        db.close()


def test_lab_requires_correct_challenge_and_server_verification(client):
    attempt_id = str(uuid4())
    started = client.post("/api/learning/labs/lab-sql-injection/attempts", json={"client_attempt_id": attempt_id})
    assert started.status_code == 201
    attempt = started.json()["id"]
    assert client.post("/api/learning/labs/not-supported/attempts", json={"client_attempt_id": str(uuid4())}).status_code == 404
    incorrect = client.patch(f"/api/learning/labs/lab-sql-injection/attempts/{attempt}", json={"selected_options": [0, 0, 0], "hinted_question_ids": [0]})
    assert incorrect.status_code == 200
    assert incorrect.json()["challenge_complete"] is False
    assert client.patch(f"/api/learning/labs/lab-sql-injection/attempts/{attempt}", json={"verify_fix": True}).status_code == 409
    correct = client.patch(f"/api/learning/labs/lab-sql-injection/attempts/{attempt}", json={"selected_options": [0, 1, 2], "hinted_question_ids": [0, 1]})
    assert correct.status_code == 200
    assert correct.json()["challenge_complete"] is True
    assert correct.json()["challenge_correct"] == 3
    assert correct.json()["hints_used"] == 2
    verified = client.patch(f"/api/learning/labs/lab-sql-injection/attempts/{attempt}", json={"verify_fix": True})
    assert verified.status_code == 200
    assert verified.json()["fix_verified"] is True
    assert verified.json()["status"] == "completed"
    replay = client.patch(f"/api/learning/labs/lab-sql-injection/attempts/{attempt}", json={"selected_options": [0, 0, 0]})
    assert replay.status_code == 200
    assert replay.json()["challenge_correct"] == 3
    assert replay.json()["fix_verified"] is True
    progress = client.get("/api/learning/progress").json()
    assert "lab-sql-injection" in progress["completed_lessons"]
    assert progress["lab_state"]["lab-sql-injection"]["fix_verified"] is True
    assert client.post("/api/learning/lessons/lab-sql-injection/complete").status_code == 200
    db = _db(client)
    try:
        stored = db.get(LabAttempt, __import__("uuid").UUID(attempt))
        assert stored.fix_verified is True
        assert not hasattr(stored, "selected_options")
        assert db.scalar(select(func.count(Achievement.id)).where(Achievement.achievement_id == "first-lab-completed")) == 1
    finally:
        db.close()


def test_xss_csrf_and_idor_labs_share_server_verified_lifecycle(client):
    cases = {
        "lab-xss": [1, 2, 1],
        "lab-csrf": [0, 2, 1],
        "lab-idor": [2, 0, 1],
    }
    for lab_id, answers in cases.items():
        started = client.post(f"/api/learning/labs/{lab_id}/attempts", json={"client_attempt_id": str(uuid4())})
        assert started.status_code == 201
        attempt_id = started.json()["id"]
        assert started.json()["challenge_total"] == 3
        challenged = client.patch(f"/api/learning/labs/{lab_id}/attempts/{attempt_id}", json={"selected_options": answers, "hinted_question_ids": [0]})
        assert challenged.status_code == 200
        assert challenged.json()["challenge_complete"] is True
        verified = client.patch(f"/api/learning/labs/{lab_id}/attempts/{attempt_id}", json={"verify_fix": True})
        assert verified.status_code == 200
        assert verified.json()["fix_verified"] is True
        assert lab_id in client.get("/api/learning/progress").json()["completed_lessons"]


def test_legacy_import_is_explicit_merge_only_and_idempotent(client):
    client.post("/api/learning/lessons/http-https/complete")
    source_id = str(uuid4())
    payload = {"source_id": source_id, "completed_lessons": ["intro-cybersecurity"], "bookmarks": ["injection"], "quiz_scores": {"injection": 100}, "lab_state": {"lab-sql-injection": {"fixVerified": True, "hintsUsed": 2}}, "exercise_steps": {"injection": 2}, "lesson_activity_at": {}}
    first = client.post("/api/learning/progress/import-legacy", json=payload)
    assert first.status_code == 200
    data = first.json()
    assert data["completed_lessons"] == ["http-https"]
    assert data["legacy_completed_lessons"] == ["intro-cybersecurity"]
    assert data["legacy_quiz_scores"]["injection"] == 100
    assert data["exercise_steps"]["injection"] == 2
    assert data["legacy_imported"] is True
    replay = client.post("/api/learning/progress/import-legacy", json=payload)
    assert replay.status_code == 200
    assert replay.json()["legacy_quiz_scores"]["injection"] == 100
    db = _db(client)
    try:
        assert db.scalar(select(func.count(LearningProgressImport.id))) == 1
        assert db.scalar(select(func.count(QuizAttempt.id))) == 0
        assert db.scalar(select(func.count(Achievement.id)).where(Achievement.achievement_id == "first-perfect-quiz")) == 0
    finally:
        db.close()


def test_learning_progress_and_dashboard_analytics_endpoints_are_available(client):
    progress = client.get("/api/learning/progress")
    assert progress.status_code == 200
    assert progress.json()["legacy_completed_lessons"] == []
    dashboard = client.get("/api/analytics/overview")
    assert dashboard.status_code == 200
    assert dashboard.json()["learning"]["completed_lessons"] == 0
