from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.auth import require_authenticated_csrf, require_workspace_role
from app.db.session import get_db
from app.models.identity import User, WorkspaceMembership
from app.schemas.workspace import (
    MembershipCreate,
    MembershipRoleUpdate,
    WorkspaceMemberResponse,
    WorkspaceUpdate,
)
from app.services.authorization import WorkspaceAccess
from app.services.workspaces import (
    LastWorkspaceOwnerRequired,
    WorkspaceMembershipConflict,
    WorkspaceTargetNotFound,
    add_existing_member,
    change_member_role,
    remove_member,
    rename_workspace,
)

router = APIRouter(prefix="/workspaces/current", tags=["workspaces"])


def _member_response(db: Session, membership: WorkspaceMembership) -> WorkspaceMemberResponse:
    user = db.get(User, membership.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Workspace member not found.")
    return WorkspaceMemberResponse(
        user_id=user.id,
        email=user.email,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.get("/members", response_model=list[WorkspaceMemberResponse])
def list_members(
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> list[WorkspaceMemberResponse]:
    memberships = db.scalars(
        select(WorkspaceMembership)
        .where(WorkspaceMembership.workspace_id == access.workspace.id)
        .order_by(WorkspaceMembership.created_at, WorkspaceMembership.user_id)
    ).all()
    return [_member_response(db, membership) for membership in memberships]


@router.patch(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf)],
)
def update_workspace(
    payload: WorkspaceUpdate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> Response:
    try:
        rename_workspace(db, access, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid workspace name.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/members",
    response_model=WorkspaceMemberResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf)],
)
def create_membership(
    payload: MembershipCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> WorkspaceMemberResponse:
    try:
        membership = add_existing_member(
            db, access, user_id=payload.user_id, role=payload.role
        )
    except WorkspaceTargetNotFound as exc:
        raise HTTPException(status_code=404, detail="User not found.") from exc
    except WorkspaceMembershipConflict as exc:
        raise HTTPException(status_code=409, detail="Membership already exists.") from exc
    return _member_response(db, membership)


@router.patch(
    "/members/{user_id}",
    response_model=WorkspaceMemberResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
def update_membership(
    user_id: UUID,
    payload: MembershipRoleUpdate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> WorkspaceMemberResponse:
    try:
        membership = change_member_role(db, access, user_id=user_id, role=payload.role)
    except WorkspaceTargetNotFound as exc:
        raise HTTPException(status_code=404, detail="Workspace member not found.") from exc
    except LastWorkspaceOwnerRequired as exc:
        raise HTTPException(status_code=409, detail="Workspace must retain at least one owner.") from exc
    return _member_response(db, membership)


@router.delete(
    "/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf)],
)
def delete_membership(
    user_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> Response:
    try:
        remove_member(db, access, user_id=user_id)
    except WorkspaceTargetNotFound as exc:
        raise HTTPException(status_code=404, detail="Workspace member not found.") from exc
    except LastWorkspaceOwnerRequired as exc:
        raise HTTPException(status_code=409, detail="Workspace must retain at least one owner.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
