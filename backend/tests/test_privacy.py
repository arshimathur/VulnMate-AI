import pytest

from app.ai.privacy import contains_credential


@pytest.mark.parametrize("credential", [
    "AKIAIOSFODNN7EXAMPLE",
    "ASIA1234567890ABCDEF",
    "api_key=abc123secretvalue",
    "api-key: abc123secretvalue",
    "password=correct-horse-battery-staple",
    "token=tok_123456789abcdef",
    "Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature",
    "-----BEGIN PRIVATE KEY-----",
])
def test_detects_common_credential_formats(credential: str) -> None:
    assert contains_credential(f"Example config: {credential}")


@pytest.mark.parametrize("placeholder", [
    "api_key=YOUR_API_KEY",
    "api-key: <your-key>",
    "password=placeholder",
    "token=example-token",
    "The AWS access key prefix is AKIA, followed by a 16-character identifier.",
    "Use an api_key field in the settings object.",
])
def test_does_not_flag_common_documentation_placeholders(placeholder: str) -> None:
    assert not contains_credential(placeholder)
