"""Draft-only scope lifecycle operations with transactional audit records."""

from datetime import datetime, timezone
from uuid import UUID
from urllib.parse import urlsplit
import ipaddress

from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.assets.address_policy import (
    AddressPolicyError,
    scope_value_contains_private_address,
    validate_scope_ip_address,
    validate_scope_network,
)
from app.assets.canonicalization import CanonicalizationError, canonicalize_scope_rule
from app.models.assets import (
    Asset,
    AssetStatus,
    AssetScope,
    AuthorizationEvidence,
    EvidenceType,
    ScopeRule,
    ScopeRuleEffect,
    ScopeRuleType,
    ScopeStatus,
    utc_now,
)
from app.services.audit import record_audit_event
from app.services.authorization import WorkspaceAccess, require_role
from app.services.scope_evaluator import EvidenceInput, ScopeInput, ScopeRuleInput, evaluate_scope_target


class ScopeNotFound(Exception):
    pass


class ScopeConflict(Exception):
    pass


class ScopeValidationError(Exception):
    pass


class ScopeAssetArchived(Exception):
    pass


class EvidenceNotFound(Exception):
    pass


def get_workspace_scope(db: Session, access: WorkspaceAccess, scope_id: UUID) -> AssetScope:
    scope = db.scalar(
        select(AssetScope)
        .where(AssetScope.id == scope_id, AssetScope.workspace_id == access.workspace.id)
        .options(selectinload(AssetScope.rules), selectinload(AssetScope.evidence))
    )
    if scope is None:
        raise ScopeNotFound
    return scope


def list_workspace_scopes(
    db: Session,
    access: WorkspaceAccess,
    *,
    limit: int,
    offset: int,
    status_filter: str | None,
) -> tuple[list[AssetScope], int]:
    now = utc_now()
    predicates = [AssetScope.workspace_id == access.workspace.id]
    evidence_exists = exists(
        select(AuthorizationEvidence.id).where(AuthorizationEvidence.scope_id == AssetScope.id)
    )
    evidence_expired = exists(
        select(AuthorizationEvidence.id).where(
            AuthorizationEvidence.scope_id == AssetScope.id,
            or_(AuthorizationEvidence.expires_at.is_(None), AuthorizationEvidence.expires_at <= now),
        )
    )
    authorization_expired = or_(
        AssetScope.expires_at.is_(None),
        AssetScope.expires_at <= now,
        ~evidence_exists,
        evidence_expired,
    )
    if status_filter == "expired":
        predicates.extend([AssetScope.status == ScopeStatus.ACTIVE.value, authorization_expired])
    elif status_filter == ScopeStatus.ACTIVE.value:
        predicates.extend(
            [
                AssetScope.status == ScopeStatus.ACTIVE.value,
                AssetScope.expires_at > now,
                evidence_exists,
                ~evidence_expired,
            ]
        )
    elif status_filter is not None:
        predicates.append(AssetScope.status == status_filter)
    total = db.scalar(select(func.count()).select_from(AssetScope).where(*predicates)) or 0
    scopes = list(
        db.scalars(
            select(AssetScope)
            .where(*predicates)
            .options(selectinload(AssetScope.rules), selectinload(AssetScope.evidence))
            .order_by(AssetScope.created_at.desc(), AssetScope.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return scopes, total


def create_scope(
    db: Session, access: WorkspaceAccess, *, asset_id: UUID | None, expires_at: datetime | None
) -> AssetScope:
    _require_owner(access)
    if asset_id is not None:
        _validate_linked_asset(db, access, asset_id)
    scope = AssetScope(
        workspace_id=access.workspace.id,
        asset_id=asset_id,
        status=ScopeStatus.DRAFT.value,
        expires_at=_aware(expires_at),
        created_by_user_id=access.user.id,
    )
    try:
        db.add(scope)
        db.flush()
        _audit(db, access, "scope.created", "asset_scope", scope.id)
        db.commit()
        return get_workspace_scope(db, access, scope.id)
    except IntegrityError as exc:
        db.rollback()
        raise ScopeConflict from exc
    except Exception:
        db.rollback()
        raise


def update_scope_metadata(
    db: Session, access: WorkspaceAccess, scope_id: UUID, changes: dict[str, object]
) -> AssetScope:
    scope = get_workspace_scope(db, access, scope_id)
    _require_owner(access)
    _require_draft(scope)
    for name, value in changes.items():
        if name == "asset_id":
            if value is not None:
                _validate_linked_asset(db, access, value)
            scope.asset_id = value
        elif name == "expires_at":
            scope.expires_at = _aware(value)
        else:
            raise ValueError("Unsupported scope metadata field.")
    return _commit_scope_mutation(db, access, scope, "scope.updated", "asset_scope", scope.id)


def add_scope_rule(
    db: Session,
    access: WorkspaceAccess,
    scope_id: UUID,
    *,
    rule_type: str,
    effect: str,
    value: str,
) -> AssetScope:
    scope = _draft_for_owner(db, access, scope_id)
    canonical = _canonical_rule(rule_type, value)
    rule = ScopeRule(
        scope_id=scope.id, rule_type=rule_type, effect=effect, canonical_value=canonical
    )
    try:
        db.add(rule)
        db.flush()
        _audit(db, access, "scope.rule.added", "scope_rule", rule.id)
        db.commit()
        return get_workspace_scope(db, access, scope.id)
    except IntegrityError as exc:
        db.rollback()
        raise ScopeConflict from exc
    except Exception:
        db.rollback()
        raise


def update_scope_rule(
    db: Session,
    access: WorkspaceAccess,
    scope_id: UUID,
    rule_id: UUID,
    changes: dict[str, object],
) -> AssetScope:
    scope = _draft_for_owner(db, access, scope_id)
    rule = db.scalar(select(ScopeRule).where(ScopeRule.id == rule_id, ScopeRule.scope_id == scope.id))
    if rule is None:
        raise ScopeNotFound
    rule_type = str(changes.get("rule_type", rule.rule_type))
    effect = str(changes.get("effect", rule.effect))
    value = changes.get("value", rule.canonical_value)
    if rule_type not in {item.value for item in ScopeRuleType} or effect not in {
        item.value for item in ScopeRuleEffect
    } or not isinstance(value, str):
        raise ScopeValidationError
    canonical_value = _canonical_rule(rule_type, value)
    rule.rule_type = rule_type
    rule.effect = effect
    rule.canonical_value = canonical_value
    return _commit_scope_mutation(db, access, scope, "scope.rule.updated", "scope_rule", rule.id)


def delete_scope_rule(db: Session, access: WorkspaceAccess, scope_id: UUID, rule_id: UUID) -> AssetScope:
    scope = _draft_for_owner(db, access, scope_id)
    rule = db.scalar(select(ScopeRule).where(ScopeRule.id == rule_id, ScopeRule.scope_id == scope.id))
    if rule is None:
        raise ScopeNotFound
    rule_id_value = rule.id
    try:
        db.delete(rule)
        db.flush()
        _audit(db, access, "scope.rule.deleted", "scope_rule", rule_id_value)
        db.commit()
        return get_workspace_scope(db, access, scope.id)
    except Exception:
        db.rollback()
        raise


def add_scope_evidence(
    db: Session,
    access: WorkspaceAccess,
    scope_id: UUID,
    *,
    evidence_type: str,
    reference_code: str,
    valid_from: datetime | None,
    expires_at: datetime | None,
) -> AuthorizationEvidence:
    scope = _draft_for_owner(db, access, scope_id)
    clean_reference = reference_code.strip()
    if not clean_reference or evidence_type not in {item.value for item in EvidenceType}:
        raise ScopeValidationError
    starts = _aware(valid_from)
    expires = _aware(expires_at)
    if starts is not None and expires is not None and expires <= starts:
        raise ScopeValidationError
    evidence = AuthorizationEvidence(
        scope_id=scope.id,
        evidence_type=evidence_type,
        reference_code=clean_reference,
        valid_from=starts,
        expires_at=expires,
        created_by_user_id=access.user.id,
    )
    try:
        db.add(evidence)
        db.flush()
        _audit(db, access, "scope.evidence.added", "authorization_evidence", evidence.id)
        db.commit()
        db.refresh(evidence)
        return evidence
    except IntegrityError as exc:
        db.rollback()
        raise ScopeConflict from exc
    except Exception:
        db.rollback()
        raise


def get_scope_evidence(
    db: Session, access: WorkspaceAccess, scope_id: UUID, evidence_id: UUID
) -> AuthorizationEvidence:
    scope = get_workspace_scope(db, access, scope_id)
    evidence = db.scalar(
        select(AuthorizationEvidence).where(
            AuthorizationEvidence.id == evidence_id,
            AuthorizationEvidence.scope_id == scope.id,
        )
    )
    if evidence is None:
        raise EvidenceNotFound
    return evidence


def delete_scope_evidence(
    db: Session, access: WorkspaceAccess, scope_id: UUID, evidence_id: UUID
) -> AssetScope:
    scope = _draft_for_owner(db, access, scope_id)
    evidence = db.scalar(
        select(AuthorizationEvidence).where(
            AuthorizationEvidence.id == evidence_id,
            AuthorizationEvidence.scope_id == scope.id,
        )
    )
    if evidence is None:
        raise EvidenceNotFound
    evidence_id_value = evidence.id
    try:
        db.delete(evidence)
        db.flush()
        _audit(db, access, "scope.evidence.deleted", "authorization_evidence", evidence_id_value)
        db.commit()
        return get_workspace_scope(db, access, scope.id)
    except Exception:
        db.rollback()
        raise


def activate_scope(
    db: Session,
    access: WorkspaceAccess,
    scope_id: UUID,
    *,
    acknowledge_private_networks: bool,
) -> AssetScope:
    scope = _draft_for_owner(db, access, scope_id)
    now = utc_now()
    if scope.expires_at is None or _aware(scope.expires_at) <= now:
        raise ScopeValidationError
    if scope.asset_id is not None:
        _validate_linked_asset(db, access, scope.asset_id)
    if not scope.rules or not any(rule.effect == ScopeRuleEffect.INCLUDE.value for rule in scope.rules):
        raise ScopeValidationError
    if not scope.evidence or not _all_evidence_valid(scope.evidence, now):
        raise ScopeValidationError

    has_private_rule = False
    try:
        for rule in scope.rules:
            if rule.effect not in {item.value for item in ScopeRuleEffect}:
                raise ScopeValidationError
            if _canonical_rule(rule.rule_type, rule.canonical_value) != rule.canonical_value:
                raise ScopeValidationError
            if rule.rule_type == ScopeRuleType.IP.value:
                has_private_rule |= scope_value_contains_private_address(rule.canonical_value)
                validate_scope_ip_address(
                    rule.canonical_value,
                    owner_acknowledged_private=acknowledge_private_networks,
                    authorization_evidence_present=True,
                )
            elif rule.rule_type == ScopeRuleType.CIDR.value:
                has_private_rule |= scope_value_contains_private_address(rule.canonical_value, network=True)
                validate_scope_network(
                    rule.canonical_value,
                    owner_acknowledged_private=acknowledge_private_networks,
                    authorization_evidence_present=True,
                )
            elif rule.rule_type == ScopeRuleType.WEB_URL.value:
                host = urlsplit(rule.canonical_value).hostname
                if host:
                    try:
                        ipaddress.ip_address(host)
                    except ValueError:
                        pass
                    else:
                        has_private_rule |= scope_value_contains_private_address(host)
                        validate_scope_ip_address(
                            host,
                            owner_acknowledged_private=acknowledge_private_networks,
                            authorization_evidence_present=True,
                        )
    except (CanonicalizationError, AddressPolicyError, ValueError) as exc:
        raise ScopeValidationError from exc

    if has_private_rule and not acknowledge_private_networks:
        raise ScopeValidationError
    scope.status = ScopeStatus.ACTIVE.value
    scope.activated_at = now
    if has_private_rule:
        scope.private_network_acknowledged_at = now
        scope.private_network_acknowledged_by_user_id = access.user.id
    return _commit_scope_mutation(db, access, scope, "scope.activated", "asset_scope", scope.id)


def revoke_scope(db: Session, access: WorkspaceAccess, scope_id: UUID) -> AssetScope:
    scope = get_workspace_scope(db, access, scope_id)
    _require_owner(access)
    if scope.status != ScopeStatus.ACTIVE.value:
        raise ScopeConflict
    scope.status = ScopeStatus.REVOKED.value
    scope.revoked_at = utc_now()
    return _commit_scope_mutation(db, access, scope, "scope.revoked", "asset_scope", scope.id)


def evaluator_input(scope: AssetScope) -> ScopeInput:
    """Build a plain-data evaluator snapshot from already-loaded ORM records."""
    return ScopeInput(
        status=scope.status,
        expires_at=scope.expires_at,
        rules=tuple(
            ScopeRuleInput(
                rule_type=rule.rule_type,
                effect=rule.effect,
                canonical_value=rule.canonical_value,
            )
            for rule in scope.rules
        ),
        evidence=tuple(
            EvidenceInput(
                evidence_type=item.evidence_type,
                reference_code=item.reference_code,
                valid_from=item.valid_from,
                expires_at=item.expires_at,
            )
            for item in scope.evidence
        ),
        private_network_acknowledged=scope.private_network_acknowledged_at is not None
        and scope.private_network_acknowledged_by_user_id is not None,
    )


def _draft_for_owner(db: Session, access: WorkspaceAccess, scope_id: UUID) -> AssetScope:
    scope = get_workspace_scope(db, access, scope_id)
    _require_owner(access)
    _require_draft(scope)
    return scope


def _require_owner(access: WorkspaceAccess) -> None:
    require_role(access, "owner")


def _require_draft(scope: AssetScope) -> None:
    if scope.status != ScopeStatus.DRAFT.value:
        raise ScopeConflict


def _validate_linked_asset(db: Session, access: WorkspaceAccess, asset_id: UUID) -> Asset:
    asset = db.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.workspace_id == access.workspace.id)
    )
    if asset is None:
        raise ScopeNotFound
    if asset.status != AssetStatus.ACTIVE.value:
        raise ScopeAssetArchived
    return asset


def _canonical_rule(rule_type: str, value: str) -> str:
    try:
        return canonicalize_scope_rule(rule_type, value)
    except CanonicalizationError as exc:
        raise ScopeValidationError from exc


def _all_evidence_valid(
    evidence: list[AuthorizationEvidence], now: datetime
) -> bool:
    for item in evidence:
        if item.evidence_type not in {entry.value for entry in EvidenceType} or not item.reference_code.strip():
            return False
        if item.valid_from is not None and _aware(item.valid_from) > now:
            return False
        if item.expires_at is None or _aware(item.expires_at) <= now:
            return False
    return True


def _commit_scope_mutation(
    db: Session,
    access: WorkspaceAccess,
    scope: AssetScope,
    event_type: str,
    target_type: str,
    target_id: UUID,
) -> AssetScope:
    try:
        db.flush()
        _audit(db, access, event_type, target_type, target_id)
        db.commit()
        return get_workspace_scope(db, access, scope.id)
    except IntegrityError as exc:
        db.rollback()
        raise ScopeConflict from exc
    except Exception:
        db.rollback()
        raise


def _audit(
    db: Session, access: WorkspaceAccess, event_type: str, target_type: str, target_id: UUID
) -> None:
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
    )


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)

