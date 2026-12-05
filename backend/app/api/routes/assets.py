from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    get_current_workspace_access,
    require_authenticated_csrf,
)
from app.assets.canonicalization import CanonicalizationError
from app.db.session import get_db
from app.models.assets import Asset
from app.schemas.assets import (
    AssetCreate,
    AssetListResponse,
    AssetMetadataUpdate,
    AssetResponse,
    AssetScopeSummary,
    AssetStatusValue,
    AssetTypeValue,
)
from app.services.assets import (
    AssetArchiveBlocked,
    AssetConflict,
    AssetNotFound,
    archive_asset,
    create_asset,
    get_workspace_asset,
    list_asset_scopes,
    list_workspace_assets,
    update_asset_metadata,
)
from app.services.authorization import WorkspaceAccess, WorkspaceRoleDenied, require_role

router = APIRouter(prefix="/assets", tags=["assets"])


@router.post(
    "",
    response_model=AssetResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf)],
)
def create_asset_route(
    payload: AssetCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> AssetResponse:
    try:
        asset = create_asset(
            db,
            access,
            asset_type=payload.asset_type.value,
            value=payload.value,
            display_name=payload.display_name,
            description=payload.description,
        )
    except CanonicalizationError as exc:
        raise HTTPException(status_code=422, detail="Asset value is invalid for the selected type.") from exc
    except AssetConflict as exc:
        raise HTTPException(status_code=409, detail="An asset with this identity already exists in the workspace.") from exc
    return _asset_response(asset)


@router.get("", response_model=AssetListResponse)
def list_assets_route(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    asset_type: AssetTypeValue | None = Query(default=None),
    status_filter: AssetStatusValue | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, min_length=1, max_length=200),
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> AssetListResponse:
    items, total = list_workspace_assets(
        db,
        access,
        limit=limit,
        offset=offset,
        asset_type=asset_type.value if asset_type else None,
        status=status_filter.value if status_filter else None,
        search=search,
    )
    return AssetListResponse(
        items=[_asset_response(asset) for asset in items], total=total, limit=limit, offset=offset
    )


@router.get("/{asset_id}", response_model=AssetResponse)
def get_asset_route(
    asset_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> AssetResponse:
    try:
        return _asset_response(get_workspace_asset(db, access, asset_id))
    except AssetNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc


@router.patch(
    "/{asset_id}",
    response_model=AssetResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def update_asset_route(
    asset_id: UUID,
    payload: AssetMetadataUpdate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> AssetResponse:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide descriptive metadata to update.")
    try:
        return _asset_response(update_asset_metadata(db, access, asset_id, changes))
    except AssetNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc
    except AssetConflict as exc:
        raise HTTPException(status_code=409, detail="Archived assets cannot be modified.") from exc


@router.post(
    "/{asset_id}/archive",
    response_model=AssetResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def archive_asset_route(
    asset_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> AssetResponse:
    # Resolve the scoped resource first so cross-workspace IDs remain 404 even
    # when the caller is a member who lacks archive permission.
    try:
        get_workspace_asset(db, access, asset_id)
    except AssetNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc
    try:
        require_role(access, "owner")
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc
    try:
        return _asset_response(archive_asset(db, access, asset_id))
    except AssetNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc
    except AssetArchiveBlocked as exc:
        raise HTTPException(status_code=409, detail="Asset has an active, unexpired scope.") from exc


@router.get("/{asset_id}/scopes", response_model=list[AssetScopeSummary])
def list_asset_scopes_route(
    asset_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> list[AssetScopeSummary]:
    try:
        scopes = list_asset_scopes(db, access, asset_id)
    except AssetNotFound as exc:
        raise HTTPException(status_code=404, detail="Asset not found.") from exc
    return [
        AssetScopeSummary(
            id=scope.id,
            asset_id=scope.asset_id,
            status=scope.status,
            expires_at=scope.expires_at,
            effective_status=scope.effective_status(),
            created_at=scope.created_at,
            updated_at=scope.updated_at,
        )
        for scope in scopes
    ]


def _asset_response(asset: Asset) -> AssetResponse:
    return AssetResponse(
        id=asset.id,
        workspace_id=asset.workspace_id,
        asset_type=asset.asset_type,
        canonical_value=asset.canonical_value,
        display_value=asset.display_name or asset.canonical_value,
        display_name=asset.display_name,
        description=asset.description,
        status=asset.status,
        created_by_user_id=asset.created_by_user_id,
        created_at=asset.created_at,
        updated_at=asset.updated_at,
    )

