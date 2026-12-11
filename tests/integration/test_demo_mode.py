from app.config import get_settings
from app.services.portal_settings import invalidate_cache
from tests.helpers import login_admin


def test_settings_post_forbidden(client, admin_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "demo")
    invalidate_cache()
    login_admin(client)
    r = client.post(
        "/admin/settings/tickets",
        data={
            "ticket_reopen_days": "1",
            "ticket_description_max_len": "1000",
            "ticket_reply_max_len": "1000",
            "auth_link_ttl_days": "7",
            "email_confirm_ttl_minutes": "60",
        },
        follow_redirects=False,
    )
    assert r.status_code == 403


def test_mail_test_forbidden(client, admin_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "demo")
    login_admin(client)
    r = client.post(
        "/admin/settings/mail/test",
        data={"test_email": "admin@test.local"},
        follow_redirects=False,
    )
    assert r.status_code == 403


def test_login_shows_demo_credentials(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "demo")
    monkeypatch.setattr(settings, "admin_email", "demo@pulsedeck.test")
    monkeypatch.setattr(settings, "admin_password", "DemoUser12!!")
    r = client.get("/login", headers={"Accept-Language": "pl"})
    assert r.status_code == 200
    assert "Demonstration instance" in r.text
    assert "demo@pulsedeck.test" in r.text
    assert "DemoUser12!!" in r.text
    assert "Forgot your password" not in r.text
