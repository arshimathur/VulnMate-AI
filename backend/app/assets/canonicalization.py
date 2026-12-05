"""Deterministic canonical forms for asset and scope-rule identifiers."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit


_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_CONTROL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")


class CanonicalizationError(ValueError):
    """Input cannot be represented as a supported canonical asset value."""


def canonicalize_domain(value: str) -> str:
    """Return a lowercase IDNA ASCII domain; wildcards and IP literals fail."""
    if not isinstance(value, str):
        raise CanonicalizationError("Domain must be text.")
    candidate = value.strip()
    if not candidate or "*" in candidate or "://" in candidate or _CONTROL_OR_SPACE.search(candidate):
        raise CanonicalizationError("Enter an exact domain without a wildcard.")
    candidate = candidate[:-1] if candidate.endswith(".") else candidate
    if not candidate or len(candidate) > 253:
        raise CanonicalizationError("Domain length is invalid.")
    try:
        ascii_domain = candidate.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise CanonicalizationError("Domain is not valid IDNA text.") from exc
    labels = ascii_domain.split(".")
    if len(ascii_domain) > 253 or len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels):
        raise CanonicalizationError("Enter a fully qualified exact domain.")
    try:
        ipaddress.ip_address(ascii_domain)
    except ValueError:
        return ascii_domain
    raise CanonicalizationError("Use the IP address asset type for IP literals.")


def canonicalize_ip_address(value: str) -> str:
    """Return a compressed IPv4 or IPv6 literal without applying scope policy."""
    if not isinstance(value, str):
        raise CanonicalizationError("IP address must be text.")
    candidate = value.strip()
    if not candidate or _CONTROL_OR_SPACE.search(candidate) or "%" in candidate:
        raise CanonicalizationError("Enter a valid IP address without a zone identifier.")
    try:
        return ipaddress.ip_address(candidate).compressed
    except ValueError as exc:
        raise CanonicalizationError("Enter a valid IPv4 or IPv6 address.") from exc


def canonicalize_ip_network(value: str) -> str:
    """Return a strict CIDR network; host bits are rejected instead of masked."""
    if not isinstance(value, str):
        raise CanonicalizationError("IP range must be text.")
    candidate = value.strip()
    if not candidate or _CONTROL_OR_SPACE.search(candidate) or "%" in candidate:
        raise CanonicalizationError("Enter a valid IP range.")
    try:
        return ipaddress.ip_network(candidate, strict=True).with_prefixlen
    except ValueError as exc:
        raise CanonicalizationError("Enter a network address with a valid prefix.") from exc


def canonicalize_web_url(value: str) -> str:
    """Normalize an exact HTTP(S) URL; query, fragment, wildcard and custom ports fail."""
    if not isinstance(value, str):
        raise CanonicalizationError("Web application URL must be text.")
    candidate = value.strip()
    if not candidate or _CONTROL_OR_SPACE.search(candidate) or "*" in candidate or "\\" in candidate:
        raise CanonicalizationError("Enter an exact HTTP or HTTPS URL.")
    if "?" in candidate or "#" in candidate:
        raise CanonicalizationError("Queries and fragments are not supported in scope URLs.")
    try:
        parsed = urlsplit(candidate)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} or not parsed.netloc or parsed.username is not None or parsed.password is not None:
            raise CanonicalizationError("Only exact HTTP and HTTPS URLs without user information are supported.")
        hostname = parsed.hostname
        if not hostname or "%" in hostname:
            raise CanonicalizationError("URL must include a host.")
        if parsed.netloc.endswith(":"):
            raise CanonicalizationError("An explicit port must be valid.")
        try:
            host = ipaddress.ip_address(hostname).compressed
            host_for_url = f"[{host}]" if ":" in host else host
        except ValueError:
            host = canonicalize_domain(hostname)
            host_for_url = host
        port = parsed.port
        allowed_port = 80 if scheme == "http" else 443
        if port is not None and port != allowed_port:
            raise CanonicalizationError("Only HTTP port 80 and HTTPS port 443 are supported.")
        path = parsed.path or "/"
        if not path.startswith("/"):
            raise CanonicalizationError("URL path is invalid.")
        # Explicit default ports have one canonical representation: omitted.
        netloc = host_for_url
        return urlunsplit((scheme, netloc, path, "", ""))
    except ValueError as exc:
        raise CanonicalizationError("URL host or port is invalid.") from exc


def canonicalize_scope_rule(rule_type: str, value: str) -> str:
    """Canonicalize one exact scope-rule value using the shared asset parsers."""
    if rule_type == "domain":
        return canonicalize_domain(value)
    if rule_type == "ip":
        return canonicalize_ip_address(value)
    if rule_type == "cidr":
        return canonicalize_ip_network(value)
    if rule_type == "web_url":
        return canonicalize_web_url(value)
    raise CanonicalizationError("Unsupported scope rule type.")

