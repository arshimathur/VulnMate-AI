from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_workspace_access, require_authenticated_csrf
from app.db.session import get_db
from app.schemas.learning import (
    AchievementResponse, BookmarkUpdate, ExerciseProgressUpdate, LabAttemptCreate, LabAttemptResponse, LabAttemptUpdate,
    LabHistoryResponse, LearningActivityResponse, LearningProgressResponse, LegacyProgressImport,
    LessonAccessRequest, QuizAttemptCreate, QuizAttemptResponse, QuizHistoryResponse,
)
from app.services.authorization import WorkspaceAccess
from app.services.learning import (
    InvalidLearningInput, LearningConflict, LearningNotFound, achievements, complete_lesson,
    import_legacy_progress, lab_history, list_activity, quiz_history,
    quiz_performance, record_lesson_access, retrieve_progress, start_lab_attempt,
    submit_quiz, update_bookmarks, update_exercise_steps, update_lab_attempt,
)

router = APIRouter(prefix="/learning", tags=["learning"])


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail="Learning resource not found.")


def _invalid(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail="Learning data is invalid.")


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail="Learning state cannot be updated in its current state.")


@router.get("/progress", response_model=LearningProgressResponse)
def get_learning_progress(db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return retrieve_progress(db, access)


@router.put("/progress/bookmarks", response_model=LearningProgressResponse, dependencies=[Depends(require_authenticated_csrf)])
def set_bookmarks(payload: BookmarkUpdate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return update_bookmarks(db, access, payload.bookmarks)
    except InvalidLearningInput as exc:
        raise _invalid(exc)


@router.put("/progress/exercises/{exercise_id}", response_model=LearningProgressResponse, dependencies=[Depends(require_authenticated_csrf)])
def set_exercise_progress(exercise_id: str, payload: ExerciseProgressUpdate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return update_exercise_steps(db, access, exercise_id, payload.completed_steps)
    except InvalidLearningInput as exc:
        raise _invalid(exc)


@router.post("/progress/import-legacy", response_model=LearningProgressResponse, dependencies=[Depends(require_authenticated_csrf)])
def import_legacy(payload: LegacyProgressImport, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return import_legacy_progress(
            db, access, source_id=payload.source_id, completed_lessons=payload.completed_lessons,
            bookmarks=payload.bookmarks, quiz_scores=payload.quiz_scores, lab_state=payload.lab_state,
            exercise_steps=payload.exercise_steps,
            lesson_activity_at=payload.lesson_activity_at,
        )
    except InvalidLearningInput as exc:
        raise _invalid(exc)


@router.post("/lessons/{lesson_id}/access", response_model=LearningProgressResponse, dependencies=[Depends(require_authenticated_csrf)])
def access_lesson(lesson_id: str, payload: LessonAccessRequest, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return record_lesson_access(db, access, lesson_id, payload.event_id)
    except LearningNotFound as exc:
        raise _not_found(exc)
    except LearningConflict as exc:
        raise _conflict(exc)


@router.post("/lessons/{lesson_id}/complete", response_model=LearningProgressResponse, dependencies=[Depends(require_authenticated_csrf)])
def complete_lesson_route(lesson_id: str, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return complete_lesson(db, access, lesson_id)
    except LearningNotFound as exc:
        raise _not_found(exc)
    except LearningConflict as exc:
        raise _conflict(exc)


@router.post("/quizzes/{quiz_id}/attempts", response_model=QuizAttemptResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_authenticated_csrf)])
def create_quiz_attempt(quiz_id: str, payload: QuizAttemptCreate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return submit_quiz(db, access, quiz_id, payload.request_id, payload.selected_options)
    except LearningNotFound as exc:
        raise _not_found(exc)
    except InvalidLearningInput as exc:
        raise _invalid(exc)
    except LearningConflict as exc:
        raise _conflict(exc)


@router.get("/quizzes/history", response_model=QuizHistoryResponse)
def get_quiz_history(topic_id: str | None = Query(default=None, max_length=100), limit: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return {"items": quiz_history(db, access, topic_id=topic_id, limit=limit), "performance": quiz_performance(db, access)}


@router.get("/quizzes/performance", response_model=list[dict])
def get_quiz_performance(db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return quiz_performance(db, access)


@router.get("/quizzes/attempts/{request_id}", response_model=QuizAttemptResponse)
def get_quiz_attempt(request_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    from sqlalchemy import select
    from app.models.learning import QuizAttempt
    attempt = db.scalar(select(QuizAttempt).where(
        QuizAttempt.request_id == request_id,
        QuizAttempt.user_id == access.user.id,
        QuizAttempt.workspace_id == access.workspace.id,
    ))
    if attempt is None:
        raise HTTPException(status_code=404, detail="Learning resource not found.")
    return attempt


@router.post("/labs/{lab_id}/attempts", response_model=LabAttemptResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_authenticated_csrf)])
def create_lab_attempt(lab_id: str, payload: LabAttemptCreate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return start_lab_attempt(db, access, lab_id, payload.client_attempt_id)
    except LearningNotFound as exc:
        raise _not_found(exc)


@router.patch("/labs/{lab_id}/attempts/{attempt_id}", response_model=LabAttemptResponse, dependencies=[Depends(require_authenticated_csrf)])
def update_lab(lab_id: str, attempt_id: UUID, payload: LabAttemptUpdate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return update_lab_attempt(
            db, access, lab_id, attempt_id, selected_options=payload.selected_options,
            hinted_question_ids=payload.hinted_question_ids, verify_fix=payload.verify_fix,
        )
    except LearningNotFound as exc:
        raise _not_found(exc)
    except InvalidLearningInput as exc:
        raise _invalid(exc)
    except LearningConflict as exc:
        raise _conflict(exc)


@router.get("/labs/history", response_model=LabHistoryResponse)
def get_lab_history(limit: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return {"items": lab_history(db, access, limit=limit)}


@router.get("/activity", response_model=list[LearningActivityResponse])
def get_learning_activity(limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return list_activity(db, access, limit=limit)


@router.get("/achievements", response_model=list[AchievementResponse])
def get_achievements(db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    return achievements(db, access)
