"""Workspace and role authorization, independent of FastAPI request details."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.identity import User, Workspace, WorkspaceMembership, WorkspaceRole


class NoWorkspaceMembership(Exception):
    pass


class WorkspaceSelectionRequired(Exception):
    pass


class WorkspaceNotAccessible(Exception):
    pass


class WorkspaceRoleDenied(Exception):
    pass


@dataclass(frozen=True)
class WorkspaceAccess:
    user: User
    workspace: Workspace
    membership: WorkspaceMembership

    @property
    def role(self) -> str:
        return self.membership.role


def _validate_known_role(role: str) -> None:
    if role not in {WorkspaceRole.OWNER.value, WorkspaceRole.MEMBER.value}:
        raise WorkspaceRoleDenied


def resolve_workspace_access(
    db: Session,
    user: User,
    requested_workspace_id: UUID | None,
) -> WorkspaceAccess:
    """Resolve a selected workspace only through an existing user membership."""
    statement = (
        select(WorkspaceMembership, Workspace)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .where(WorkspaceMembership.user_id == user.id)
    )
    if requested_workspace_id is not None:
        statement = statement.where(Workspace.id == requested_workspace_id)
        row = db.execute(statement).first()
        if row is None:
            raise WorkspaceNotAccessible
        membership, workspace = row
    else:
        rows = db.execute(statement.order_by(WorkspaceMembership.created_at, Workspace.id)).all()
        if not rows:
            raise NoWorkspaceMembership
        if len(rows) > 1:
            raise WorkspaceSelectionRequired
        membership, workspace = rows[0]

    _validate_known_role(membership.role)
    return WorkspaceAccess(user=user, workspace=workspace, membership=membership)


def require_role(access: WorkspaceAccess, *allowed_roles: str) -> WorkspaceAccess:
    """Apply default-deny role checks to an already membership-validated context."""
    _validate_known_role(access.role)
    if access.role not in allowed_roles:
        raise WorkspaceRoleDenied
    return access
