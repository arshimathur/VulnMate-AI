import pytest

from app.assets.address_policy import AddressPolicyError, validate_scope_ip_address, validate_scope_network
from app.assets.canonicalization import (
    CanonicalizationError,
    canonicalize_domain,
    canonicalize_ip_address,
    canonicalize_ip_network,
    canonicalize_web_url,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" Example.COM. ", "example.com"),
        ("bücher.example", "xn--bcher-kva.example"),
        ("WWW.Example.COM", "www.example.com"),
    ],
)
def test_domain_normalization(raw, expected):
    assert canonicalize_domain(raw) == expected


@pytest.mark.parametrize("raw", ["*.example.com", "example.com.*", "localhost", "127.0.0.1", "https://example.com"])
def test_domain_rejects_wildcards_non_fqdn_and_non_domain_values(raw):
    with pytest.raises(CanonicalizationError):
        canonicalize_domain(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("192.0.2.10", "192.0.2.10"), ("2001:0db8::1", "2001:db8::1")],
)
def test_ip_address_uses_compressed_canonical_form(raw, expected):
    assert canonicalize_ip_address(raw) == expected


def test_ip_network_requires_network_address_and_canonicalizes_prefix():
    assert canonicalize_ip_network("198.51.100.0/24") == "198.51.100.0/24"
    with pytest.raises(CanonicalizationError):
        canonicalize_ip_network("198.51.100.7/24")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTP://Example.COM:80", "http://example.com/"),
        ("https://Example.COM:443/admin", "https://example.com/admin"),
        ("https://[2001:db8::1]/", "https://[2001:db8::1]/"),
    ],
)
def test_web_url_normalization(raw, expected):
    assert canonicalize_web_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "ftp://example.com/",
        "https://user@example.com/",
        "https://example.com:8443/",
        "https://example.com:/",
        "https://[fe80::1%25en0]/",
        "https://*.example.com/",
        "https://example.com/path?token=x",
        "https://example.com/path#fragment",
        "https://example.com/with space",
    ],
)
def test_web_url_rejects_unsupported_scope_boundaries(raw):
    with pytest.raises(CanonicalizationError):
        canonicalize_web_url(raw)


def test_scope_address_policy_allows_public_network_within_limit():
    assert validate_scope_network("8.8.8.0/24") == "8.8.8.0/24"


@pytest.mark.parametrize(
    "raw",
    [
        "127.0.0.1", "169.254.1.5", "0.0.0.0", "224.0.0.1", "192.0.2.1",
        "192.0.0.9", "100.64.0.1", "198.18.0.1", "2001:db8::1", "2001::1", "64:ff9b::1",
    ],
)
def test_scope_address_policy_rejects_loopback_link_local_unspecified_multicast_and_reserved(raw):
    with pytest.raises(AddressPolicyError):
        validate_scope_ip_address(raw, owner_acknowledged_private=True, authorization_evidence_present=True)


@pytest.mark.parametrize("raw", ["192.168.1.0/24", "fd12:3456:789a::/120"])
def test_private_network_requires_explicit_owner_acknowledgement_and_evidence(raw):
    with pytest.raises(AddressPolicyError):
        validate_scope_network(raw)
    with pytest.raises(AddressPolicyError):
        validate_scope_network(raw, owner_acknowledged_private=True)
    assert validate_scope_network(
        raw, owner_acknowledged_private=True, authorization_evidence_present=True
    ) == raw


@pytest.mark.parametrize("raw", ["10.0.0.0/23", "2001:4860::/119"])
def test_scope_address_policy_rejects_ranges_over_256_addresses(raw):
    with pytest.raises(AddressPolicyError, match="256"):
        validate_scope_network(raw, owner_acknowledged_private=True, authorization_evidence_present=True)

