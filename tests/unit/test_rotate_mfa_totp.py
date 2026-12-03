from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.models.mfa import MfaTotpSecret
from app.services import totp
from tests.helpers import make_user

KEY_V1 = b"\x11" * 32
KEY_V2 = b"\x22" * 32


def _add_secret(db_session, user, secret: str, version: int = 1) -> None:
    db_session.add(
        MfaTotpSecret(
            user_id=user.id,
            secret_enc=totp.encrypt_secret(
                secret,
                user.id,
                version,
                ring={version: KEY_V1 if version == 1 else KEY_V2},
            ),
            key_version=version,
            confirmed_at=datetime.now(UTC),
        )
    )
    db_session.commit()


def test_rotation_preserves_secret_and_codes(db_session, monkeypatch):
    user = make_user(db_session, "rotate@test.local")
    secret = totp.generate_secret()
    _add_secret(db_session, user, secret)

    migrated = totp.reencrypt_all(
        db_session, old_ring={1: KEY_V1}, new_version=2, new_key=KEY_V2
    )
    db_session.commit()
    assert migrated == 1

    row = totp.get_row(db_session, user.id)
    assert row is not None
    db_session.refresh(row)
    assert row.key_version == 2
    assert totp.decrypt_secret(row.secret_enc, user.id, 2, ring={2: KEY_V2}) == secret
    assert totp.hotp(secret, 12345) == totp.hotp(
        totp.decrypt_secret(row.secret_enc, user.id, 2, ring={2: KEY_V2}), 12345
    )


def test_rotation_with_wrong_key_writes_nothing(db_session):
    user = make_user(db_session, "rotate-bad@test.local")
    secret = totp.generate_secret()
    _add_secret(db_session, user, secret)
    row = totp.get_row(db_session, user.id)
    assert row is not None
    before = row.secret_enc

    with pytest.raises(totp.TotpError):
        totp.reencrypt_all(
            db_session, old_ring={1: b"\x99" * 32}, new_version=2, new_key=KEY_V2
        )
    db_session.rollback()

    row = totp.get_row(db_session, user.id)
    assert row is not None
    assert row.key_version == 1
    assert row.secret_enc == before


def test_dry_run_leaves_database_untouched(db_session):
    user = make_user(db_session, "rotate-dry@test.local")
    secret = totp.generate_secret()
    _add_secret(db_session, user, secret)
    row = totp.get_row(db_session, user.id)
    assert row is not None
    before = row.secret_enc

    migrated = totp.reencrypt_all(
        db_session,
        old_ring={1: KEY_V1},
        new_version=2,
        new_key=KEY_V2,
        dry_run=True,
    )
    assert migrated == 1
    row = totp.get_row(db_session, user.id)
    assert row is not None
    assert row.key_version == 1
    assert row.secret_enc == before


def test_rotation_rejects_existing_version_entry(db_session):
    with pytest.raises(totp.TotpError):
        totp.reencrypt_all(
            db_session, old_ring={1: KEY_V1}, new_version=1, new_key=KEY_V2
        )
