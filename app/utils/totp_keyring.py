"""Parsowanie keyringu kluczy AES dla sekretów TOTP.

Klucze trzymamy wyłącznie w zmiennych środowiskowych (poza bazą i repo).
Format ``MFA_TOTP_KEYS``: ``<wersja>:<base64 32B>,<wersja>:<base64 32B>``.
"""

from __future__ import annotations

import base64
import binascii

KEY_BYTES = 32
_PLACEHOLDERS = ("change_me", "changeme", "placeholder", "example")


class TotpKeyringError(ValueError):
    """Nieprawidłowa konfiguracja keyringu TOTP."""


def _decode_key(raw: str, version: int) -> bytes:
    text = raw.strip()
    if not text:
        raise TotpKeyringError(f"MFA_TOTP_KEYS version {version} is empty")
    lowered = text.lower()
    if any(marker in lowered for marker in _PLACEHOLDERS):
        raise TotpKeyringError(
            f"MFA_TOTP_KEYS version {version} contains a placeholder value"
        )
    try:
        key = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise TotpKeyringError(
            f"MFA_TOTP_KEYS version {version} is not valid base64"
        ) from exc
    if len(key) != KEY_BYTES:
        raise TotpKeyringError(
            f"MFA_TOTP_KEYS version {version} must decode to {KEY_BYTES} bytes"
        )
    return key


def parse_keyring(
    *, single: str, multi: str, active: str
) -> tuple[dict[int, bytes], int]:
    """Zwraca ``(klucze_wg_wersji, aktywna_wersja)``.

    Pusty keyring to ``({}, 0)`` — metoda TOTP jest wtedy wyłączona.
    """
    keys: dict[int, bytes] = {}

    raw_multi = (multi or "").strip()
    if raw_multi:
        for chunk in raw_multi.split(","):
            part = chunk.strip()
            if not part:
                continue
            if ":" not in part:
                raise TotpKeyringError(
                    "MFA_TOTP_KEYS entry must look like <version>:<base64>"
                )
            version_raw, encoded = part.split(":", 1)
            try:
                version = int(version_raw.strip())
            except ValueError as exc:
                raise TotpKeyringError(
                    f"MFA_TOTP_KEYS version is not a number: {version_raw!r}"
                ) from exc
            if version < 1:
                raise TotpKeyringError("MFA_TOTP_KEYS versions start at 1")
            if version in keys:
                raise TotpKeyringError(f"MFA_TOTP_KEYS version {version} is duplicated")
            keys[version] = _decode_key(encoded, version)

    raw_single = (single or "").strip()
    if raw_single:
        if 1 in keys:
            raise TotpKeyringError(
                "Set either MFA_TOTP_KEY or MFA_TOTP_KEYS version 1, not both"
            )
        keys[1] = _decode_key(raw_single, 1)

    if not keys:
        return {}, 0

    raw_active = (active or "").strip()
    if raw_active:
        try:
            active_version = int(raw_active)
        except ValueError as exc:
            raise TotpKeyringError(
                f"MFA_TOTP_ACTIVE_KEY is not a number: {raw_active!r}"
            ) from exc
    else:
        active_version = max(keys)

    if active_version not in keys:
        raise TotpKeyringError(
            f"MFA_TOTP_ACTIVE_KEY={active_version} is not present in the keyring"
        )
    return keys, active_version


def make_keyring_entry(version: int, key: bytes) -> str:
    """Pomocniczo dla dokumentacji/skryptów rotacji."""
    return f"{version}:{base64.b64encode(key).decode('ascii')}"
