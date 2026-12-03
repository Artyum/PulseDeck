from __future__ import annotations

import base64

import pytest

from app.services import totp
from app.utils.totp_keyring import TotpKeyringError, parse_keyring

# RFC 6238 test secret: "12345678901234567890".
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
RFC_VECTORS = [
    (59, "287082"),
    (1111111109, "081804"),
    (1111111111, "050471"),
    (1234567890, "005924"),
    (2000000000, "279037"),
    (20000000000, "353130"),
]


@pytest.mark.parametrize(("timestamp", "expected"), RFC_VECTORS)
def test_hotp_matches_rfc6238_sha1(timestamp: int, expected: str) -> None:
    assert totp.hotp(RFC_SECRET, timestamp // 30) == expected


def test_generated_secret_is_base32_and_unique() -> None:
    first = totp.generate_secret()
    second = totp.generate_secret()
    assert first != second
    assert "=" not in first
    base64.b32decode(first + "=" * (-len(first) % 8))


def test_otpauth_uri_contains_issuer_and_secret() -> None:
    uri = totp.otpauth_uri("user@example.com", "ABC234")
    assert uri.startswith("otpauth://totp/")
    assert "secret=ABC234" in uri
    assert "issuer=PulseDeck" in uri
    assert "digits=6" in uri


def test_encryption_roundtrip() -> None:
    ring = {1: b"a" * 32}
    blob = totp.encrypt_secret("JBSWY3DPEHPK3PXP", 7, 1, ring=ring)
    assert blob != "JBSWY3DPEHPK3PXP"
    assert totp.decrypt_secret(blob, 7, 1, ring=ring) == "JBSWY3DPEHPK3PXP"


def test_nonce_is_random_per_write() -> None:
    ring = {1: b"a" * 32}
    first = totp.encrypt_secret("JBSWY3DPEHPK3PXP", 7, 1, ring=ring)
    second = totp.encrypt_secret("JBSWY3DPEHPK3PXP", 7, 1, ring=ring)
    assert first != second


def test_aad_rejects_other_user() -> None:
    ring = {1: b"a" * 32}
    blob = totp.encrypt_secret("JBSWY3DPEHPK3PXP", 7, 1, ring=ring)
    with pytest.raises(totp.TotpError):
        totp.decrypt_secret(blob, 8, 1, ring=ring)


def test_aad_rejects_other_key_version() -> None:
    ring = {1: b"a" * 32, 2: b"b" * 32}
    blob = totp.encrypt_secret("JBSWY3DPEHPK3PXP", 7, 1, ring=ring)
    with pytest.raises(totp.TotpError):
        totp.decrypt_secret(blob, 7, 2, ring=ring)


def test_keyring_parses_multiple_versions() -> None:
    one = base64.b64encode(b"a" * 32).decode()
    two = base64.b64encode(b"b" * 32).decode()
    keys, active = parse_keyring(single="", multi=f"1:{one},2:{two}", active="2")
    assert set(keys) == {1, 2}
    assert active == 2


def test_keyring_rejects_duplicate_and_unknown_active() -> None:
    one = base64.b64encode(b"a" * 32).decode()
    with pytest.raises(TotpKeyringError):
        parse_keyring(single=one, multi=f"1:{one}", active="")
    with pytest.raises(TotpKeyringError):
        parse_keyring(single="", multi=f"1:{one}", active="2")


def test_keyring_rejects_short_or_placeholder_keys() -> None:
    short = base64.b64encode(b"a" * 16).decode()
    with pytest.raises(TotpKeyringError):
        parse_keyring(single=short, multi="", active="")
    with pytest.raises(TotpKeyringError):
        parse_keyring(single="CHANGE_ME_TO_LONG_RANDOM_SECRET", multi="", active="")


def test_empty_keyring_means_disabled() -> None:
    assert parse_keyring(single="", multi="", active="") == ({}, 0)
