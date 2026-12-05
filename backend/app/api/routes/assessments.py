from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.ai.base import ProviderError
from app.api.dependencies.auth import get_current_workspace_access, require_authenticated_csrf
from app.db.session import get_db
from app.schemas.assessment import (
    AssessmentCreate, AssessmentListResponse, AssessmentResponse, AuthorizationConfirmation,
    FindingAnalysisRequest, FindingAnalysisResponse, FindingCreate, FindingListResponse,
    FindingResponse, FindingUpdate,
)
from app.services.assessments import (
    AssessmentAuthorizationDenied, AssessmentConflict, AssessmentExecutionUnavailable,
    AssessmentNotFound, FindingConflict, FindingInputInvalid, FindingNotFound,
    analyze_finding, cancel_assessment, confirm_assessment_authorization, create_assessment,
    create_finding, get_assessment, get_finding, list_assessments, list_findings,
    request_finding_verification, start_assessment, update_finding,
)
from app.services.authorization import WorkspaceAccess, WorkspaceRoleDenied

router = APIRouter(tags=["assessments", "findings"])


@router.post("/assessments", response_model=AssessmentResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_authenticated_csrf)])
def create_assessment_route(payload: AssessmentCreate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return create_assessment(db, access, asset_id=payload.asset_id, scope_id=payload.scope_id, assessment_type=payload.assessment_type)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset or scope not found.") from exc
    except AssessmentAuthorizationDenied as exc:
        raise HTTPException(status_code=409, detail="The selected active scope does not authorize this exact asset target.") from exc


@router.get("/assessments", response_model=AssessmentListResponse)
def list_assessments_route(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), status_filter: str | None = Query(None, alias="status", pattern="^(draft|pending_authorization|queued|running|completed|failed|cancelled)$"), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    items, total = list_assessments(db, access, limit=limit, offset=offset, status=status_filter)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/assessments/{assessment_id}", response_model=AssessmentResponse)
def get_assessment_route(assessment_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return get_assessment(db, access, assessment_id)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assessment not found.") from exc


@router.post("/assessments/{assessment_id}/authorize", response_model=AssessmentResponse, dependencies=[Depends(require_authenticated_csrf)])
def authorize_assessment_route(assessment_id: UUID, payload: AuthorizationConfirmation, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return confirm_assessment_authorization(db, access, assessment_id, confirmed=payload.confirm_authorization)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assessment not found.") from exc
    except AssessmentAuthorizationDenied as exc:
        raise HTTPException(status_code=409, detail="The assessment is not authorized by the current active scope.") from exc
    except AssessmentConflict as exc:
        raise HTTPException(status_code=409, detail="Assessment authorization can no longer be changed.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace owner permission is required.") from exc


@router.post("/assessments/{assessment_id}/start", response_model=AssessmentResponse, dependencies=[Depends(require_authenticated_csrf)])
def start_assessment_route(assessment_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return start_assessment(db, access, assessment_id)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assessment not found.") from exc
    except AssessmentAuthorizationDenied as exc:
        raise HTTPException(status_code=409, detail="The assessment is no longer authorized by the current active scope.") from exc
    except AssessmentConflict as exc:
        raise HTTPException(status_code=409, detail="Assessment is not ready to start.") from exc
    except AssessmentExecutionUnavailable as exc:
        raise HTTPException(status_code=503, detail="Assessment execution is disabled until an isolated scanner and safe destination pinning are available. No target request was made.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace owner permission is required.") from exc


@router.post("/assessments/{assessment_id}/cancel", response_model=AssessmentResponse, dependencies=[Depends(require_authenticated_csrf)])
def cancel_assessment_route(assessment_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return cancel_assessment(db, access, assessment_id)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assessment not found.") from exc
    except AssessmentConflict as exc:
        raise HTTPException(status_code=409, detail="Assessment cannot be cancelled in its current state.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace owner permission is required.") from exc


@router.post("/findings", response_model=FindingResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_authenticated_csrf)])
def create_finding_route(payload: FindingCreate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return create_finding(db, access, payload.model_dump())
    except FindingNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset or assessment not found.") from exc
    except FindingInputInvalid as exc:
        raise HTTPException(status_code=422, detail="Finding data is invalid.") from exc


@router.get("/findings", response_model=FindingListResponse)
def list_findings_route(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), severity: str | None = Query(None, pattern="^(critical|high|medium|low|informational|unknown)$"), status_filter: str | None = Query(None, alias="status", pattern="^(open|confirmed|in_progress|fixed|accepted_risk|false_positive)$"), asset_id: UUID | None = None, search: str | None = Query(None, min_length=1, max_length=200), sort: str = Query("last_detected_at", pattern="^(severity|title|first_detected_at|last_detected_at|status)$"), db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    items, total, counts = list_findings(db, access, limit=limit, offset=offset, severity=severity, status=status_filter, asset_id=asset_id, search=search, sort=sort)
    return {"items": items, "total": total, "counts": counts, "limit": limit, "offset": offset}


@router.get("/findings/{finding_id}", response_model=FindingResponse)
def get_finding_route(finding_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return get_finding(db, access, finding_id)
    except FindingNotFound as exc:
        raise HTTPException(status_code=404, detail="Finding not found.") from exc


@router.patch("/findings/{finding_id}", response_model=FindingResponse, dependencies=[Depends(require_authenticated_csrf)])
def update_finding_route(finding_id: UUID, payload: FindingUpdate, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return update_finding(db, access, finding_id, status=payload.status, remediation_notes=payload.remediation_notes)
    except FindingNotFound as exc:
        raise HTTPException(status_code=404, detail="Finding not found.") from exc


@router.post("/findings/{finding_id}/request-verification", response_model=FindingResponse, dependencies=[Depends(require_authenticated_csrf)])
def request_finding_verification_route(finding_id: UUID, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return request_finding_verification(db, access, finding_id)
    except FindingNotFound as exc:
        raise HTTPException(status_code=404, detail="Finding not found.") from exc
    except FindingConflict as exc:
        raise HTTPException(status_code=409, detail="Only findings marked fixed can be submitted for verification.") from exc


@router.post("/findings/{finding_id}/analysis", response_model=FindingAnalysisResponse, dependencies=[Depends(require_authenticated_csrf)])
async def analyze_finding_route(finding_id: UUID, payload: FindingAnalysisRequest, db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)):
    try:
        return await analyze_finding(db, access, finding_id, mode=payload.mode, external_data_confirmed=payload.external_data_confirmed)
    except FindingNotFound as exc:
        raise HTTPException(status_code=404, detail="Finding not found.") from exc
    except ProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.error_code, "message": exc.public_message}) from exc
