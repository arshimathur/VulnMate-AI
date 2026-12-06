from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    get_current_workspace_access,
    require_authenticated_csrf,
)
from app.db.session import get_db
from app.models.assets import AssetScope, AuthorizationEvidence
from app.schemas.scopes import (
    EvidenceCreate,
    EvidenceResponse,
    ScopeActivationRequest,
    ScopeCreate,
    ScopeListResponse,
    ScopeMetadataUpdate,
    ScopeResponse,
    ScopeRuleCreate,
    ScopeRuleResponse,
    ScopeRuleUpdate,
    ScopeStatusValue,
)
from app.services.authorization import WorkspaceAccess, WorkspaceRoleDenied, require_role
from app.services.scopes import (
    EvidenceNotFound,
    ScopeConflict,
    ScopeAssetArchived,
    ScopeNotFound,
    ScopeValidationError,
    activate_scope,
    add_scope_evidence,
    add_scope_rule,
    create_scope,
    delete_scope_evidence,
    delete_scope_rule,
    get_scope_evidence,
    get_workspace_scope,
    list_workspace_scopes,
    revoke_scope,
    update_scope_metadata,
    update_scope_rule,
)
from app.services.assessments import AssessmentNotFound, list_eligible_assessment_scopes

router = APIRouter(prefix="/scopes", tags=["scopes"])


@router.post(
    "",
    response_model=ScopeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf)],
)
def create_scope_route(
    payload: ScopeCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    _require_owner(access)
    try:
        return _scope_response(
            create_scope(db, access, asset_id=payload.asset_id, expires_at=payload.expires_at)
        )
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope or linked asset not found.") from exc
    except ScopeAssetArchived as exc:
        raise HTTPException(status_code=409, detail="Archived assets cannot be linked to a scope.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Scope cannot be created from the requested asset.") from exc


@router.get("", response_model=ScopeListResponse)
def list_scopes_route(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: ScopeStatusValue | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeListResponse:
    scopes, total = list_workspace_scopes(
        db,
        access,
        limit=limit,
        offset=offset,
        status_filter=status_filter.value if status_filter else None,
    )
    return ScopeListResponse(
        items=[_scope_response(scope) for scope in scopes], total=total, limit=limit, offset=offset
    )


@router.get("/eligible-for-asset", response_model=list[ScopeResponse])
def list_eligible_scopes_route(
    asset_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> list[ScopeResponse]:
    try:
        scopes = list_eligible_assessment_scopes(db, access, asset_id)
    except AssessmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc
    return [_scope_response(scope) for scope in scopes]


@router.get("/{scope_id}", response_model=ScopeResponse)
def get_scope_route(
    scope_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    try:
        return _scope_response(get_workspace_scope(db, access, scope_id))
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc


@router.patch(
    "/{scope_id}",
    response_model=ScopeResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def update_scope_route(
    scope_id: UUID,
    payload: ScopeMetadataUpdate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide draft scope metadata to update.")
    try:
        return _scope_response(update_scope_metadata(db, access, scope_id, changes))
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope or linked asset not found.") from exc
    except ScopeAssetArchived as exc:
        raise HTTPException(status_code=409, detail="Linked asset must be active.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Only draft scopes can be modified.") from exc


@router.post(
    "/{scope_id}/rules",
    response_model=ScopeResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def add_scope_rule_route(
    scope_id: UUID,
    payload: ScopeRuleCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    try:
        scope = add_scope_rule(
            db,
            access,
            scope_id,
            rule_type=payload.rule_type.value,
            effect=payload.effect.value,
            value=payload.value,
        )
        return _scope_response(scope)
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Rule cannot be changed in the current scope state.") from exc
    except ScopeValidationError as exc:
        raise HTTPException(status_code=422, detail="Scope rule is invalid.") from exc


@router.patch(
    "/{scope_id}/rules/{rule_id}",
    response_model=ScopeResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def update_scope_rule_route(
    scope_id: UUID,
    rule_id: UUID,
    payload: ScopeRuleUpdate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    raw_changes = payload.model_dump(exclude_unset=True)
    if not raw_changes or any(value is None for value in raw_changes.values()):
        raise HTTPException(status_code=422, detail="Provide valid rule fields to update.")
    changes = {
        key: value.value if hasattr(value, "value") else value
        for key, value in raw_changes.items()
    }
    try:
        return _scope_response(update_scope_rule(db, access, scope_id, rule_id, changes))
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope rule not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Rule cannot be changed in the current scope state.") from exc
    except ScopeValidationError as exc:
        raise HTTPException(status_code=422, detail="Scope rule is invalid.") from exc


@router.delete(
    "/{scope_id}/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf)],
)
def delete_scope_rule_route(
    scope_id: UUID,
    rule_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> Response:
    try:
        delete_scope_rule(db, access, scope_id, rule_id)
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope rule not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Only draft scope rules can be deleted.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{scope_id}/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf)],
)
def add_scope_evidence_route(
    scope_id: UUID,
    payload: EvidenceCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> EvidenceResponse:
    try:
        evidence = add_scope_evidence(
            db,
            access,
            scope_id,
            evidence_type=payload.evidence_type.value,
            reference_code=payload.reference_code,
            valid_from=payload.valid_from,
            expires_at=payload.expires_at,
        )
        return _evidence_response(evidence)
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Evidence cannot be changed in the current scope state.") from exc
    except ScopeValidationError as exc:
        raise HTTPException(status_code=422, detail="Evidence metadata is invalid.") from exc


@router.get("/{scope_id}/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_scope_evidence_route(
    scope_id: UUID,
    evidence_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> EvidenceResponse:
    try:
        return _evidence_response(get_scope_evidence(db, access, scope_id, evidence_id))
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc
    except EvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail="Evidence not found.") from exc


@router.delete(
    "/{scope_id}/evidence/{evidence_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf)],
)
def delete_scope_evidence_route(
    scope_id: UUID,
    evidence_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> Response:
    try:
        delete_scope_evidence(db, access, scope_id, evidence_id)
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc
    except EvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail="Evidence not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Evidence can only be removed from a draft scope.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{scope_id}/activate",
    response_model=ScopeResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def activate_scope_route(
    scope_id: UUID,
    payload: ScopeActivationRequest,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    try:
        return _scope_response(
            activate_scope(
                db,
                access,
                scope_id,
                acknowledge_private_networks=payload.acknowledge_private_networks,
            )
        )
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope or linked asset not found.") from exc
    except ScopeAssetArchived as exc:
        raise HTTPException(status_code=409, detail="Linked asset must be active.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Only a draft scope can be activated.") from exc
    except ScopeValidationError as exc:
        raise HTTPException(status_code=422, detail="Scope does not meet activation requirements.") from exc


@router.post(
    "/{scope_id}/revoke",
    response_model=ScopeResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def revoke_scope_route(
    scope_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ScopeResponse:
    try:
        return _scope_response(revoke_scope(db, access, scope_id))
    except ScopeNotFound as exc:
        raise HTTPException(status_code=404, detail="Scope not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    except ScopeConflict as exc:
        raise HTTPException(status_code=409, detail="Only an active scope can be revoked.") from exc


def _require_owner(access: WorkspaceAccess) -> None:
    try:
        require_role(access, "owner")
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc


def _scope_response(scope: AssetScope) -> ScopeResponse:
    return ScopeResponse(
        id=scope.id,
        workspace_id=scope.workspace_id,
        asset_id=scope.asset_id,
        status=scope.status,
        effective_status=scope.effective_status(),
        expires_at=scope.expires_at,
        activated_at=scope.activated_at,
        revoked_at=scope.revoked_at,
        private_network_acknowledged_at=scope.private_network_acknowledged_at,
        private_network_acknowledged_by_user_id=scope.private_network_acknowledged_by_user_id,
        created_by_user_id=scope.created_by_user_id,
        created_at=scope.created_at,
        updated_at=scope.updated_at,
        rules=[
            ScopeRuleResponse(
                id=rule.id,
                rule_type=rule.rule_type,
                effect=rule.effect,
                canonical_value=rule.canonical_value,
                created_at=rule.created_at,
            )
            for rule in sorted(scope.rules, key=lambda item: (item.created_at, str(item.id)))
        ],
        evidence=[
            _evidence_response(item)
            for item in sorted(scope.evidence, key=lambda item: (item.created_at, str(item.id)))
        ],
    )


def _evidence_response(evidence: AuthorizationEvidence) -> EvidenceResponse:
    return EvidenceResponse(
        id=evidence.id,
        evidence_type=evidence.evidence_type,
        reference_code=evidence.reference_code,
        valid_from=evidence.valid_from,
        expires_at=evidence.expires_at,
        created_by_user_id=evidence.created_by_user_id,
        created_at=evidence.created_at,
    )

