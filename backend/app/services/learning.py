"""Workspace- and user-scoped learning persistence and trusted scoring."""
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.learning.catalog import (
    ACHIEVEMENT_IDS, CURRICULUM_VERSION, FOUNDATION_LESSONS, LESSON_IDS,
    EXERCISE_STEP_COUNTS, LAB_CHALLENGE_ANSWERS, MODULE_QUIZ_ANSWERS, REFLECTION_LESSONS,
    SUPPORTED_LAB_IDS,
)
from app.models.learning import Achievement, LabAttempt, LearningActivity, LearningProgress, LearningProgressImport, QuizAttempt, utc_now
from app.services.audit import record_audit_event
from app.services.authorization import WorkspaceAccess


class LearningNotFound(Exception): pass
class LearningConflict(Exception): pass
class InvalidLearningInput(Exception): pass


def _scope(access: WorkspaceAccess):
    return (LearningProgress.user_id == access.user.id, LearningProgress.workspace_id == access.workspace.id)


def get_progress_row(db: Session, access: WorkspaceAccess, *, create: bool = False) -> LearningProgress | None:
    row = db.scalar(select(LearningProgress).where(*_scope(access)))
    if row is None and create:
        row = LearningProgress(user_id=access.user.id, workspace_id=access.workspace.id, curriculum_version=CURRICULUM_VERSION)
        db.add(row)
        db.flush()
    return row


def _award(db: Session, access: WorkspaceAccess, achievement_id: str) -> None:
    existing = db.scalar(select(Achievement.id).where(
        Achievement.user_id == access.user.id,
        Achievement.workspace_id == access.workspace.id,
        Achievement.achievement_id == achievement_id,
    ))
    if existing is None:
        db.add(Achievement(user_id=access.user.id, workspace_id=access.workspace.id, achievement_id=achievement_id))


def _activity(db: Session, access: WorkspaceAccess, event_type: str, lesson_id: str | None, score: int | None = None, event_id: UUID | None = None, occurred_at: datetime | None = None) -> LearningActivity:
    row = LearningActivity(
        id=event_id or uuid4(), user_id=access.user.id, workspace_id=access.workspace.id,
        event_type=event_type, lesson_id=lesson_id, score=score, occurred_at=occurred_at or utc_now(),
    )
    db.add(row)
    return row


def _achievement_rows(db: Session, access: WorkspaceAccess):
    return db.scalars(select(Achievement).where(
        Achievement.user_id == access.user.id,
        Achievement.workspace_id == access.workspace.id,
    ).order_by(Achievement.earned_at.desc())).all()


def _progress_response(db: Session, access: WorkspaceAccess, row: LearningProgress | None) -> dict:
    row = row or LearningProgress(curriculum_version=CURRICULUM_VERSION)
    quizzes = db.scalars(select(QuizAttempt).where(
        QuizAttempt.user_id == access.user.id,
        QuizAttempt.workspace_id == access.workspace.id,
    ).order_by(QuizAttempt.attempted_at.desc())).all()
    lab_rows = db.scalars(select(LabAttempt).where(
        LabAttempt.user_id == access.user.id,
        LabAttempt.workspace_id == access.workspace.id,
    ).order_by(LabAttempt.started_at.desc())).all()
    latest_labs = {}
    for item in lab_rows:
        latest_labs.setdefault(item.lab_id, item)
    return {
        "curriculum_version": row.curriculum_version,
        "completed_lessons": row.completed_lessons or [],
        "legacy_completed_lessons": row.legacy_completed_lessons or [],
        "bookmarks": row.bookmarks or [],
        "legacy_quiz_scores": row.legacy_quiz_scores or {},
        "legacy_lab_state": row.legacy_lab_state or {},
        "exercise_steps": row.exercise_steps or {},
        "last_lesson_id": row.last_lesson_id,
        "lesson_activity_at": row.lesson_activity_at or {},
        "updated_at": row.updated_at,
        "quiz_attempts": len(quizzes),
        "quiz_best_scores": _best_scores(quizzes),
        "lab_state": {key: _lab_dict(value) for key, value in latest_labs.items()},
        "achievements": [{"achievement_id": item.achievement_id, "earned_at": item.earned_at} for item in _achievement_rows(db, access)],
        "legacy_imported": bool(row.legacy_import_sources),
    }


def _best_scores(rows: list[QuizAttempt]) -> dict:
    best: dict[str, int] = {}
    for row in rows:
        best[row.quiz_id] = max(best.get(row.quiz_id, 0), row.score)
    return best


def _lab_dict(row: LabAttempt) -> dict:
    return {
        "attempt_id": row.id, "lab_id": row.lab_id, "status": row.status,
        "challenge_complete": row.challenge_complete, "challenge_correct": row.challenge_correct,
        "challenge_total": row.challenge_total, "hints_used": row.hints_used,
        "fix_verified": row.fix_verified, "started_at": row.started_at,
        "completed_at": row.completed_at,
    }


def retrieve_progress(db: Session, access: WorkspaceAccess) -> dict:
    return _progress_response(db, access, get_progress_row(db, access))


def list_activity(db: Session, access: WorkspaceAccess, limit: int = 30) -> list[LearningActivity]:
    return db.scalars(select(LearningActivity).where(
        LearningActivity.user_id == access.user.id,
        LearningActivity.workspace_id == access.workspace.id,
    ).order_by(LearningActivity.occurred_at.desc(), LearningActivity.id.desc()).limit(limit)).all()


def record_lesson_access(db: Session, access: WorkspaceAccess, lesson_id: str, event_id: UUID) -> dict:
    if lesson_id not in LESSON_IDS:
        raise LearningNotFound
    existing = db.get(LearningActivity, event_id)
    if existing:
        if existing.user_id != access.user.id or existing.workspace_id != access.workspace.id:
            raise LearningConflict
        return retrieve_progress(db, access)
    row = get_progress_row(db, access, create=True)
    row.last_lesson_id = lesson_id
    timestamps = dict(row.lesson_activity_at or {})
    timestamps[lesson_id] = utc_now().isoformat()
    row.lesson_activity_at = timestamps
    row.updated_at = utc_now()
    _activity(db, access, "lesson_opened", lesson_id, event_id=event_id)
    db.commit()
    return retrieve_progress(db, access)


def complete_lesson(db: Session, access: WorkspaceAccess, lesson_id: str) -> dict:
    if lesson_id not in LESSON_IDS:
        raise LearningNotFound
    if lesson_id in SUPPORTED_LAB_IDS:
        verified = db.scalar(select(LabAttempt.id).where(
            LabAttempt.user_id == access.user.id, LabAttempt.workspace_id == access.workspace.id,
            LabAttempt.lab_id == lesson_id, LabAttempt.fix_verified.is_(True),
        ))
        if verified is None:
            raise LearningConflict
    row = get_progress_row(db, access, create=True)
    completed = list(row.completed_lessons or [])
    if lesson_id not in completed:
        completed.append(lesson_id)
        row.completed_lessons = completed
        row.updated_at = utc_now()
        _activity(db, access, "lesson_completed", lesson_id)
        record_audit_event(db, event_type="learning.lesson.completed", actor_user_id=access.user.id, workspace_id=access.workspace.id, target_type="lesson", target_id=lesson_id)
        _award(db, access, ACHIEVEMENT_IDS["first_lesson"])
        if FOUNDATION_LESSONS.issubset(set(completed)):
            _award(db, access, ACHIEVEMENT_IDS["foundations"])
        db.commit()
    return retrieve_progress(db, access)


def update_bookmarks(db: Session, access: WorkspaceAccess, bookmarks: list[str]) -> dict:
    if len(bookmarks) > 100 or any(item not in LESSON_IDS and item not in MODULE_QUIZ_ANSWERS for item in bookmarks):
        raise InvalidLearningInput
    row = get_progress_row(db, access, create=True)
    row.bookmarks = list(dict.fromkeys(bookmarks))
    row.updated_at = utc_now()
    db.commit()
    return retrieve_progress(db, access)


def update_exercise_steps(db: Session, access: WorkspaceAccess, exercise_id: str, completed_steps: int) -> dict:
    maximum = EXERCISE_STEP_COUNTS.get(exercise_id)
    if maximum is None or completed_steps > maximum:
        raise InvalidLearningInput
    row = get_progress_row(db, access, create=True)
    steps = dict(row.exercise_steps or {})
    previous = steps.get(exercise_id, 0)
    if completed_steps > previous:
        steps[exercise_id] = completed_steps
        row.exercise_steps = steps
        row.updated_at = utc_now()
        _activity(db, access, "exercise_step", exercise_id)
        db.commit()
    return retrieve_progress(db, access)


def _quiz_answer(quiz_id: str) -> tuple[str, tuple[int, ...]]:
    if quiz_id in MODULE_QUIZ_ANSWERS:
        return quiz_id, (MODULE_QUIZ_ANSWERS[quiz_id],)
    if quiz_id.startswith("reflection:") and quiz_id.removeprefix("reflection:") in REFLECTION_LESSONS:
        return quiz_id.removeprefix("reflection:"), (0,)
    raise LearningNotFound


def submit_quiz(db: Session, access: WorkspaceAccess, quiz_id: str, request_id: UUID, selected_options: list[int]) -> QuizAttempt:
    topic_id, answers = _quiz_answer(quiz_id)
    if len(selected_options) != len(answers) or any(item not in range(3) for item in selected_options):
        raise InvalidLearningInput
    existing = db.scalar(select(QuizAttempt).where(
        QuizAttempt.user_id == access.user.id, QuizAttempt.workspace_id == access.workspace.id,
        QuizAttempt.request_id == request_id,
    ))
    if existing:
        if existing.quiz_id != quiz_id:
            raise LearningConflict
        return existing
    correct = sum(given == expected for given, expected in zip(selected_options, answers))
    total = len(answers)
    score = round(correct * 100 / total)
    attempt = QuizAttempt(
        user_id=access.user.id, workspace_id=access.workspace.id, request_id=request_id,
        quiz_id=quiz_id, topic_id=topic_id, curriculum_version=CURRICULUM_VERSION,
        score=score, total_questions=total, correct_answers=correct,
    )
    db.add(attempt)
    _activity(db, access, "quiz_scored", topic_id, score)
    record_audit_event(db, event_type="learning.quiz.attempted", actor_user_id=access.user.id, workspace_id=access.workspace.id, target_type="quiz", target_id=quiz_id)
    _award(db, access, ACHIEVEMENT_IDS["first_quiz"])
    if score == 100:
        _award(db, access, ACHIEVEMENT_IDS["perfect_quiz"])
    db.commit()
    return attempt


def quiz_history(db: Session, access: WorkspaceAccess, topic_id: str | None = None, limit: int = 50) -> list[QuizAttempt]:
    query = select(QuizAttempt).where(QuizAttempt.user_id == access.user.id, QuizAttempt.workspace_id == access.workspace.id)
    if topic_id:
        query = query.where(QuizAttempt.topic_id == topic_id)
    return db.scalars(query.order_by(QuizAttempt.attempted_at.desc(), QuizAttempt.id.desc()).limit(limit)).all()


def quiz_performance(db: Session, access: WorkspaceAccess) -> list[dict]:
    rows = quiz_history(db, access, limit=500)
    totals: dict[str, dict] = {}
    for item in rows:
        record = totals.setdefault(item.topic_id, {"topic_id": item.topic_id, "attempt_count": 0, "best_score": 0, "latest_score": item.score})
        record["attempt_count"] += 1
        record["best_score"] = max(record["best_score"], item.score)
    return list(totals.values())


def start_lab_attempt(db: Session, access: WorkspaceAccess, lab_id: str, client_attempt_id: UUID) -> LabAttempt:
    if lab_id not in SUPPORTED_LAB_IDS:
        raise LearningNotFound
    attempt = db.scalar(select(LabAttempt).where(
        LabAttempt.user_id == access.user.id, LabAttempt.workspace_id == access.workspace.id,
        LabAttempt.lab_id == lab_id, LabAttempt.client_attempt_id == client_attempt_id,
    ))
    if attempt:
        return attempt
    attempt = LabAttempt(user_id=access.user.id, workspace_id=access.workspace.id, lab_id=lab_id, client_attempt_id=client_attempt_id, challenge_total=len(LAB_CHALLENGE_ANSWERS[lab_id]))
    db.add(attempt)
    _activity(db, access, "lab_started", lab_id)
    db.commit()
    return attempt


def _synthetic_lab_fix_is_safe(lab_id: str) -> bool:
    # Mirrors the deterministic UI teaching model without executing SQL.
    if lab_id == "lab-sql-injection":
        payload = "student' OR '1'='1' --"
        vulnerable_model_accepts = payload == "student' OR '1'='1' --"
        parameterized_model_accepts = payload == "demo.student" and "synthetic-password" == "training-only"
        return vulnerable_model_accepts and not parameterized_model_accepts
    if lab_id == "lab-xss":
        payload = "<script>TRAINING_MARKER</script>"
        unsafe_sink_interprets_markup = payload.startswith("<")
        encoded_text = payload.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return unsafe_sink_interprets_markup and encoded_text != payload
    if lab_id == "lab-csrf":
        browser_attaches_cookie = True
        valid_session_token = False
        trusted_origin = False
        vulnerable_handler_accepts = browser_attaches_cookie
        secure_handler_accepts = trusted_origin and valid_session_token
        return vulnerable_handler_accepts and not secure_handler_accepts
    if lab_id == "lab-idor":
        authenticated = True
        owns_synthetic_note = False
        vulnerable_handler_returns_note = authenticated
        secure_handler_returns_note = authenticated and owns_synthetic_note
        return vulnerable_handler_returns_note and not secure_handler_returns_note
    return False


def update_lab_attempt(db: Session, access: WorkspaceAccess, lab_id: str, attempt_id: UUID, *, selected_options: list[int] | None, hinted_question_ids: list[int], verify_fix: bool) -> LabAttempt:
    if lab_id not in SUPPORTED_LAB_IDS:
        raise LearningNotFound
    attempt = db.scalar(select(LabAttempt).where(
        LabAttempt.id == attempt_id, LabAttempt.user_id == access.user.id,
        LabAttempt.workspace_id == access.workspace.id, LabAttempt.lab_id == lab_id,
    ))
    if attempt is None:
        raise LearningNotFound
    if attempt.fix_verified:
        # A completed synthetic lab record is immutable; retries are safe and
        # return the prior server-confirmed result without changing it.
        return attempt
    answers = LAB_CHALLENGE_ANSWERS[lab_id]
    if any(index not in range(len(answers)) for index in hinted_question_ids):
        raise InvalidLearningInput
    attempt.hints_used = max(attempt.hints_used, len(set(hinted_question_ids)))
    if selected_options is not None:
        if len(selected_options) != len(answers) or any(item not in range(3) for item in selected_options):
            raise InvalidLearningInput
        attempt.challenge_correct = sum(value == expected for value, expected in zip(selected_options, answers))
        attempt.challenge_total = len(answers)
        attempt.challenge_complete = attempt.challenge_correct == attempt.challenge_total
    if verify_fix:
        if not attempt.challenge_complete or attempt.challenge_correct != len(answers):
            raise LearningConflict
        if not _synthetic_lab_fix_is_safe(lab_id):
            raise LearningConflict
        if not attempt.fix_verified:
            attempt.fix_verified = True
            attempt.status = "completed"
            attempt.completed_at = utc_now()
            row = get_progress_row(db, access, create=True)
            completed = list(row.completed_lessons or [])
            if lab_id not in completed:
                completed.append(lab_id)
                row.completed_lessons = completed
                row.updated_at = utc_now()
            _activity(db, access, "lab_completed", lab_id)
            record_audit_event(db, event_type="learning.lab.verified", actor_user_id=access.user.id, workspace_id=access.workspace.id, target_type="lab", target_id=lab_id)
            _award(db, access, ACHIEVEMENT_IDS["first_lab"])
    db.commit()
    return attempt


def lab_history(db: Session, access: WorkspaceAccess, limit: int = 50) -> list[LabAttempt]:
    return db.scalars(select(LabAttempt).where(
        LabAttempt.user_id == access.user.id, LabAttempt.workspace_id == access.workspace.id,
    ).order_by(LabAttempt.started_at.desc(), LabAttempt.id.desc()).limit(limit)).all()


def achievements(db: Session, access: WorkspaceAccess) -> list[Achievement]:
    return _achievement_rows(db, access)


def import_legacy_progress(db: Session, access: WorkspaceAccess, *, source_id: UUID, completed_lessons: list[str], bookmarks: list[str], quiz_scores: dict[str, int], lab_state: dict, exercise_steps: dict[str, int], lesson_activity_at: dict[str, datetime]) -> dict:
    existing_import = db.scalar(select(LearningProgressImport).where(
        LearningProgressImport.user_id == access.user.id,
        LearningProgressImport.workspace_id == access.workspace.id,
        LearningProgressImport.source_id == source_id,
    ))
    if existing_import:
        return retrieve_progress(db, access)
    if any(item not in LESSON_IDS for item in completed_lessons):
        raise InvalidLearningInput
    if any(item not in LESSON_IDS and item not in MODULE_QUIZ_ANSWERS for item in bookmarks):
        raise InvalidLearningInput
    if any(key not in MODULE_QUIZ_ANSWERS and not (key.startswith("reflection:") and key.removeprefix("reflection:") in REFLECTION_LESSONS) for key in quiz_scores):
        raise InvalidLearningInput
    if any(value not in (0, 100) for value in quiz_scores.values()):
        raise InvalidLearningInput
    if any(key not in SUPPORTED_LAB_IDS for key in lab_state):
        raise InvalidLearningInput
    if any(key not in EXERCISE_STEP_COUNTS or value < 0 or value > EXERCISE_STEP_COUNTS[key] for key, value in exercise_steps.items()):
        raise InvalidLearningInput
    if any(key not in LESSON_IDS for key in lesson_activity_at):
        raise InvalidLearningInput
    row = get_progress_row(db, access, create=True)
    legacy_completed = sorted(set(row.legacy_completed_lessons or []).union(completed_lessons))
    row.legacy_completed_lessons = legacy_completed
    row.bookmarks = sorted(set(row.bookmarks or []).union(bookmarks))
    saved_scores = dict(row.legacy_quiz_scores or {})
    for key, score in quiz_scores.items():
        saved_scores.setdefault(key, score)
    row.legacy_quiz_scores = saved_scores
    saved_lab = dict(row.legacy_lab_state or {})
    for key, value in lab_state.items():
        saved_lab.setdefault(key, value.model_dump() if hasattr(value, "model_dump") else value)
    row.legacy_lab_state = saved_lab
    saved_steps = dict(row.exercise_steps or {})
    for key, value in exercise_steps.items():
        saved_steps[key] = max(saved_steps.get(key, 0), value)
    row.exercise_steps = saved_steps
    timestamps = dict(row.lesson_activity_at or {})
    for lesson_id, timestamp in lesson_activity_at.items():
        old_timestamp = timestamps.get(lesson_id)
        if old_timestamp is None or _aware(timestamp) > _aware(datetime.fromisoformat(old_timestamp)):
            timestamps[lesson_id] = timestamp.isoformat()
    row.lesson_activity_at = timestamps
    if row.last_lesson_id is None and completed_lessons:
        row.last_lesson_id = completed_lessons[-1]
    row.legacy_import_sources = list(set(row.legacy_import_sources or []).union([str(source_id)]))
    row.updated_at = utc_now()
    db.add(LearningProgressImport(user_id=access.user.id, workspace_id=access.workspace.id, source_id=source_id))
    _activity(db, access, "legacy_imported", None)
    record_audit_event(db, event_type="learning.progress.imported", actor_user_id=access.user.id, workspace_id=access.workspace.id, target_type="learning_progress", target_id=row.id)
    db.commit()
    return retrieve_progress(db, access)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
