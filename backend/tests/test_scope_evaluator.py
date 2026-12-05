from datetime import datetime, timedelta, timezone
import socket

import pytest

from app.services.scope_evaluator import (
    EvidenceInput,
    ScopeInput,
    ScopeRuleInput,
    evaluate_scope_target,
)


NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def _evidence(*, valid_from=None, expires_at=None):
    return EvidenceInput(
        evidence_type="contract_reference",
        reference_code="SYNTHETIC-APPROVAL-42",
        valid_from=valid_from,
        expires_at=expires_at,
    )


def _scope(rules, *, status="active", expiry=None, evidence=None, acknowledged=False):
    expiry = expiry if expiry is not None else NOW + timedelta(days=5)
    evidence = evidence if evidence is not None else (_evidence(expires_at=expiry + timedelta(days=1)),)
    return ScopeInput(
        status=status,
        expires_at=expiry,
        rules=tuple(rules),
        evidence=tuple(evidence),
        private_network_acknowledged=acknowledged,
    )


def _rule(rule_type, effect, value):
    return ScopeRuleInput(rule_type=rule_type, effect=effect, canonical_value=value)


def test_evaluator_requires_active_nonexpired_scope_and_current_evidence():
    include = [_rule("domain", "include", "example.com")]
    for status in ("draft", "revoked"):
        decision = evaluate_scope_target(_scope(include, status=status), target_type="domain", target_value="example.com", now=NOW)
        assert not decision.authorized
        assert decision.reason == "scope_not_active"

    expired_scope = _scope(include, expiry=NOW - timedelta(seconds=1))
    expired = evaluate_scope_target(expired_scope, target_type="domain", target_value="example.com", now=NOW)
    assert not expired.authorized
    assert expired.reason == "scope_expired"

    missing_evidence = _scope(include, evidence=())
    assert evaluate_scope_target(missing_evidence, target_type="domain", target_value="example.com", now=NOW).reason == "scope_evidence_missing"

    future_evidence = _scope(include, evidence=(_evidence(valid_from=NOW + timedelta(seconds=1)),))
    assert not evaluate_scope_target(future_evidence, target_type="domain", target_value="example.com", now=NOW).authorized

    missing_evidence_expiry = _scope(include, evidence=(_evidence(),))
    missing_expiry_decision = evaluate_scope_target(
        missing_evidence_expiry, target_type="domain", target_value="example.com", now=NOW
    )
    assert not missing_expiry_decision.authorized
    assert missing_expiry_decision.reason == "scope_evidence_expiry_missing"

    evidence_expiry = NOW + timedelta(days=1)
    earlier_evidence_expiry = _scope(
        include, evidence=(_evidence(expires_at=evidence_expiry),)
    )
    assert evaluate_scope_target(
        earlier_evidence_expiry, target_type="domain", target_value="example.com", now=NOW
    ).authorized
    expired_evidence_decision = evaluate_scope_target(
        earlier_evidence_expiry,
        target_type="domain",
        target_value="example.com",
        now=evidence_expiry,
    )
    assert not expired_evidence_decision.authorized
    assert expired_evidence_decision.reason == "scope_evidence_expired"


def test_exact_domain_matching_has_no_suffix_or_subdomain_expansion():
    scope = _scope([_rule("domain", "include", "example.com")])
    assert evaluate_scope_target(scope, target_type="domain", target_value="example.com", now=NOW).authorized
    for noncanonical in ("EXAMPLE.com", "example.com.", " example.com"):
        decision = evaluate_scope_target(
            scope, target_type="domain", target_value=noncanonical, now=NOW
        )
        assert not decision.authorized
        assert decision.reason == "target_not_canonical"
    assert not evaluate_scope_target(scope, target_type="domain", target_value="sub.example.com", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="domain", target_value="notexample.com", now=NOW).authorized


def test_exclusions_override_matching_inclusions():
    scope = _scope(
        [
            _rule("domain", "include", "example.com"),
            _rule("domain", "exclude", "example.com"),
        ]
    )
    decision = evaluate_scope_target(scope, target_type="domain", target_value="example.com", now=NOW)
    assert not decision.authorized
    assert decision.reason == "target_excluded"


def test_exact_url_matching_rejects_other_paths_schemes_and_ports():
    scope = _scope([_rule("web_url", "include", "https://example.com/app")])
    assert evaluate_scope_target(scope, target_type="web_url", target_value="https://example.com/app", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="web_url", target_value="https://example.com/app/child", now=NOW).authorized
    for target in (
        "https://EXAMPLE.com/app",
        "https://example.com:443/app",
        "http://example.com/app",
        "https://example.com:8443/app",
        "ftp://example.com/app",
        "https://example.com/app?x=1",
    ):
        decision = evaluate_scope_target(scope, target_type="web_url", target_value=target, now=NOW)
        assert not decision.authorized


def test_canonical_domain_url_ip_and_cidr_inputs_remain_authorized():
    examples = (
        (_scope([_rule("domain", "include", "example.com")]), "domain", "example.com"),
        (_scope([_rule("web_url", "include", "https://example.com/app")]), "web_url", "https://example.com/app"),
        (_scope([_rule("ip", "include", "8.8.8.8")]), "ip", "8.8.8.8"),
        (_scope([_rule("cidr", "include", "8.8.8.0/24")]), "cidr", "8.8.8.0/24"),
    )
    for scope, target_type, target_value in examples:
        assert evaluate_scope_target(
            scope, target_type=target_type, target_value=target_value, now=NOW
        ).authorized


def test_noncanonical_ip_and_cidr_inputs_fail_closed():
    ip_scope = _scope([_rule("ip", "include", "2001:4860::1")])
    ip_decision = evaluate_scope_target(
        ip_scope, target_type="ip", target_value="2001:4860:0:0:0:0:0:1", now=NOW
    )
    assert not ip_decision.authorized
    assert ip_decision.reason == "target_not_canonical"

    cidr_scope = _scope([_rule("cidr", "include", "8.8.8.0/24")])
    cidr_decision = evaluate_scope_target(
        cidr_scope, target_type="cidr", target_value="2001:4860:0:0::/120", now=NOW
    )
    assert not cidr_decision.authorized
    assert cidr_decision.reason == "target_not_canonical"


def test_ip_and_cidr_matching_and_exclusion_precedence():
    scope = _scope(
        [
            _rule("cidr", "include", "8.8.8.0/24"),
            _rule("ip", "exclude", "8.8.8.8"),
        ]
    )
    assert evaluate_scope_target(scope, target_type="ip", target_value="8.8.8.9", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="ip", target_value="8.8.8.8", now=NOW).authorized
    assert evaluate_scope_target(scope, target_type="cidr", target_value="8.8.8.128/25", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="cidr", target_value="8.8.8.0/23", now=NOW).authorized

    overlapping_exclusion = _scope(
        [
            _rule("cidr", "include", "8.8.8.0/24"),
            _rule("cidr", "exclude", "8.8.8.128/25"),
        ]
    )
    assert not evaluate_scope_target(
        overlapping_exclusion, target_type="cidr", target_value="8.8.8.0/24", now=NOW
    ).authorized


def test_ipv6_exact_and_cidr_scope_rules_are_supported():
    scope = _scope([_rule("cidr", "include", "2001:4860::8800/120")])
    assert evaluate_scope_target(scope, target_type="ip", target_value="2001:4860::8888", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="cidr", target_value="2001:4860:0:1::/120", now=NOW).authorized
    assert not evaluate_scope_target(scope, target_type="ip", target_value="2001:4861::1", now=NOW).authorized


def test_private_requires_ack_and_evidence_while_prohibited_ranges_fail_closed():
    private_scope = _scope([_rule("ip", "include", "192.168.1.10")])
    assert not evaluate_scope_target(private_scope, target_type="ip", target_value="192.168.1.10", now=NOW).authorized
    acknowledged = _scope([_rule("ip", "include", "192.168.1.10")], acknowledged=True)
    assert evaluate_scope_target(acknowledged, target_type="ip", target_value="192.168.1.10", now=NOW).authorized

    for prohibited in ("127.0.0.1", "169.254.1.1", "0.0.0.0", "224.0.0.1", "192.0.2.4", "2001:db8::1"):
        prohibited_scope = _scope([_rule("ip", "include", prohibited)], acknowledged=True)
        assert not evaluate_scope_target(
            prohibited_scope, target_type="ip", target_value=prohibited, now=NOW
        ).authorized


def test_cidr_limits_are_checked_by_the_evaluator():
    over_limit = _scope([_rule("cidr", "include", "10.0.0.0/23")], acknowledged=True)
    assert not evaluate_scope_target(over_limit, target_type="ip", target_value="10.0.0.1", now=NOW).authorized


def test_invalid_scope_rules_and_ambiguous_targets_are_denied():
    bad_rule = _scope([_rule("domain", "include", "*.example.com")])
    assert not evaluate_scope_target(bad_rule, target_type="domain", target_value="example.com", now=NOW).authorized
    good_scope = _scope([_rule("domain", "include", "example.com")])
    for target_type, target in (("domain", "bad..example"), ("ip", "8.8.8.8/24"), ("web_url", "https://user@example.com/")):
        assert not evaluate_scope_target(good_scope, target_type=target_type, target_value=target, now=NOW).authorized


def test_evaluator_does_not_resolve_dns_or_use_network(monkeypatch):
    def unexpected_network(*_args, **_kwargs):
        raise AssertionError("scope evaluation must remain offline")

    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)
    scope = _scope([_rule("domain", "include", "example.com")])
    assert evaluate_scope_target(scope, target_type="domain", target_value="example.com", now=NOW).authorized

