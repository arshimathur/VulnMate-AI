"""Offline address-range policy checks for future scope validation.

This module never resolves DNS or performs network activity. Private ranges
require separate owner acknowledgement and evidence at the future scope
activation boundary.
"""

from __future__ import annotations

import ipaddress

from app.assets.canonicalization import (
    CanonicalizationError,
    canonicalize_ip_address,
    canonicalize_ip_network,
)

MAX_SCOPE_ADDRESSES = 256
_IPV4_PRIVATE = tuple(ipaddress.ip_network(item) for item in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_IPV6_ULA = ipaddress.ip_network("fc00::/7")
_PRIVATE_NETWORKS = (*_IPV4_PRIVATE, _IPV6_ULA)
_SPECIAL_PURPOSE = tuple(
    ipaddress.ip_network(item)
    for item in (
        "0.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
        "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "198.18.0.0/15",
        "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
        "::/128", "::1/128", "::ffff:0:0/96", "64:ff9b::/96", "64:ff9b:1::/48",
        "100::/64", "2001::/23", "2001:db8::/32", "2002::/16", "fe80::/10", "ff00::/8",
    )
)


class AddressPolicyError(ValueError):
    """An address or range is prohibited by the current scope policy."""


def normalize_inventory_ip_address(value: str) -> str:
    """Normalize an IP for inventory without treating registration as authorization."""
    return canonicalize_ip_address(value)


def _is_allowed_private(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv4Address):
        return any(address in network for network in _IPV4_PRIVATE)
    return address in _IPV6_ULA


def scope_value_contains_private_address(value: str, *, network: bool = False) -> bool:
    """Report whether an exact IP or CIDR overlaps RFC1918/ULA space."""
    try:
        candidate = ipaddress.ip_network(value, strict=True) if network else ipaddress.ip_network(
            f"{ipaddress.ip_address(value).compressed}/{32 if ipaddress.ip_address(value).version == 4 else 128}",
            strict=True,
        )
    except ValueError as exc:
        raise AddressPolicyError("Enter a valid IP address or range.") from exc
    return any(
        candidate.version == private.version and candidate.overlaps(private)
        for private in _PRIVATE_NETWORKS
    )


def _is_special_purpose(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if any(address.version == network.version and address in network for network in _SPECIAL_PURPOSE):
        return True
    mapped = getattr(address, "ipv4_mapped", None)
    return mapped is not None and (
        mapped.is_private or mapped.is_loopback or mapped.is_link_local or not mapped.is_global
    )


def validate_scope_network(
    value: str,
    *,
    owner_acknowledged_private: bool = False,
    authorization_evidence_present: bool = False,
) -> str:
    """Validate a strict CIDR for future authorization, without resolving it.

    Globally routable addresses are eligible. RFC1918/ULA are eligible only
    when both explicit owner acknowledgement and evidence are supplied.
    Every other non-global/special-purpose address is rejected.
    """
    try:
        canonical = canonicalize_ip_network(value)
        network = ipaddress.ip_network(canonical, strict=True)
    except CanonicalizationError as exc:
        raise AddressPolicyError(str(exc)) from exc

    if network.num_addresses > MAX_SCOPE_ADDRESSES:
        raise AddressPolicyError(f"IP ranges may contain at most {MAX_SCOPE_ADDRESSES} addresses.")

    has_private = False
    for address in network:
        # These classes stay prohibited even when private lab authorization is supplied.
        if (
            address.is_loopback
            or address.is_link_local
            or address.is_unspecified
            or address.is_multicast
            or address.is_reserved
            or _is_special_purpose(address)
        ):
            raise AddressPolicyError("The range includes a prohibited special-purpose address.")
        if _is_allowed_private(address):
            has_private = True
            continue
        if not address.is_global:
            raise AddressPolicyError("The range includes a prohibited special-purpose address.")

    if has_private and not (owner_acknowledged_private and authorization_evidence_present):
        raise AddressPolicyError("Private ranges require owner acknowledgement and authorization evidence.")
    return canonical


def validate_scope_ip_address(
    value: str,
    *,
    owner_acknowledged_private: bool = False,
    authorization_evidence_present: bool = False,
) -> str:
    """Apply the same scope policy to an exact IP address."""
    try:
        address = ipaddress.ip_address(value)
        prefix = 32 if address.version == 4 else 128
        return validate_scope_network(
            f"{address.compressed}/{prefix}",
            owner_acknowledged_private=owner_acknowledged_private,
            authorization_evidence_present=authorization_evidence_present,
        ).split("/")[0]
    except ValueError as exc:
        if isinstance(exc, AddressPolicyError):
            raise
        raise AddressPolicyError("Enter a valid IP address.") from exc

