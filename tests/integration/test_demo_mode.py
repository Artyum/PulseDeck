from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import get_settings
from app.models.enums import UserRole
from app.models.ticket import Ticket
from app.models.user import Project, User
from app.services.demo_seed import seed_demo
from app.services.portal_settings import invalidate_cache
from app.utils.urls import ticket_path
from tests.helpers import login, login_admin


def _enable_demo(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "demo")
    monkeypatch.setattr(settings, "admin_email", "demo@pulsedeck.test")
    monkeypatch.setattr(settings, "admin_password", "DemoUser12!!")
    invalidate_cache()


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
    assert r.status_code == 303
    assert "saved" in (r.headers.get("location") or "")


def test_mail_test_forbidden(client, admin_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "demo")
    login_admin(client)
    r = client.post(
        "/admin/settings/mail/test",
        data={"test_email": "admin@test.local"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "test_sent" in (r.headers.get("location") or "")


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


def test_admin_cannot_change_password(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    admin = db_session.scalar(select(User).where(User.email == "demo@pulsedeck.test"))
    assert admin is not None
    hash_before = admin.password_hash
    r = client.post(
        f"/admin/users/{admin.id}/password",
        data={
            "action": "set",
            "new_password": "HijackPass12!!",
            "confirm_password": "HijackPass12!!",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    db_session.refresh(admin)
    assert admin.password_hash == hash_before
    again = login(client, "demo@pulsedeck.test", "DemoUser12!!")
    assert again.status_code == 303


def test_admin_cannot_change_email(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    admin = db_session.scalar(select(User).where(User.email == "demo@pulsedeck.test"))
    assert admin is not None
    r = client.post(
        f"/admin/users/{admin.id}",
        data={
            "first_name": admin.first_name,
            "last_name": admin.last_name,
            "email": "taken@evil.test",
            "phone": "",
            "ui_lang": "en",
            "role": "ADMIN",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    db_session.refresh(admin)
    assert admin.email == "demo@pulsedeck.test"


def test_admin_cannot_deactivate_user(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    target = db_session.scalar(
        select(User).where(User.email == "sam.patel@demo.pulsedeck.test")
    )
    assert target is not None
    r = client.post(
        f"/admin/users/{target.id}/active",
        data={"active": "0"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    db_session.refresh(target)
    assert target.is_active is True


def test_cannot_create_second_admin(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    r = client.post(
        "/admin/users/new",
        data={
            "first_name": "Evil",
            "last_name": "Admin",
            "email": "evil@demo.pulsedeck.test",
            "role": "ADMIN",
            "ui_lang": "en",
            "mode": "active",
        },
        follow_redirects=False,
    )
    assert r.status_code == 400
    assert (
        db_session.scalar(select(User).where(User.email == "evil@demo.pulsedeck.test"))
        is None
    )
    admins = db_session.scalars(select(User).where(User.role == UserRole.ADMIN)).all()
    assert len(admins) == 1


def test_cannot_change_project_key_or_disable(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    r = client.post(
        "/admin/projects/WEB/edit",
        data={
            "name": "Marketing website",
            "project_key": "HACK",
            "description": "x",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    off = client.post(
        "/admin/projects/WEB/active",
        data={"active": "0"},
        follow_redirects=False,
    )
    assert off.status_code == 303
    project = db_session.scalar(select(Project).where(Project.key == "WEB"))
    assert project is not None
    assert project.is_active is True


def test_password_not_on_app_pages(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    r = client.get("/", follow_redirects=True)
    assert r.status_code == 200
    assert "DemoUser12!!" not in r.text
    client.cookies.clear()
    login_page = client.get("/login")
    assert "DemoUser12!!" in login_page.text


def test_ticket_markdown_strips_script(client, db_session, monkeypatch):
    _enable_demo(monkeypatch)
    seed_demo(db_session)
    ticket = db_session.scalar(
        select(Ticket).options(joinedload(Ticket.project)).limit(1)
    )
    assert ticket is not None
    ticket.description = "<script>alert(1)</script> **ok**"
    db_session.commit()
    login(client, "demo@pulsedeck.test", "DemoUser12!!")
    r = client.get(ticket_path(ticket))
    assert r.status_code == 200
    assert "<script>" not in r.text
    assert "alert(1)" in r.text


def test_csrf_required_for_admin_password(client, admin_user, monkeypatch):
    login_admin(client)
    monkeypatch.setattr(get_settings(), "security_csrf_enabled", True)
    r = client.post(
        f"/admin/users/{admin_user.id}/password",
        data={
            "action": "set",
            "new_password": "HijackPass12!!",
            "confirm_password": "HijackPass12!!",
        },
        follow_redirects=False,
    )
    assert r.status_code == 403
