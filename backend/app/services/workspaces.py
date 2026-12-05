"""Owner-only workspace administration over existing identities."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.identity import User, WorkspaceMembership, WorkspaceRole
from app.services.audit import record_audit_event
from app.services.authorization import WorkspaceAccess, WorkspaceRoleDenied


class WorkspaceTargetNotFound(Exception):
    pass


class WorkspaceMembershipConflict(Exception):
    pass


class LastWorkspaceOwnerRequired(Exception):
    pass


def _require_owner(access: WorkspaceAccess) -> None:
    if access.role != WorkspaceRole.OWNER.value:
        raise WorkspaceRoleDenied


def rename_workspace(db: Session, access: WorkspaceAccess, name: str) -> None:
    _require_owner(access)
    clean_name = name.strip()
    if not clean_name or len(clean_name) > 120:
        raise ValueError("Workspace name must contain 1 to 120 characters.")
    if access.workspace.name == clean_name:
        return
    access.workspace.name = clean_name
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="workspace.settings.updated",
        target_type="workspace",
        target_id=access.workspace.id,
    )
    db.commit()


def add_existing_member(
    db: Session,
    access: WorkspaceAccess,
    *,
    user_id: UUID,
    role: str,
) -> WorkspaceMembership:
    _require_owner(access)
    if role not in {WorkspaceRole.OWNER.value, WorkspaceRole.MEMBER.value}:
        raise ValueError("Unknown workspace role.")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise WorkspaceTargetNotFound
    membership = WorkspaceMembership(
        user_id=user_id, workspace_id=access.workspace.id, role=role
    )
    db.add(membership)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise WorkspaceMembershipConflict from exc
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="workspace.membership.created",
        target_type="workspace_membership",
        target_id=membership.id,
    )
    db.commit()
    return membership


def _get_membership(db: Session, access: WorkspaceAccess, user_id: UUID) -> WorkspaceMembership:
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.workspace_id == access.workspace.id,
        )
    )
    if membership is None:
        raise WorkspaceTargetNotFound
    return membership


def _ensure_not_last_owner(db: Session, membership: WorkspaceMembership, new_role: str | None) -> None:
    if membership.role != WorkspaceRole.OWNER.value:
        return
    if new_role == WorkspaceRole.OWNER.value:
        return
    owner_count = db.scalar(
        select(func.count())
        .select_from(WorkspaceMembership)
        .where(
            WorkspaceMembership.workspace_id == membership.workspace_id,
            WorkspaceMembership.role == WorkspaceRole.OWNER.value,
        )
    )
    if owner_count is not None and owner_count <= 1:
        raise LastWorkspaceOwnerRequired


def change_member_role(
    db: Session, access: WorkspaceAccess, *, user_id: UUID, role: str
) -> WorkspaceMembership:
    _require_owner(access)
    if role not in {WorkspaceRole.OWNER.value, WorkspaceRole.MEMBER.value}:
        raise ValueError("Unknown workspace role.")
    membership = _get_membership(db, access, user_id)
    if membership.role == role:
        return membership
    _ensure_not_last_owner(db, membership, role)
    membership.role = role
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="workspace.membership.role_changed",
        target_type="workspace_membership",
        target_id=membership.id,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise LastWorkspaceOwnerRequired from exc
    return membership


def remove_member(db: Session, access: WorkspaceAccess, *, user_id: UUID) -> None:
    _require_owner(access)
    membership = _get_membership(db, access, user_id)
    _ensure_not_last_owner(db, membership, None)
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="workspace.membership.removed",
        target_type="workspace_membership",
        target_id=membership.id,
    )
    db.delete(membership)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise LastWorkspaceOwnerRequired from exc
