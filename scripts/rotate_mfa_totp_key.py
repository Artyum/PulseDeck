#!/usr/bin/env python3
"""Rotacja kluczy AES dla sekretów TOTP.

Uruchamiaj z katalogu projektu, z aktywnym env (DATABASE_URL, MFA_TOTP_KEYS).
Nowy klucz podajesz raz; po udanej migracji dodaj go do MFA_TOTP_KEYS i ustaw
MFA_TOTP_ACTIVE_KEY na nową wersję, a następnie usuń stary klucz.

Przykład:
    python scripts/rotate_mfa_totp_key.py \
        --new-version 2 \
        --new-key "$(python -c 'import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())')" \
        --dry-run
"""

from __future__ import annotations

import argparse
import base64
import binascii
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.db.session import SessionLocal
from app.services import totp
from app.utils.totp_keyring import TotpKeyringError, parse_keyring


def _parse_new_key(raw: str) -> bytes:
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SystemExit("--new-key must be base64") from exc
    if len(key) != 32:
        raise SystemExit("--new-key must decode to 32 bytes")
    return key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-version", type=int, required=True)
    parser.add_argument("--new-key", required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Spróbuj odszyfrować i zaszyfrować, ale wycofaj transakcję.",
    )
    args = parser.parse_args()

    settings = get_settings()
    try:
        old_ring, active_version = parse_keyring(
            single=settings.mfa_totp_key,
            multi=settings.mfa_totp_keys,
            active=settings.mfa_totp_active_key,
        )
    except TotpKeyringError as exc:
        raise SystemExit(f"Invalid keyring: {exc}") from exc
    if not old_ring:
        raise SystemExit("No MFA_TOTP_KEYS configured; nothing to rotate")
    if args.new_version in old_ring:
        raise SystemExit(f"Version {args.new_version} is already in the keyring")

    new_key = _parse_new_key(args.new_key)
    session = SessionLocal()
    try:
        migrated = totp.reencrypt_all(
            session,
            old_ring=old_ring,
            new_version=args.new_version,
            new_key=new_key,
            dry_run=args.dry_run,
        )
        if args.dry_run:
            session.rollback()
            print(
                f"Dry run OK: {migrated} secret(s) could be re-encrypted. "
                "Nothing was written."
            )
        else:
            session.commit()
            print(
                f"Re-encrypted {migrated} secret(s) as key version {args.new_version}."
            )
            print(
                "Next: add the new key to MFA_TOTP_KEYS, set "
                f"MFA_TOTP_ACTIVE_KEY={args.new_version}, verify sign-in, "
                "then remove the old key (version "
                f"{active_version}) and restart."
            )
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        print(f"Rotation aborted, no changes written: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
