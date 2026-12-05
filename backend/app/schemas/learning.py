from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LegacyLabState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challengeComplete: bool = False
    hintsUsed: int = Field(default=0, ge=0, le=3)
    correctAnswers: int = Field(default=0, ge=0, le=3)
    fixVerified: bool = False
    hintedQuestionIds: list[int] = Field(default_factory=list, max_length=3)


class LegacyProgressImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    completed_lessons: list[str] = Field(default_factory=list, max_length=100)
    bookmarks: list[str] = Field(default_factory=list, max_length=100)
    # These are retained as explicitly unverified historical values, never used for awards.
    quiz_scores: dict[str, int] = Field(default_factory=dict, max_length=100)
    lab_state: dict[str, LegacyLabState] = Field(default_factory=dict, max_length=20)
    exercise_steps: dict[str, int] = Field(default_factory=dict, max_length=100)
    lesson_activity_at: dict[str, datetime] = Field(default_factory=dict, max_length=100)


class LearningProgressResponse(BaseModel):
    curriculum_version: str
    completed_lessons: list[str]
    legacy_completed_lessons: list[str]
    bookmarks: list[str]
    legacy_quiz_scores: dict[str, int]
    legacy_lab_state: dict
    exercise_steps: dict[str, int]
    last_lesson_id: str | None
    lesson_activity_at: dict[str, str]
    updated_at: datetime | None
    quiz_attempts: int
    quiz_best_scores: dict[str, int]
    lab_state: dict
    achievements: list[dict]
    legacy_imported: bool


class LessonAccessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID


class BookmarkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bookmarks: list[str] = Field(max_length=100)


class ExerciseProgressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completed_steps: int = Field(ge=0, le=3)


class QuizAttemptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    selected_options: list[int] = Field(min_length=1, max_length=10)


class QuizAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    quiz_id: str
    topic_id: str
    curriculum_version: str
    score: int
    total_questions: int
    correct_answers: int
    attempted_at: datetime


class QuizHistoryResponse(BaseModel):
    items: list[QuizAttemptResponse]
    performance: list[dict]


class LabAttemptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_attempt_id: UUID


class LabAttemptUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_options: list[int] | None = Field(default=None, min_length=3, max_length=3)
    hinted_question_ids: list[int] = Field(default_factory=list, max_length=3)
    verify_fix: bool = False


class LabAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lab_id: str
    status: str
    challenge_complete: bool
    challenge_correct: int
    challenge_total: int
    hints_used: int
    fix_verified: bool
    started_at: datetime
    completed_at: datetime | None


class LabHistoryResponse(BaseModel):
    items: list[LabAttemptResponse]


class LearningActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    event_type: str
    lesson_id: str | None
    score: int | None
    occurred_at: datetime


class AchievementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    achievement_id: str
    earned_at: datetime
