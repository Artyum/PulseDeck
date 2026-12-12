"""TOTP (Google Authenticator) dla PulseDeck.

Sekrety per użytkownik są losowe i leżą w bazie wyłącznie jako szyfrogram
AES-256-GCM. Klucz pochodzi z keyringu w env (``MFA_TOTP_KEYS``), a AAD wiąże
szyfrogram z użytkownikiem i wersją klucza.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import UTC, datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.mfa import MfaTotpSecret
from app.models.user import User

TOTP_STEP = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1
PENDING_TTL_SECONDS = 15 * 60
SECRET_BYTES = 20
NONCE_BYTES = 12
KEY_VERSION_BYTES = 32
_HKDF_INFO = b"pulsedeck-mfa-totp-v1"
_AAD_PREFIX = "pulsedeck:totp"
ISSUER = "PulseDeck"


class TotpError(Exception):
    """Błąd konfiguracji lub odszyfrowania sekretu TOTP."""


def _digits_only(raw: str | None) -> str:
    return "".join(ch for ch in (raw or "") if ch.isdigit())


def available() -> bool:
    return get_settings().mfa_totp_available


def _derive_key(version: int, ring: dict[int, bytes] | None = None) -> bytes:
    if ring is None:
        ring, _active = get_settings().mfa_totp_keyring
    raw = ring.get(version)
    if not raw:
        raise TotpError(f"no TOTP key for version {version}")
    return HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_VERSION_BYTES,
        salt=None,
        info=_HKDF_INFO,
    ).derive(raw)


def _aad(version: int, user_id: int) -> bytes:
    return f"{_AAD_PREFIX}:{user_id}:{version}".encode("ascii")


def encrypt_secret(
    secret: str,
    user_id: int,
    version: int,
    *,
    ring: dict[int, bytes] | None = None,
) -> str:
    nonce = secrets.token_bytes(NONCE_BYTES)
    ciphertext = AESGCM(_derive_key(version, ring)).encrypt(
        nonce, secret.encode("ascii"), _aad(version, user_id)
    )
    return base64.b64encode(nonce + ciphertext).decode("ascii")


def decrypt_secret(
    blob: str,
    user_id: int,
    version: int,
    *,
    ring: dict[int, bytes] | None = None,
) -> str:
    try:
        raw = base64.b64decode(blob.encode("ascii"), validate=True)
    except Exception as exc:
        raise TotpError("invalid TOTP ciphertext") from exc
    if len(raw) <= NONCE_BYTES:
        raise TotpError("invalid TOTP ciphertext")
    nonce, ciphertext = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    try:
        plain = AESGCM(_derive_key(version, ring)).decrypt(
            nonce, ciphertext, _aad(version, user_id)
        )
    except InvalidTag as exc:
        raise TotpError("cannot decrypt TOTP secret") from exc
    return plain.decode("ascii")


def generate_secret() -> str:
    return (
        base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")
    )


def _secret_bytes(secret: str) -> bytes:
    padded = secret.strip().upper()
    padded += "=" * (-len(padded) % 8)
    try:
        return base64.b32decode(padded, casefold=True)
    except Exception as exc:
        raise TotpError("invalid TOTP secret") from exc


def hotp(secret: str, counter: int, digits: int = TOTP_DIGITS) -> str:
    digest = hmac.new(
        _secret_bytes(secret), struct.pack(">Q", counter), hashlib.sha1
    ).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % (10**digits):0{digits}d}"


def current_step(now: float | None = None) -> int:
    return int((now if now is not None else time.time()) // TOTP_STEP)


def code_for_step(secret: str, step: int) -> str:
    return hotp(secret, step)


def code_now(secret: str) -> str:
    return hotp(secret, current_step())


def otpauth_uri(email: str, secret: str) -> str:
    from urllib.parse import quote

    label = quote(f"{ISSUER}:{email}", safe="")
    params = (
        f"secret={secret}&issuer={quote(ISSUER, safe='')}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP}"
    )
    return f"otpauth://totp/{label}?{params}"


def enabled_for(db: Session, user_id: int) -> bool:
    row = db.scalar(
        select(MfaTotpSecret).where(
            MfaTotpSecret.user_id == user_id,
            MfaTotpSecret.confirmed_at.is_not(None),
        )
    )
    return row is not None


def _row_created_at(row: MfaTotpSecret) -> datetime:
    created = row.created_at
    if created.tzinfo is None:
        return created.replace(tzinfo=UTC)
    return created


def pending_expired(row: MfaTotpSecret) -> bool:
    if row.confirmed_at is not None:
        return False
    age = datetime.now(UTC) - _row_created_at(row)
    return age.total_seconds() > PENDING_TTL_SECONDS


def get_row(db: Session, user_id: int) -> MfaTotpSecret | None:
    row = db.scalar(select(MfaTotpSecret).where(MfaTotpSecret.user_id == user_id))
    if row is not None and pending_expired(row):
        db.delete(row)
        db.flush()
        return None
    return row


def start_enrollment(db: Session, user: User) -> str | None:
    """Tworzy lub odświeża niepotwierdzony sekret.

    Zwraca sekret tylko wtedy, gdy można go pokazać (brak potwierdzonego MFA).
    """
    if not available():
        return None
    row = get_row(db, user.id)
    if row is not None and row.confirmed_at is not None:
        return None
    keys, active_version = get_settings().mfa_totp_keyring
    if active_version not in keys:
        raise TotpError("active TOTP key version is missing")
    secret = generate_secret()
    encrypted = encrypt_secret(secret, user.id, active_version, ring=keys)
    if row is None:
        db.add(
            MfaTotpSecret(
                user_id=user.id,
                secret_enc=encrypted,
                key_version=active_version,
                confirmed_at=None,
                last_used_step=None,
            )
        )
    else:
        row.secret_enc = encrypted
        row.key_version = active_version
        row.confirmed_at = None
        row.last_used_step = None
    db.flush()
    return secret


def _consume_code(
    db: Session,
    row: MfaTotpSecret,
    code: str,
    *,
    require_confirmed: bool,
) -> bool:
    digits = _digits_only(code)
    if len(digits) != TOTP_DIGITS:
        return False
    try:
        secret = decrypt_secret(row.secret_enc, row.user_id, row.key_version)
    except TotpError:
        return False
    now_step = current_step()
    floor = row.last_used_step or 0
    for offset in (-TOTP_WINDOW, 0, TOTP_WINDOW):
        step = now_step + offset
        if step <= floor:
            continue
        if not hmac.compare_digest(hotp(secret, step), digits):
            continue
        conditions = [
            MfaTotpSecret.id == row.id,
            or_(
                MfaTotpSecret.last_used_step.is_(None),
                MfaTotpSecret.last_used_step < step,
            ),
        ]
        values: dict = {"last_used_step": step}
        if require_confirmed:
            conditions.append(MfaTotpSecret.confirmed_at.is_not(None))
        else:
            conditions.append(MfaTotpSecret.confirmed_at.is_(None))
            values["confirmed_at"] = datetime.now(UTC)
        result = db.execute(update(MfaTotpSecret).where(*conditions).values(**values))
        db.flush()
        rowcount = result.rowcount if isinstance(result, CursorResult) else 0
        return rowcount == 1
    return False


def verify_login(db: Session, user_id: int, code: str) -> bool:
    if not available():
        return False
    row = get_row(db, user_id)
    if row is None or row.confirmed_at is None:
        return False
    return _consume_code(db, row, code, require_confirmed=True)


def confirm_enrollment(db: Session, user_id: int, code: str) -> bool:
    if not available():
        return False
    row = get_row(db, user_id)
    if row is None or row.confirmed_at is not None:
        return False
    return _consume_code(db, row, code, require_confirmed=False)


def disable(db: Session, user_id: int) -> None:
    db.execute(delete(MfaTotpSecret).where(MfaTotpSecret.user_id == user_id))
    db.flush()


def reencrypt_all(
    db: Session,
    *,
    old_ring: dict[int, bytes],
    new_version: int,
    new_key: bytes,
    dry_run: bool = False,
) -> int:
    """Przenosi wszystkie sekrety na nową wersję klucza w jednej transakcji."""
    if new_version < 1:
        raise TotpError("new key version must be >= 1")
    if new_version in old_ring:
        raise TotpError(f"key version {new_version} already exists")
    rows = list(db.scalars(select(MfaTotpSecret)).all())
    migrated = 0
    for row in rows:
        secret = decrypt_secret(
            row.secret_enc, row.user_id, row.key_version, ring=old_ring
        )
        encrypted = encrypt_secret(
            secret, row.user_id, new_version, ring={new_version: new_key}
        )
        if not dry_run:
            row.secret_enc = encrypted
            row.key_version = new_version
        migrated += 1
    if dry_run:
        db.rollback()
    else:
        db.flush()
    return migrated
