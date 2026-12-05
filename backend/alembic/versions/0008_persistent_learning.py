"""Add user- and workspace-scoped persistent learning records.

Revision ID: 0008_persistent_learning
Revises: 0007_scope_evidence_expiry
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_persistent_learning"
down_revision: Union[str, None] = "0007_scope_evidence_expiry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "learning_progress",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("curriculum_version", sa.String(40), nullable=False),
        sa.Column("completed_lessons", sa.JSON(), nullable=False),
        sa.Column("legacy_completed_lessons", sa.JSON(), nullable=False),
        sa.Column("bookmarks", sa.JSON(), nullable=False),
        sa.Column("legacy_quiz_scores", sa.JSON(), nullable=False),
        sa.Column("legacy_lab_state", sa.JSON(), nullable=False),
        sa.Column("legacy_import_sources", sa.JSON(), nullable=False),
        sa.Column("exercise_steps", sa.JSON(), nullable=False),
        sa.Column("last_lesson_id", sa.String(100), nullable=True),
        sa.Column("lesson_activity_at", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", name="uq_learning_progress_user_workspace"),
    )
    op.create_index("ix_learning_progress_workspace_updated", "learning_progress", ["workspace_id", "updated_at"])

    op.create_table(
        "learning_activities",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("lesson_id", sa.String(100), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("event_type IN ('lesson_opened', 'lesson_completed', 'quiz_scored', 'exercise_step', 'lab_started', 'lab_completed', 'legacy_imported')", name="ck_learning_activities_type"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learning_activity_user_workspace_time", "learning_activities", ["user_id", "workspace_id", "occurred_at"])

    op.create_table(
        "quiz_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quiz_id", sa.String(120), nullable=False),
        sa.Column("topic_id", sa.String(100), nullable=False),
        sa.Column("curriculum_version", sa.String(40), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("correct_answers", sa.Integer(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("score >= 0 AND score <= 100", name="ck_quiz_attempt_score_range"),
        sa.CheckConstraint("total_questions > 0 AND correct_answers >= 0 AND correct_answers <= total_questions", name="ck_quiz_attempt_counts"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", "request_id", name="uq_quiz_attempt_idempotency"),
    )
    op.create_index("ix_quiz_attempts_user_workspace_time", "quiz_attempts", ["user_id", "workspace_id", "attempted_at"])
    op.create_index("ix_quiz_attempts_user_workspace_quiz", "quiz_attempts", ["user_id", "workspace_id", "quiz_id"])

    op.create_table(
        "lab_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("lab_id", sa.String(100), nullable=False),
        sa.Column("client_attempt_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("challenge_complete", sa.Boolean(), nullable=False),
        sa.Column("challenge_correct", sa.Integer(), nullable=False),
        sa.Column("challenge_total", sa.Integer(), nullable=False),
        sa.Column("hints_used", sa.Integer(), nullable=False),
        sa.Column("fix_verified", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('in_progress', 'completed')", name="ck_lab_attempt_status"),
        sa.CheckConstraint("hints_used >= 0", name="ck_lab_attempt_hints_nonnegative"),
        sa.CheckConstraint("challenge_total >= 0 AND challenge_correct >= 0 AND challenge_correct <= challenge_total", name="ck_lab_attempt_challenge_counts"),
        sa.CheckConstraint("fix_verified = 0 OR status = 'completed'", name="ck_lab_attempt_fix_requires_complete"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", "lab_id", "client_attempt_id", name="uq_lab_attempt_idempotency"),
    )
    op.create_index("ix_lab_attempts_user_workspace_time", "lab_attempts", ["user_id", "workspace_id", "started_at"])
    op.create_index("ix_lab_attempts_user_workspace_lab", "lab_attempts", ["user_id", "workspace_id", "lab_id"])

    op.create_table(
        "learning_achievements",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("achievement_id", sa.String(80), nullable=False),
        sa.Column("earned_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", "achievement_id", name="uq_learning_achievement_user_workspace_key"),
    )
    op.create_index("ix_learning_achievements_user_workspace_time", "learning_achievements", ["user_id", "workspace_id", "earned_at"])

    op.create_table(
        "learning_progress_imports",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", "source_id", name="uq_learning_import_source"),
    )


def downgrade() -> None:
    op.drop_table("learning_progress_imports")
    op.drop_index("ix_learning_achievements_user_workspace_time", table_name="learning_achievements")
    op.drop_table("learning_achievements")
    op.drop_index("ix_lab_attempts_user_workspace_lab", table_name="lab_attempts")
    op.drop_index("ix_lab_attempts_user_workspace_time", table_name="lab_attempts")
    op.drop_table("lab_attempts")
    op.drop_index("ix_quiz_attempts_user_workspace_quiz", table_name="quiz_attempts")
    op.drop_index("ix_quiz_attempts_user_workspace_time", table_name="quiz_attempts")
    op.drop_table("quiz_attempts")
    op.drop_index("ix_learning_activity_user_workspace_time", table_name="learning_activities")
    op.drop_table("learning_activities")
    op.drop_index("ix_learning_progress_workspace_updated", table_name="learning_progress")
    op.drop_table("learning_progress")
