from __future__ import annotations

import base64

from app.services import totp
from tests.helpers import login, login_client, make_user

KEY = b"\x07" * 32


def _enable_totp_keys(monkeypatch, *, version: int = 1, key: bytes = KEY) -> None:
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "mfa_totp_keys",
        f"{version}:{base64.b64encode(key).decode()}",
    )
    monkeypatch.setattr(settings, "mfa_totp_active_key", str(version))
    monkeypatch.setattr(settings, "mfa_totp_key", "")


def _set_mfa_enabled(monkeypatch, value: bool) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "mfa_enabled", value)


def _freeze_step(monkeypatch, start: int = 1000):
    state = {"step": start}
    monkeypatch.setattr(totp, "current_step", lambda now=None: state["step"])
    return state


def _enroll_client(client, db_session, user, monkeypatch) -> str:
    _set_mfa_enabled(monkeypatch, False)
    login_client(client)
    response = client.post("/profile/mfa/totp/setup", follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    row = totp.get_row(db_session, user.id)
    assert row is not None and row.confirmed_at is None
    secret = totp.decrypt_secret(row.secret_enc, row.user_id, row.key_version)
    code = totp.code_for_step(secret, totp.current_step())
    confirm = client.post(
        "/profile/mfa/totp/confirm",
        data={"totp_code": code},
        follow_redirects=False,
    )
    assert confirm.status_code == 303
    db_session.expire_all()
    assert totp.enabled_for(db_session, user.id) is True
    client.post("/auth/logout", follow_redirects=False)
    return secret


def test_security_page_is_reachable(client, client_user):
    login_client(client)
    page = client.get("/profile/security")
    assert page.status_code == 200
    assert "security" in page.text.lower()


def test_security_page_does_not_auto_enroll(
    client, db_session, client_user, monkeypatch
):
    _enable_totp_keys(monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    login_client(client)
    page = client.get("/profile/security")
    assert page.status_code == 200
    db_session.expire_all()
    assert totp.get_row(db_session, client_user.id) is None
    assert totp.enabled_for(db_session, client_user.id) is False


def test_enrollment_and_app_code_login(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    state = _freeze_step(monkeypatch, 2000)
    secret = _enroll_client(client, db_session, client_user, monkeypatch)

    _set_mfa_enabled(monkeypatch, True)
    state["step"] = 2001
    first = login(client, client_user.email, "Client123!ab", assert_ok=False)
    assert first.status_code == 200
    assert "totp_code" in first.text

    verify = client.post(
        "/auth/mfa/totp/verify",
        data={"totp_code": totp.code_for_step(secret, 2001)},
        follow_redirects=False,
    )
    assert verify.status_code == 303
    home = client.get("/", follow_redirects=False)
    assert home.status_code in (200, 303)


def test_wrong_app_code_keeps_pending(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    state = _freeze_step(monkeypatch, 3000)
    _enroll_client(client, db_session, client_user, monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    state["step"] = 3001
    login(client, client_user.email, "Client123!ab", assert_ok=False)
    bad = client.post(
        "/auth/mfa/totp/verify",
        data={"totp_code": "000000"},
        follow_redirects=False,
    )
    assert bad.status_code == 200
    home = client.get("/", follow_redirects=False)
    assert home.status_code in (302, 303)


def test_replayed_code_is_rejected(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    state = _freeze_step(monkeypatch, 4000)
    secret = _enroll_client(client, db_session, client_user, monkeypatch)
    state["step"] = 4001
    code = totp.code_for_step(secret, 4001)
    assert totp.verify_login(db_session, client_user.id, code) is True
    db_session.commit()
    db_session.expire_all()
    assert totp.verify_login(db_session, client_user.id, code) is False


def test_without_keyring_method_is_hidden(client, db_session, client_user, monkeypatch):
    _set_mfa_enabled(monkeypatch, True)
    first = login(client, client_user.email, "Client123!ab", assert_ok=False)
    assert first.status_code == 200
    assert "totp_code" not in first.text
    response = client.post(
        "/auth/mfa/totp/verify",
        data={"totp_code": "123456"},
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "totp_code" not in response.text


def test_disable_requires_password(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    _freeze_step(monkeypatch, 5000)
    _enroll_client(client, db_session, client_user, monkeypatch)
    login_client(client)

    wrong = client.post(
        "/profile/mfa/totp/disable",
        data={"current_password": "nope"},
        follow_redirects=False,
    )
    assert wrong.status_code == 400
    assert totp.enabled_for(db_session, client_user.id) is True

    ok = client.post(
        "/profile/mfa/totp/disable",
        data={"current_password": "Client123!ab"},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    db_session.expire_all()
    assert totp.enabled_for(db_session, client_user.id) is False


def test_csrf_required_for_app_code(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    state = _freeze_step(monkeypatch, 6000)
    _enroll_client(client, db_session, client_user, monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    state["step"] = 6001
    login(client, client_user.email, "Client123!ab", assert_ok=False)
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "security_csrf_enabled", True)
    blocked = client.post(
        "/auth/mfa/totp/verify",
        data={"totp_code": "123456"},
        follow_redirects=False,
    )
    assert blocked.status_code == 403


def test_pending_mfa_expires(client, db_session, monkeypatch):
    user = make_user(
        db_session,
        "pending-ttl@test.local",
        password="Client123!ab",
        activated=True,
        is_active=True,
    )
    _set_mfa_enabled(monkeypatch, True)
    login(client, user.email, "Client123!ab", assert_ok=False)
    from app.services import mfa as mfa_service

    monkeypatch.setattr(mfa_service, "MFA_PENDING_TTL_SECONDS", -1)
    expired = client.post(
        "/auth/mfa/verify",
        data={
            "d0": "1",
            "d1": "2",
            "d2": "3",
            "d3": "4",
            "d4": "5",
            "d5": "6",
        },
        follow_redirects=False,
    )
    assert expired.status_code == 200
    home = client.get("/", follow_redirects=False)
    assert home.status_code in (302, 303)


def test_totp_login_does_not_queue_email(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    _freeze_step(monkeypatch, 7000)
    _enroll_client(client, db_session, client_user, monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    queued: list[str] = []

    def _capture(*_args, **kwargs):
        queued.append(kwargs.get("to_email", ""))

    monkeypatch.setattr("app.services.mfa.enqueue_email", _capture)
    first = login(client, client_user.email, "Client123!ab", assert_ok=False)
    assert first.status_code == 200
    assert queued == []
    assert "totp_code" in first.text
    assert "mfa-digit" not in first.text
    assert 'data-mfa-tab="email"' not in first.text


def test_email_fallback_rejected_when_totp_enabled(
    client, db_session, client_user, monkeypatch
):
    _enable_totp_keys(monkeypatch)
    _freeze_step(monkeypatch, 8000)
    _enroll_client(client, db_session, client_user, monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    monkeypatch.setattr("app.services.mfa.generate_code", lambda: "654321")
    login(client, client_user.email, "Client123!ab", assert_ok=False)
    sent = client.post("/auth/mfa/resend", follow_redirects=False)
    assert sent.status_code == 200
    assert "totp_code" in sent.text
    assert "mfa-digit" not in sent.text
    verify = client.post(
        "/auth/mfa/verify",
        data={
            "d0": "6",
            "d1": "5",
            "d2": "4",
            "d3": "3",
            "d4": "2",
            "d5": "1",
            "trust_device": "on",
        },
        follow_redirects=False,
    )
    assert verify.status_code == 200
    home = client.get("/", follow_redirects=False)
    assert home.status_code in (302, 303)


def test_totp_trust_device_skips_next_prompt(
    client, db_session, client_user, monkeypatch
):
    _enable_totp_keys(monkeypatch)
    state = _freeze_step(monkeypatch, 9000)
    secret = _enroll_client(client, db_session, client_user, monkeypatch)
    _set_mfa_enabled(monkeypatch, True)
    state["step"] = 9001
    login(client, client_user.email, "Client123!ab", assert_ok=False)
    verify = client.post(
        "/auth/mfa/totp/verify",
        data={
            "totp_code": totp.code_for_step(secret, 9001),
            "trust_device": "on",
        },
        follow_redirects=False,
    )
    assert verify.status_code == 303
    client.post("/auth/logout", follow_redirects=False)
    again = login(client, client_user.email, "Client123!ab", assert_ok=False)
    assert again.status_code == 303


def test_pending_totp_secret_expires(client, db_session, client_user, monkeypatch):
    _enable_totp_keys(monkeypatch)
    _set_mfa_enabled(monkeypatch, False)
    login_client(client)
    started = client.post("/profile/mfa/totp/setup", follow_redirects=False)
    assert started.status_code == 303
    db_session.expire_all()
    assert totp.get_row(db_session, client_user.id) is not None
    monkeypatch.setattr(totp, "PENDING_TTL_SECONDS", -1)
    db_session.expire_all()
    assert totp.get_row(db_session, client_user.id) is None


def test_setup_page_shows_qr_and_backup_secret(
    client, db_session, client_user, monkeypatch
):
    _enable_totp_keys(monkeypatch)
    _set_mfa_enabled(monkeypatch, False)
    login_client(client)
    started = client.post("/profile/mfa/totp/setup", follow_redirects=False)
    assert started.status_code == 303
    db_session.expire_all()
    row = totp.get_row(db_session, client_user.id)
    assert row is not None
    secret = totp.decrypt_secret(row.secret_enc, row.user_id, row.key_version)
    page = client.get("/profile/security")
    assert page.status_code == 200
    assert "data-totp-uri" in page.text
    assert secret in page.text
    assert "vendor/qrcode.min.js" in page.text
