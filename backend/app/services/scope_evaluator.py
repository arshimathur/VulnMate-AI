"""Pure, offline scope decision service for future assessment workers.

Callers provide already-loaded immutable values. This module performs no ORM
queries, DNS lookups, socket operations, or other network activity.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from app.assets.address_policy import (
    AddressPolicyError,
    scope_value_contains_private_address,
    validate_scope_ip_address,
    validate_scope_network,
)
from app.assets.canonicalization import CanonicalizationError, canonicalize_scope_rule


@dataclass(frozen=True)
class ScopeRuleInput:
    rule_type: str
    effect: str
    canonical_value: str


@dataclass(frozen=True)
class EvidenceInput:
    evidence_type: str
    reference_code: str
    valid_from: datetime | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class ScopeInput:
    status: str
    expires_at: datetime | None
    rules: tuple[ScopeRuleInput, ...]
    evidence: tuple[EvidenceInput, ...]
    private_network_acknowledged: bool = False


@dataclass(frozen=True)
class ScopeDecision:
    authorized: bool
    reason: str


_EVIDENCE_TYPES = {
    "contract_reference",
    "ticket_reference",
    "email_reference",
    "other_reference",
}


def evaluate_scope_target(
    scope: ScopeInput,
    *,
    target_type: str,
    target_value: str,
    now: datetime | None = None,
) -> ScopeDecision:
    """Decide whether an exact target is authorized by a valid active scope.

    Domain rules match only that exact domain. Web URL rules match only the
    exact normalized URL. IP rules match one address; CIDR rules may contain
    an IP or a narrower CIDR. Any matching exclusion denies the whole target.
    """
    current = _utc(now or datetime.now(timezone.utc))
    if scope.status != "active":
        return ScopeDecision(False, "scope_not_active")
    if scope.expires_at is None or _utc(scope.expires_at) <= current:
        return ScopeDecision(False, "scope_expired")
    evidence_ok, evidence_reason = _evidence_is_current(scope.evidence, current)
    if not evidence_ok:
        return ScopeDecision(False, evidence_reason)
    if not scope.rules or not any(rule.effect == "include" for rule in scope.rules):
        return ScopeDecision(False, "scope_has_no_inclusion")

    canonical_rules: list[ScopeRuleInput] = []
    private_rule_present = False
    try:
        for rule in scope.rules:
            if rule.effect not in {"include", "exclude"}:
                return ScopeDecision(False, "scope_rule_invalid")
            canonical = canonicalize_scope_rule(rule.rule_type, rule.canonical_value)
            if canonical != rule.canonical_value:
                return ScopeDecision(False, "scope_rule_not_canonical")
            if rule.rule_type in {"ip", "cidr"}:
                private_rule_present |= scope_value_contains_private_address(
                    canonical, network=rule.rule_type == "cidr"
                )
                if rule.rule_type == "ip":
                    validate_scope_ip_address(
                        canonical,
                        owner_acknowledged_private=scope.private_network_acknowledged,
                        authorization_evidence_present=True,
                    )
                else:
                    validate_scope_network(
                        canonical,
                        owner_acknowledged_private=scope.private_network_acknowledged,
                        authorization_evidence_present=True,
                    )
            elif rule.rule_type == "web_url":
                host = urlsplit(canonical).hostname
                if host is not None:
                    try:
                        ipaddress.ip_address(host)
                    except ValueError:
                        pass
                    else:
                        private_rule_present |= scope_value_contains_private_address(host)
                        validate_scope_ip_address(
                            host,
                            owner_acknowledged_private=scope.private_network_acknowledged,
                            authorization_evidence_present=True,
                        )
            canonical_rules.append(rule)
    except (CanonicalizationError, AddressPolicyError, ValueError):
        return ScopeDecision(False, "scope_rule_invalid")

    if private_rule_present and not scope.private_network_acknowledged:
        return ScopeDecision(False, "private_network_acknowledgement_required")

    try:
        canonical_target = canonicalize_scope_rule(target_type, target_value)
        if canonical_target != target_value:
            return ScopeDecision(False, "target_not_canonical")
        if target_type == "ip":
            validate_scope_ip_address(
                canonical_target,
                owner_acknowledged_private=scope.private_network_acknowledged,
                authorization_evidence_present=True,
            )
        elif target_type == "cidr":
            validate_scope_network(
                canonical_target,
                owner_acknowledged_private=scope.private_network_acknowledged,
                authorization_evidence_present=True,
            )
        elif target_type == "web_url":
            host = urlsplit(canonical_target).hostname
            if host is not None:
                try:
                    ipaddress.ip_address(host)
                except ValueError:
                    pass
                else:
                    validate_scope_ip_address(
                        host,
                        owner_acknowledged_private=scope.private_network_acknowledged,
                        authorization_evidence_present=True,
                    )
    except (CanonicalizationError, AddressPolicyError, ValueError):
        return ScopeDecision(False, "target_invalid")

    matched_include = False
    matched_exclude = False
    for rule in canonical_rules:
        if _rule_matches(rule, target_type, canonical_target):
            if rule.effect == "exclude":
                matched_exclude = True
            else:
                matched_include = True
    if matched_exclude:
        return ScopeDecision(False, "target_excluded")
    if not matched_include:
        return ScopeDecision(False, "target_not_included")
    return ScopeDecision(True, "target_in_scope")


def _evidence_is_current(
    evidence: tuple[EvidenceInput, ...], now: datetime
) -> tuple[bool, str]:
    if not evidence:
        return False, "scope_evidence_missing"
    for item in evidence:
        if item.evidence_type not in _EVIDENCE_TYPES or not item.reference_code.strip():
            return False, "scope_evidence_invalid"
        if item.valid_from is not None and _utc(item.valid_from) > now:
            return False, "scope_evidence_not_yet_valid"
        if item.expires_at is None:
            return False, "scope_evidence_expiry_missing"
        if _utc(item.expires_at) <= now:
            return False, "scope_evidence_expired"
    return True, "scope_evidence_current"


def _rule_matches(rule: ScopeRuleInput, target_type: str, target_value: str) -> bool:
    if rule.rule_type == "domain":
        return target_type == "domain" and rule.canonical_value == target_value
    if rule.rule_type == "web_url":
        return target_type == "web_url" and rule.canonical_value == target_value

    try:
        if rule.rule_type == "cidr":
            rule_network = ipaddress.ip_network(rule.canonical_value, strict=True)
        else:
            address = ipaddress.ip_address(rule.canonical_value)
            rule_network = ipaddress.ip_network(
                f"{address.compressed}/{32 if address.version == 4 else 128}", strict=True
            )
        if target_type == "ip":
            address = ipaddress.ip_address(target_value)
            return rule_network.version == address.version and address in rule_network
        if target_type == "cidr":
            target_network = ipaddress.ip_network(target_value, strict=True)
            if rule.rule_type == "ip":
                return rule.effect == "exclude" and address.version == target_network.version and address in target_network
            if rule.effect == "exclude":
                return rule_network.version == target_network.version and rule_network.overlaps(target_network)
            return rule_network.version == target_network.version and target_network.subnet_of(rule_network)
    except ValueError:
        return False
    return False


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

