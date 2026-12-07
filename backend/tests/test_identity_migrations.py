import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG = BACKEND_DIR / "alembic.ini"


def _upgrade(database_path: Path, revision: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite:///{database_path}"
    environment["PYTHONPATH"] = str(BACKEND_DIR)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_CONFIG), "upgrade", revision],
        cwd=BACKEND_DIR,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "Alembic upgrade failed without exposing environment values."


def test_identity_migration_from_empty_database(tmp_path):
    database_path = tmp_path / "empty.sqlite"
    _upgrade(database_path, "head")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        table_names = set(inspect(engine).get_table_names())
        assert {
            "users",
            "workspaces",
            "workspace_memberships",
            "auth_sessions",
            "login_attempts",
            "assets",
            "asset_scopes",
            "scope_rules",
            "authorization_evidence",
            "chat_sessions",
            "chat_messages",
            "learning_progress",
            "learning_activities",
            "quiz_attempts",
            "lab_attempts",
            "learning_achievements",
            "learning_progress_imports",
            "assessments",
            "findings",
            "finding_events",
        } <= table_names
        progress_columns = {column["name"] for column in inspect(engine).get_columns("learning_progress")}
        assert "exercise_steps" in progress_columns
        assert "legacy_completed_lessons" in progress_columns
        columns = {column["name"]: column for column in inspect(engine).get_columns("chat_sessions")}
        assert "workspace_id" in columns
        assert columns["workspace_id"]["nullable"] is True
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == (
            "0013_workspace_invitations"
            )
        auth_columns = {column["name"]: column for column in inspect(engine).get_columns("auth_sessions")}
        assert auth_columns["token_hash"]["nullable"] is True
        user_columns = {column["name"]: column for column in inspect(engine).get_columns("users")}
        assert user_columns["name"]["nullable"] is True
        assert any(
            index["name"] == "uq_auth_sessions_token_hash" and index["unique"]
            for index in inspect(engine).get_indexes("auth_sessions")
        )
        assert {"ix_audit_events_workspace_created", "ix_audit_events_actor_created", "ix_audit_events_type_created"} <= {
            index["name"] for index in inspect(engine).get_indexes("audit_events")
        }
        with engine.connect() as connection:
            triggers = {
                row[0] for row in connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                )
            }
        assert {
            "trg_audit_events_no_update",
            "trg_audit_events_no_delete",
            "trg_workspace_keep_owner_on_delete",
            "trg_workspace_keep_owner_on_role_change",
            "trg_finding_events_no_update",
            "trg_finding_events_no_delete",
        } <= triggers
    finally:
        engine.dispose()


def test_display_name_migration_repairs_legacy_login_query(tmp_path):
    from sqlalchemy import select
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import sessionmaker

    from app.core.config import Settings
    from app.models.identity import User
    from app.security.passwords import hash_password
    from app.services.auth import login

    database_path = tmp_path / "legacy-login.sqlite"
    _upgrade(database_path, "0011_learning_legacy_lessons")
    user_id, workspace_id = uuid4().hex, uuid4().hex
    password = "Synthetic-Legacy-Password-42!"
    timestamp = "2026-12-06T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id,email,password_hash,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (user_id, "legacy-login@example.invalid", hash_password(password), 1, timestamp, timestamp),
        )
        connection.execute(
            "INSERT INTO workspaces (id,name,created_at) VALUES (?,?,?)",
            (workspace_id, "Legacy workspace", timestamp),
        )
        connection.execute(
            "INSERT INTO workspace_memberships (id,user_id,workspace_id,role,created_at) VALUES (?,?,?,?,?)",
            (uuid4().hex, user_id, workspace_id, "owner", timestamp),
        )

    legacy_engine = create_engine(f"sqlite:///{database_path}")
    LegacySession = sessionmaker(bind=legacy_engine, autoflush=False, autocommit=False)
    try:
        with LegacySession() as db:
            with pytest.raises(OperationalError, match="no such column: users.name"):
                db.scalar(select(User).where(User.email == "legacy-login@example.invalid"))
    finally:
        legacy_engine.dispose()

    _upgrade(database_path, "head")
    upgraded_engine = create_engine(f"sqlite:///{database_path}")
    UpgradedSession = sessionmaker(bind=upgraded_engine, autoflush=False, autocommit=False)
    settings = Settings(_env_file=None, auth_secret_key="synthetic-test-auth-key-with-32-bytes")
    try:
        with UpgradedSession() as db:
            result = login(
                db,
                settings,
                email="LEGACY-LOGIN@example.invalid",
                password=password,
                source_identifier="test-source",
            )
            assert result.user.id.hex == user_id
            assert result.user.name is None
            assert result.memberships[0].role == "owner"
            assert result.raw_session_token
    finally:
        upgraded_engine.dispose()


def test_learning_migration_preserves_populated_0007_workspace_records(tmp_path):
    database_path = tmp_path / "populated-0007.sqlite"
    _upgrade(database_path, "0007_scope_evidence_expiry")
    user_id, workspace_id = uuid4().hex, uuid4().hex
    chat_id, asset_id, scope_id = uuid4().hex, uuid4().hex, uuid4().hex
    now = "2026-12-03T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute("INSERT INTO users (id,email,password_hash,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?)", (user_id, "migration@example.invalid", "synthetic-hash", 1, now, now))
        connection.execute("INSERT INTO workspaces (id,name,created_at) VALUES (?,?,?)", (workspace_id, "Preserved workspace", now))
        connection.execute("INSERT INTO workspace_memberships (id,user_id,workspace_id,role,created_at) VALUES (?,?,?,?,?)", (uuid4().hex, user_id, workspace_id, "owner", now))
        connection.execute("INSERT INTO chat_sessions (id,title,mode,workspace_id,created_at,updated_at) VALUES (?,?,?,?,?,?)", (chat_id, "Preserved synthetic chat", "beginner", workspace_id, now, now))
        connection.execute("INSERT INTO chat_messages (session_id,role,content,provider,model,created_at) VALUES (?,?,?,?,?,?)", (chat_id, "user", "synthetic legacy content", "mock", "simulated-v1", now))
        connection.execute("INSERT INTO assets (id,workspace_id,asset_type,canonical_value,display_name,description,status,created_by_user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)", (asset_id, workspace_id, "domain", "learn.example", "Training asset", "synthetic", "active", user_id, now, now))
        connection.execute("INSERT INTO asset_scopes (id,workspace_id,asset_id,status,expires_at,created_by_user_id,activated_at,revoked_at,private_network_acknowledged_at,private_network_acknowledged_by_user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (scope_id, workspace_id, asset_id, "draft", None, user_id, None, None, None, None, now, now))
        connection.execute("INSERT INTO scope_rules (id,scope_id,rule_type,effect,canonical_value,created_at) VALUES (?,?,?,?,?,?)", (uuid4().hex, scope_id, "domain", "include", "learn.example", now))
        connection.execute("INSERT INTO audit_events (id,actor_user_id,workspace_id,event_type,target_type,target_id,created_at) VALUES (?,?,?,?,?,?,?)", (uuid4().hex, user_id, workspace_id, "migration.synthetic", "asset", asset_id, now))

    _upgrade(database_path, "head")
    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT id,workspace_id,title FROM chat_sessions").fetchall() == [(chat_id, workspace_id, "Preserved synthetic chat")]
        assert connection.execute("SELECT session_id,content FROM chat_messages").fetchall() == [(chat_id, "synthetic legacy content")]
        assert connection.execute("SELECT id,canonical_value FROM assets").fetchall() == [(asset_id, "learn.example")]
        assert connection.execute("SELECT id,status FROM asset_scopes").fetchall() == [(scope_id, "draft")]
        assert connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM learning_progress").fetchone()[0] == 0
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0013_workspace_invitations"
        assert connection.execute("SELECT COUNT(*) FROM assessments").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM findings").fetchone()[0] == 0


def test_finding_history_triggers_on_actual_migrated_sqlite_schema(tmp_path):
    database_path = tmp_path / "finding-history.sqlite"
    _upgrade(database_path, "head")
    event_id = uuid4().hex
    timestamp = "2026-12-05T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO finding_events (id,finding_id,workspace_id,actor_user_id,event_type,previous_status,new_status,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (event_id, uuid4().hex, uuid4().hex, uuid4().hex, "created", None, "open", timestamp),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE finding_events SET new_status='fixed' WHERE id=?", (event_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM finding_events WHERE id=?", (event_id,))


def test_identity_migration_preserves_populated_0002_chat_data(tmp_path):
    database_path = tmp_path / "populated.sqlite"
    _upgrade(database_path, "0002_chat_sessions")
    session_id = uuid4().hex

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO chat_sessions (id, title, mode, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, "Existing synthetic conversation", "beginner", "2026-12-01T00:00:00+00:00", "2026-12-01T00:00:00+00:00"),
        )
        connection.execute(
            "INSERT INTO chat_messages (session_id, role, content, provider, model, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "user", "Synthetic legacy message", "mock", "deterministic", "2026-12-01T00:00:00+00:00"),
        )

    _upgrade(database_path, "head")

    with sqlite3.connect(database_path) as connection:
        session_rows = connection.execute(
            "SELECT id, title, workspace_id FROM chat_sessions"
        ).fetchall()
        message_rows = connection.execute(
            "SELECT session_id, role, content FROM chat_messages"
        ).fetchall()
        assert session_rows == [(session_id, "Existing synthetic conversation", None)]
        assert message_rows == [(session_id, "user", "Synthetic legacy message")]
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == 0
        foreign_keys = connection.execute("PRAGMA foreign_key_list(chat_sessions)").fetchall()
        assert any(row[2] == "workspaces" and row[3] == "workspace_id" for row in foreign_keys)


def test_auth_token_migration_preserves_existing_sessions(tmp_path):
    database_path = tmp_path / "auth-sessions.sqlite"
    _upgrade(database_path, "0003_identity_foundation")
    user_id = uuid4().hex
    auth_session_id = uuid4().hex

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "migrated@example.invalid", "hash-placeholder", 1,
             "2026-12-01T00:00:00+00:00", "2026-12-01T00:00:00+00:00"),
        )
        connection.execute(
            "INSERT INTO auth_sessions (id, user_id, created_at, expires_at, revoked_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (auth_session_id, user_id, "2026-12-01T00:00:00+00:00", "2026-12-01T01:00:00+00:00", None),
        )

    _upgrade(database_path, "head")

    with sqlite3.connect(database_path) as connection:
        assert connection.execute(
            "SELECT id, user_id, token_hash, revoked_at FROM auth_sessions"
        ).fetchall() == [(auth_session_id, user_id, None, None)]


def test_workspace_authorization_migration_preserves_populated_0004_database(tmp_path):
    database_path = tmp_path / "populated-0004.sqlite"
    _upgrade(database_path, "0004_auth_session_tokens")
    user_id = uuid4().hex
    workspace_id = uuid4().hex
    membership_id = uuid4().hex
    session_ids = [uuid4().hex for _ in range(12)]
    created_at = "2026-12-01T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "owner@example.invalid", "synthetic-hash", 1, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, ?, ?)",
            (workspace_id, "Existing workspace", created_at),
        )
        connection.execute(
            "INSERT INTO workspace_memberships (id, user_id, workspace_id, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (membership_id, user_id, workspace_id, "owner", created_at),
        )
        expected_sessions = []
        expected_messages = []
        for index, session_id in enumerate(session_ids):
            connection.execute(
                "INSERT INTO chat_sessions (id, title, mode, workspace_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, f"Adopted conversation {index}", "beginner", workspace_id, created_at, created_at),
            )
            expected_sessions.append(
                (session_id, f"Adopted conversation {index}", "beginner", workspace_id, created_at, created_at)
            )
            connection.execute(
                "INSERT INTO chat_messages (session_id, role, content, provider, model, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, "user", f"Synthetic history {index}", "mock", "simulated-v1", created_at),
            )
            expected_messages.append(
                (session_id, "user", f"Synthetic history {index}", "mock", "simulated-v1", created_at)
            )
        connection.commit()

    _upgrade(database_path, "head")
    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT id, name FROM workspaces").fetchall() == [(workspace_id, "Existing workspace")]
        assert connection.execute("SELECT id, user_id, workspace_id, role FROM workspace_memberships").fetchall() == [
            (membership_id, user_id, workspace_id, "owner")
        ]
        assert connection.execute(
            "SELECT id, title, mode, workspace_id, created_at, updated_at FROM chat_sessions ORDER BY id"
        ).fetchall() == sorted(expected_sessions)
        assert connection.execute(
            "SELECT session_id, role, content, provider, model, created_at FROM chat_messages ORDER BY session_id"
        ).fetchall() == sorted(expected_messages)
        assert connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 0
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE workspace_memberships SET role = 'member' WHERE id = ?", (membership_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM workspace_memberships WHERE id = ?", (membership_id,))
        audit_id = uuid4().hex
        connection.execute(
            "INSERT INTO audit_events (id, actor_user_id, workspace_id, event_type, target_type, target_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (audit_id, user_id, workspace_id, "test.event", "workspace", workspace_id, created_at),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE audit_events SET event_type = 'changed' WHERE id = ?", (audit_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM audit_events WHERE id = ?", (audit_id,))


def test_assets_migration_preserves_populated_0005_database(tmp_path):
    database_path = tmp_path / "populated-0005.sqlite"
    _upgrade(database_path, "0005_workspace_authorization_audit")
    user_id, workspace_id, membership_id = [uuid4().hex for _ in range(3)]
    auth_session_id, chat_id, audit_id = [uuid4().hex for _ in range(3)]
    created_at = "2026-12-01T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "preserved@example.invalid", "synthetic-hash", 1, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, ?, ?)",
            (workspace_id, "Preserved workspace", created_at),
        )
        connection.execute(
            "INSERT INTO workspace_memberships (id, user_id, workspace_id, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (membership_id, user_id, workspace_id, "owner", created_at),
        )
        connection.execute(
            "INSERT INTO auth_sessions (id, user_id, token_hash, created_at, expires_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?)",
            (auth_session_id, user_id, "a" * 64, created_at, "2027-01-01T00:00:00+00:00", None),
        )
        connection.execute(
            "INSERT INTO login_attempts (id, login_identifier_hash, source_identifier_hash, failure_count, window_started_at, last_attempt_at, cooldown_until, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uuid4().hex, "b" * 64, "c" * 64, 1, created_at, created_at, None, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO chat_sessions (id, title, mode, workspace_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id, "Preserved synthetic chat", "expert", workspace_id, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO chat_messages (session_id, role, content, provider, model, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id, "user", "Synthetic preserved message", "mock", "simulated", created_at),
        )
        connection.execute(
            "INSERT INTO audit_events (id, actor_user_id, workspace_id, event_type, target_type, target_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (audit_id, user_id, workspace_id, "synthetic.preserved", "chat_session", chat_id, created_at),
        )
        connection.commit()

    with sqlite3.connect(database_path) as connection:
        before = {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in (
                "users", "workspaces", "workspace_memberships", "auth_sessions",
                "login_attempts", "chat_sessions", "chat_messages", "audit_events",
            )
        }

    _upgrade(database_path, "head")

    with sqlite3.connect(database_path) as connection:
        after = {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in before
        }
        assert after["users"] == [(*row, None) for row in before["users"]]
        assert {table: rows for table, rows in after.items() if table != "users"} == {
            table: rows for table, rows in before.items() if table != "users"
        }
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0013_workspace_invitations"
        assert connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM asset_scopes").fetchone()[0] == 0


def test_scope_activation_trigger_requires_future_evidence_expiry(tmp_path):
    database_path = tmp_path / "scope-evidence-expiry.sqlite"
    _upgrade(database_path, "head")
    user_id, workspace_id, missing_scope_id, valid_scope_id = [uuid4().hex for _ in range(4)]
    missing_rule_id, valid_rule_id, missing_evidence_id, valid_evidence_id, current_extra_evidence_id = [
        uuid4().hex for _ in range(5)
    ]
    now = datetime.now(timezone.utc)
    created_at = now.isoformat()
    scope_expiry = (now + timedelta(days=10)).isoformat()
    evidence_expiry = (now + timedelta(days=2)).isoformat()

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "expiry-trigger@example.invalid", "synthetic-hash", 1, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, ?, ?)",
            (workspace_id, "Evidence expiry workspace", created_at),
        )
        for scope_id in (missing_scope_id, valid_scope_id):
            connection.execute(
                "INSERT INTO asset_scopes (id, workspace_id, status, expires_at, created_by_user_id, created_at, updated_at) "
                "VALUES (?, ?, 'draft', ?, ?, ?, ?)",
                (scope_id, workspace_id, scope_expiry, user_id, created_at, created_at),
            )
        for scope_id, rule_id in (
            (missing_scope_id, missing_rule_id),
            (valid_scope_id, valid_rule_id),
        ):
            connection.execute(
                "INSERT INTO scope_rules (id, scope_id, rule_type, effect, canonical_value, created_at) "
                "VALUES (?, ?, 'domain', 'include', 'example.invalid', ?)",
                (rule_id, scope_id, created_at),
            )
        connection.execute(
            "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, expires_at, created_by_user_id, created_at) "
            "VALUES (?, ?, 'ticket_reference', 'SYNTHETIC-MISSING-EXPIRY', NULL, ?, ?)",
            (missing_evidence_id, missing_scope_id, user_id, created_at),
        )
        connection.execute(
            "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, expires_at, created_by_user_id, created_at) "
            "VALUES (?, ?, 'ticket_reference', 'SYNTHETIC-CURRENT-BUT-INVALID-SET', ?, ?, ?)",
            (current_extra_evidence_id, missing_scope_id, evidence_expiry, user_id, created_at),
        )
        connection.execute(
            "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, expires_at, created_by_user_id, created_at) "
            "VALUES (?, ?, 'ticket_reference', 'SYNTHETIC-SHORTER-EXPIRY', ?, ?, ?)",
            (valid_evidence_id, valid_scope_id, evidence_expiry, user_id, created_at),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE asset_scopes SET status = 'active', activated_at = ? WHERE id = ?",
                (created_at, missing_scope_id),
            )
        assert connection.execute(
            "SELECT status FROM asset_scopes WHERE id = ?", (missing_scope_id,)
        ).fetchone()[0] == "draft"
        connection.execute(
            "UPDATE asset_scopes SET status = 'active', activated_at = ? WHERE id = ?",
            (created_at, valid_scope_id),
        )
        assert connection.execute(
            "SELECT status FROM asset_scopes WHERE id = ?", (valid_scope_id,)
        ).fetchone()[0] == "active"


def test_asset_scope_guards_allow_revocation_but_freeze_active_scope(tmp_path):
    database_path = tmp_path / "asset-scope-guards.sqlite"
    _upgrade(database_path, "head")
    user_id, workspace_id, asset_id, scope_id, rule_id, evidence_id, extra_rule_id, extra_evidence_id = [
        uuid4().hex for _ in range(8)
    ]
    created_at = "2026-12-01T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "scope-guard@example.invalid", "synthetic-hash", 1, created_at, created_at),
        )
        connection.execute("INSERT INTO workspaces (id, name, created_at) VALUES (?, ?, ?)", (workspace_id, "Scope workspace", created_at))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO asset_scopes (id, workspace_id, status, expires_at, created_by_user_id, activated_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (uuid4().hex, workspace_id, "active", "2027-01-01T00:00:00+00:00", user_id, created_at, created_at, created_at),
            )
        connection.execute(
            "INSERT INTO assets (id, workspace_id, asset_type, canonical_value, status, created_by_user_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (asset_id, workspace_id, "domain", "scope.example.invalid", "active", user_id, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO asset_scopes (id, workspace_id, asset_id, status, expires_at, created_by_user_id, activated_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (scope_id, workspace_id, asset_id, "draft", "2027-01-01T00:00:00+00:00", user_id, None, created_at, created_at),
        )
        connection.execute(
            "INSERT INTO scope_rules (id, scope_id, rule_type, effect, canonical_value, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (rule_id, scope_id, "domain", "include", "scope.example.invalid", created_at),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE asset_scopes SET status = 'active', activated_at = ? WHERE id = ?", (created_at, scope_id))
        connection.execute(
            "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, valid_from, expires_at, created_by_user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (evidence_id, scope_id, "ticket_reference", "SYNTHETIC-REF", created_at, "2027-02-01T00:00:00+00:00", user_id, created_at),
        )
        connection.execute("UPDATE asset_scopes SET status = 'active', activated_at = ? WHERE id = ?", (created_at, scope_id))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE assets SET status = 'archived' WHERE id = ?", (asset_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE asset_scopes SET expires_at = '2028-01-01T00:00:00+00:00' WHERE id = ?", (scope_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO scope_rules (id, scope_id, rule_type, effect, canonical_value, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (extra_rule_id, scope_id, "domain", "exclude", "other.example.invalid", created_at),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE scope_rules SET canonical_value = 'changed.example.invalid' WHERE id = ?", (rule_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM scope_rules WHERE id = ?", (rule_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, expires_at, created_by_user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (extra_evidence_id, scope_id, "ticket_reference", "SYNTHETIC-SECOND-REF", "2027-03-01T00:00:00+00:00", user_id, created_at),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE authorization_evidence SET reference_code = 'changed-reference' WHERE id = ?", (evidence_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM authorization_evidence WHERE id = ?", (evidence_id,))

        connection.execute(
            "UPDATE asset_scopes SET status = 'revoked', revoked_at = ?, updated_at = ? WHERE id = ?",
            (created_at, created_at, scope_id),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE asset_scopes SET status = 'active', revoked_at = NULL WHERE id = ?", (scope_id,)
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE asset_scopes SET expires_at = '2028-01-01T00:00:00+00:00' WHERE id = ?", (scope_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO scope_rules (id, scope_id, rule_type, effect, canonical_value, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (extra_rule_id, scope_id, "domain", "exclude", "other.example.invalid", created_at),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE scope_rules SET canonical_value = 'changed.example.invalid' WHERE id = ?", (rule_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM scope_rules WHERE id = ?", (rule_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO authorization_evidence (id, scope_id, evidence_type, reference_code, expires_at, created_by_user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (extra_evidence_id, scope_id, "ticket_reference", "SYNTHETIC-SECOND-REF", "2027-03-01T00:00:00+00:00", user_id, created_at),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE authorization_evidence SET reference_code = 'changed-reference' WHERE id = ?", (evidence_id,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM authorization_evidence WHERE id = ?", (evidence_id,))
        connection.execute("UPDATE assets SET status = 'archived' WHERE id = ?", (asset_id,))


def test_learning_progress_schema_reconciliation_preserves_existing_state(tmp_path):
    database_path = tmp_path / "learning-schema-drift.sqlite"
    _upgrade(database_path, "0010_cwe_verification_provenance")
    user_id, workspace_id, progress_id = (uuid4().hex for _ in range(3))
    timestamp = "2026-12-05T00:00:00+00:00"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (id,email,password_hash,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (user_id, "learning-migration@example.invalid", "synthetic-hash", 1, timestamp, timestamp),
        )
        connection.execute("INSERT INTO workspaces (id,name,created_at) VALUES (?,?,?)", (workspace_id, "Learning workspace", timestamp))
        connection.execute(
            "INSERT INTO learning_progress (id,user_id,workspace_id,curriculum_version,completed_lessons,legacy_completed_lessons,bookmarks,legacy_quiz_scores,legacy_lab_state,legacy_import_sources,exercise_steps,last_lesson_id,lesson_activity_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (progress_id, user_id, workspace_id, "2025-v1", '["lesson-one"]', '["old-lesson"]', '["bookmarked-topic"]', '{"quiz":80}', '{"lab":{"challengeComplete":true}}', '["source"]', '{"exercise":2}', "lesson-one", '{"lesson-one":"2026-12-04T00:00:00+00:00"}', timestamp, timestamp),
        )
        # Simulate local schema drift while retaining the data the affected
        # schema actually contained.
        connection.execute("ALTER TABLE learning_progress DROP COLUMN legacy_completed_lessons")
        connection.execute("UPDATE alembic_version SET version_num='0010_cwe_verification_provenance'")
        connection.commit()

    _upgrade(database_path, "head")
    with sqlite3.connect(database_path) as connection:
        columns = {row[1]: row for row in connection.execute("PRAGMA table_info(learning_progress)")}
        assert "legacy_completed_lessons" in columns
        assert columns["legacy_completed_lessons"][2].upper() == "JSON"
        assert columns["legacy_completed_lessons"][3] == 1
        row = connection.execute(
            "SELECT completed_lessons, legacy_completed_lessons, bookmarks, legacy_quiz_scores, legacy_lab_state, legacy_import_sources, exercise_steps, last_lesson_id, lesson_activity_at FROM learning_progress WHERE id=?",
            (progress_id,),
        ).fetchone()
        assert row == ('["lesson-one"]', "[]", '["bookmarked-topic"]', '{"quiz":80}', '{"lab":{"challengeComplete":true}}', '["source"]', '{"exercise":2}', "lesson-one", '{"lesson-one":"2026-12-04T00:00:00+00:00"}')
        assert connection.execute("SELECT COUNT(*) FROM learning_progress").fetchone()[0] == 1
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0013_workspace_invitations"
