from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class LearningProgress(Base):
    __tablename__ = "learning_progress"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", name="uq_learning_progress_user_workspace"),
        Index("ix_learning_progress_workspace_updated", "workspace_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    curriculum_version: Mapped[str] = mapped_column(String(40), nullable=False, default="2025-v1")
    completed_lessons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    legacy_completed_lessons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    bookmarks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    legacy_quiz_scores: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    legacy_lab_state: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    legacy_import_sources: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    exercise_steps: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_lesson_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lesson_activity_at: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class LearningActivity(Base):
    __tablename__ = "learning_activities"
    __table_args__ = (
        Index("ix_learning_activity_user_workspace_time", "user_id", "workspace_id", "occurred_at"),
        CheckConstraint("event_type IN ('lesson_opened', 'lesson_completed', 'quiz_scored', 'exercise_step', 'lab_started', 'lab_completed', 'legacy_imported')", name="ck_learning_activities_type"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    lesson_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", "request_id", name="uq_quiz_attempt_idempotency"),
        Index("ix_quiz_attempts_user_workspace_time", "user_id", "workspace_id", "attempted_at"),
        Index("ix_quiz_attempts_user_workspace_quiz", "user_id", "workspace_id", "quiz_id"),
        CheckConstraint("score >= 0 AND score <= 100", name="ck_quiz_attempt_score_range"),
        CheckConstraint("total_questions > 0 AND correct_answers >= 0 AND correct_answers <= total_questions", name="ck_quiz_attempt_counts"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    quiz_id: Mapped[str] = mapped_column(String(120), nullable=False)
    topic_id: Mapped[str] = mapped_column(String(100), nullable=False)
    curriculum_version: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_answers: Mapped[int] = mapped_column(Integer, nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class LabAttempt(Base):
    __tablename__ = "lab_attempts"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", "lab_id", "client_attempt_id", name="uq_lab_attempt_idempotency"),
        Index("ix_lab_attempts_user_workspace_time", "user_id", "workspace_id", "started_at"),
        Index("ix_lab_attempts_user_workspace_lab", "user_id", "workspace_id", "lab_id"),
        CheckConstraint("status IN ('in_progress', 'completed')", name="ck_lab_attempt_status"),
        CheckConstraint("hints_used >= 0", name="ck_lab_attempt_hints_nonnegative"),
        CheckConstraint("challenge_total >= 0 AND challenge_correct >= 0 AND challenge_correct <= challenge_total", name="ck_lab_attempt_challenge_counts"),
        CheckConstraint("fix_verified = 0 OR status = 'completed'", name="ck_lab_attempt_fix_requires_complete"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    lab_id: Mapped[str] = mapped_column(String(100), nullable=False)
    client_attempt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="in_progress")
    challenge_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    challenge_correct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    challenge_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hints_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fix_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Achievement(Base):
    __tablename__ = "learning_achievements"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", "achievement_id", name="uq_learning_achievement_user_workspace_key"),
        Index("ix_learning_achievements_user_workspace_time", "user_id", "workspace_id", "earned_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    achievement_id: Mapped[str] = mapped_column(String(80), nullable=False)
    earned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class LearningProgressImport(Base):
    __tablename__ = "learning_progress_imports"
    __table_args__ = (UniqueConstraint("user_id", "workspace_id", "source_id", name="uq_learning_import_source"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
