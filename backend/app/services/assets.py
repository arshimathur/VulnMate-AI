"""Workspace-scoped asset inventory operations and audit transactions."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.assets.address_policy import normalize_inventory_ip_address
from app.assets.canonicalization import (
    CanonicalizationError,
    canonicalize_domain,
    canonicalize_web_url,
)
from app.models.assets import Asset, AssetScope, AssetStatus, AssetType, ScopeStatus
from app.services.audit import record_audit_event
from app.services.authorization import WorkspaceAccess


class AssetNotFound(Exception):
    pass


class AssetConflict(Exception):
    pass


class AssetArchiveBlocked(Exception):
    pass


def canonical_asset_value(asset_type: str, value: str) -> str:
    """Use the shared canonicalization functions without network access."""
    try:
        if asset_type == AssetType.DOMAIN.value:
            return canonicalize_domain(value)
        if asset_type == AssetType.IP.value:
            # Inventory is not authorization: policy is applied when validating a
            # scope, not when recording an address that must remain unapproved.
            return normalize_inventory_ip_address(value)
        if asset_type == AssetType.WEB_APP.value:
            return canonicalize_web_url(value)
    except CanonicalizationError:
        raise
    raise CanonicalizationError("Unsupported asset type.")


def get_workspace_asset(db: Session, access: WorkspaceAccess, asset_id: UUID) -> Asset:
    asset = db.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.workspace_id == access.workspace.id)
    )
    if asset is None:
        raise AssetNotFound
    return asset


def create_asset(
    db: Session,
    access: WorkspaceAccess,
    *,
    asset_type: str,
    value: str,
    display_name: str | None,
    description: str | None,
) -> Asset:
    canonical_value = canonical_asset_value(asset_type, value)
    asset = Asset(
        workspace_id=access.workspace.id,
        asset_type=asset_type,
        canonical_value=canonical_value,
        display_name=_clean_metadata(display_name),
        description=_clean_metadata(description),
        created_by_user_id=access.user.id,
    )
    try:
        db.add(asset)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=access.user.id,
            workspace_id=access.workspace.id,
            event_type="asset.created",
            target_type="asset",
            target_id=asset.id,
        )
        db.commit()
        db.refresh(asset)
        return asset
    except IntegrityError as exc:
        db.rollback()
        raise AssetConflict from exc
    except Exception:
        db.rollback()
        raise


def update_asset_metadata(
    db: Session,
    access: WorkspaceAccess,
    asset_id: UUID,
    changes: dict[str, str | None],
) -> Asset:
    asset = get_workspace_asset(db, access, asset_id)
    if asset.status == AssetStatus.ARCHIVED.value:
        raise AssetConflict
    for name, value in changes.items():
        if name not in {"display_name", "description"}:
            raise ValueError("Only descriptive metadata can be changed.")
        setattr(asset, name, _clean_metadata(value))
    try:
        db.flush()
        record_audit_event(
            db,
            actor_user_id=access.user.id,
            workspace_id=access.workspace.id,
            event_type="asset.updated",
            target_type="asset",
            target_id=asset.id,
        )
        db.commit()
        db.refresh(asset)
        return asset
    except Exception:
        db.rollback()
        raise


def archive_asset(db: Session, access: WorkspaceAccess, asset_id: UUID) -> Asset:
    asset = get_workspace_asset(db, access, asset_id)
    if asset.status == AssetStatus.ARCHIVED.value:
        return asset
    related_scopes = db.scalars(
        select(AssetScope).where(
            AssetScope.workspace_id == access.workspace.id,
            AssetScope.asset_id == asset.id,
            AssetScope.status == ScopeStatus.ACTIVE.value,
        ).options(selectinload(AssetScope.evidence))
    ).all()
    if any(scope.effective_status() == ScopeStatus.ACTIVE.value for scope in related_scopes):
        raise AssetArchiveBlocked

    asset.status = AssetStatus.ARCHIVED.value
    try:
        db.flush()
        record_audit_event(
            db,
            actor_user_id=access.user.id,
            workspace_id=access.workspace.id,
            event_type="asset.archived",
            target_type="asset",
            target_id=asset.id,
        )
        db.commit()
        db.refresh(asset)
        return asset
    except IntegrityError as exc:
        db.rollback()
        # Includes the SQLite guard for a concurrently-created active scope.
        raise AssetArchiveBlocked from exc
    except Exception:
        db.rollback()
        raise


def list_workspace_assets(
    db: Session,
    access: WorkspaceAccess,
    *,
    limit: int,
    offset: int,
    asset_type: str | None,
    status: str | None,
    search: str | None,
) -> tuple[list[Asset], int]:
    predicates = [Asset.workspace_id == access.workspace.id]
    if asset_type is not None:
        predicates.append(Asset.asset_type == asset_type)
    if status is not None:
        predicates.append(Asset.status == status)
    query = (search or "").strip()
    if query:
        predicates.append(
            or_(
                Asset.canonical_value.contains(query, autoescape=True),
                Asset.display_name.contains(query, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(Asset).where(*predicates)) or 0
    items = list(
        db.scalars(
            select(Asset)
            .where(*predicates)
            .order_by(Asset.created_at.desc(), Asset.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def list_asset_scopes(db: Session, access: WorkspaceAccess, asset_id: UUID) -> list[AssetScope]:
    get_workspace_asset(db, access, asset_id)
    return list(
        db.scalars(
            select(AssetScope)
            .where(AssetScope.workspace_id == access.workspace.id, AssetScope.asset_id == asset_id)
            .options(selectinload(AssetScope.evidence))
            .order_by(AssetScope.created_at.desc(), AssetScope.id.asc())
        ).all()
    )


def _clean_metadata(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None

