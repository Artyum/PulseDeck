from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.config import get_settings, resolve_upload_dir
from app.main import build_fastapi_app
from app.models.email_outbox import EmailOutbox
from app.models.enums import UserRole
from app.models.ticket import Ticket
from app.models.user import Project, User
from app.services import auth as auth_service
from app.services import email as email_service
from app.services import projects as project_service
from app.services.demo_limits import DEMO_CAPS
from app.services.demo_seed import (
    reset_demo,
    seconds_until_daily_reset,
    seed_demo,
)
from app.services.portal_settings import get_portal_settings, invalidate_cache
from app.utils.i18n import LANG_STORAGE_KEY
from tests.helpers import login


def _enable_demo(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "demo")
    monkeypatch.setattr(settings, "admin_email", "demo@pulsedeck.test")
    monkeypatch.setattr(settings, "admin_password", "DemoUser12!!")
    monkeypatch.setattr(settings, "admin_first_name", "Alex")
    monkeypatch.setattr(settings, "admin_last_name", "Rivera")
    invalidate_cache()


class TestDemoMail:
    def test_enqueue_skipped(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        email_service.enqueue_email(
            db_session,
            to_email="a@test.local",
            subject="Hello",
            html_body="<p>Hi</p>",
        )
        db_session.commit()
        assert db_session.scalar(select(EmailOutbox)) is None

    def test_send_sync_skipped(self, monkeypatch):
        _enable_demo(monkeypatch)
        assert get_settings().smtp_configured is False
        with (
            patch("app.services.email.smtplib.SMTP") as smtp,
            patch("app.services.email.smtplib.SMTP_SSL") as smtp_ssl,
        ):
            assert email_service.send_email_sync("a@b.c", "x", "<p>y</p>") is False
            smtp.assert_not_called()
            smtp_ssl.assert_not_called()

    def test_mail_worker_exits(self, monkeypatch):
        _enable_demo(monkeypatch)
        from app.workers.mail import run_forever

        with pytest.raises(SystemExit) as exc:
            run_forever()
        assert exc.value.code == 0


class TestDemoPortal:
    def test_overlay_limits(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        portal = get_portal_settings(db_session)
        assert portal.smtp_configured is False
        assert portal.upload_max_files == 2
        assert portal.upload_max_image_bytes == 500 * 1024
        assert portal.upload_max_file_bytes == 500 * 1024


class TestDemoSettings:
    def test_tickets_save_fake(self, client, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        login(client, "demo@pulsedeck.test", "DemoUser12!!")
        r = client.post(
            "/admin/settings/tickets",
            data={
                "ticket_reopen_days": "99",
                "ticket_description_max_len": "1",
                "ticket_reply_max_len": "1",
                "auth_link_ttl_days": "1",
                "email_confirm_ttl_minutes": "5",
            },
            follow_redirects=False,
        )
        assert r.status_code == 303
        invalidate_cache()
        portal = get_portal_settings(db_session)
        assert portal.ticket_reopen_days == 7

    def test_mail_test_fake(self, client, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        login(client, "demo@pulsedeck.test", "DemoUser12!!")
        with patch("app.services.email.smtplib.SMTP") as smtp:
            r = client.post(
                "/admin/settings/mail/test",
                data={"test_email": "a@b.c"},
                follow_redirects=False,
            )
            smtp.assert_not_called()
        assert r.status_code == 303
        assert "test_sent" in (r.headers.get("location") or "")


class TestDemoCaps:
    def test_user_cap(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        monkeypatch.setitem(DEMO_CAPS, "users", (User, 4))
        with pytest.raises(HTTPException) as exc:
            auth_service.create_user(
                db_session,
                first_name="Pat",
                last_name="Ng",
                email="pat.ng@demo.pulsedeck.test",
                role=UserRole.USER,
                project_ids=[],
                lang="en",
                activate=True,
            )
        assert exc.value.status_code == 403

    def test_second_admin_forbidden(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        project = db_session.scalar(select(Project).where(Project.key == "WEB"))
        assert project is not None
        user = auth_service.create_user(
            db_session,
            first_name="Pat",
            last_name="Ng",
            email="pat.ng@demo.pulsedeck.test",
            role=UserRole.ADMIN,
            project_ids=[project.id],
            lang="en",
            activate=True,
        )
        assert user.role == UserRole.USER
        admins = db_session.scalar(
            select(func.count()).select_from(User).where(User.role == UserRole.ADMIN)
        )
        assert admins == 1

    def test_set_role_forbidden(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        user = db_session.scalar(
            select(User).where(User.email == "jordan.lee@demo.pulsedeck.test")
        )
        assert user is not None
        assert user.role != UserRole.ADMIN
        auth_service.set_user_role(db_session, user, UserRole.ADMIN, lang="en")
        db_session.refresh(user)
        assert user.role != UserRole.ADMIN

    def test_project_key_and_active_forbidden(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        project = db_session.scalar(select(Project).where(Project.key == "WEB"))
        assert project is not None
        project_service.update_project(
            db_session,
            project,
            name=project.name,
            key="HACK",
            description=project.description,
            lang="en",
        )
        project_service.set_project_active(db_session, project, active=False)
        db_session.refresh(project)
        assert project.key == "WEB"
        assert project.is_active is True


class TestDemoSeed:
    def test_seed_projects_and_tickets(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        users = db_session.scalar(select(func.count()).select_from(User)) or 0
        projects = db_session.scalar(select(func.count()).select_from(Project)) or 0
        tickets = db_session.scalar(select(func.count()).select_from(Ticket)) or 0
        assert users >= 4
        assert projects == 3
        assert tickets >= 10
        admin = db_session.scalar(
            select(User).where(User.email == "demo@pulsedeck.test")
        )
        assert admin is not None
        assert admin.is_admin

    def test_seed_skipped_when_users_exist(self, db_session, monkeypatch, admin_user):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        assert (db_session.scalar(select(func.count()).select_from(Project)) or 0) == 0

    def test_reset_demo_reseeds(self, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        leftover = resolve_upload_dir() / "ticket" / "file.bin"
        leftover.parent.mkdir(parents=True, exist_ok=True)
        leftover.write_bytes(b"x")
        reset_demo()
        db_session.expire_all()
        assert (db_session.scalar(select(func.count()).select_from(Project)) or 0) == 3
        assert not leftover.exists()
        assert not leftover.parent.exists()


class TestDemoResetSchedule:
    def test_seconds_until_before_hour(self):
        now = datetime(2026, 6, 1, 2, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
        delay = seconds_until_daily_reset(now, hour=3)
        assert 3500 <= delay <= 3700

    def test_seconds_until_after_hour(self):
        now = datetime(2026, 6, 1, 3, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
        delay = seconds_until_daily_reset(now, hour=3)
        assert delay >= 86000


class TestDemoLogin:
    def test_admin_login_without_mfa(self, client, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        r = login(client, "demo@pulsedeck.test", "DemoUser12!!")
        assert r.status_code == 303
        assert "mfa" not in (r.headers.get("location") or "").lower()


class TestDemoProfile:
    def test_profile_not_persisted_lang_cookie(self, client, db_session, monkeypatch):
        _enable_demo(monkeypatch)
        seed_demo(db_session)
        login(client, "demo@pulsedeck.test", "DemoUser12!!")
        admin = db_session.scalar(
            select(User).where(User.email == "demo@pulsedeck.test")
        )
        assert admin is not None
        name = admin.first_name
        lang = admin.ui_lang
        hash_before = admin.password_hash
        notify = admin.notify_new_ticket
        r = client.post(
            "/profile",
            data={
                "first_name": "Changed",
                "last_name": "Person",
                "email": "other@test.local",
                "phone": "",
                "ui_lang": "pl",
                "datetime_format": "ISO_8601",
                "timezone": "Europe/Warsaw",
            },
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert r.cookies.get(LANG_STORAGE_KEY) == "pl"
        db_session.refresh(admin)
        assert admin.first_name == name
        assert admin.ui_lang == lang
        assert admin.email == "demo@pulsedeck.test"
        pw = client.post(
            "/profile/password",
            data={
                "current_password": "DemoUser12!!",
                "new_password": "NewPass123!aa",
                "confirm_password": "NewPass123!aa",
            },
            follow_redirects=False,
        )
        assert pw.status_code == 303
        notes = client.post(
            "/profile/notifications",
            data={"notify_reply": "on"},
            follow_redirects=False,
        )
        assert notes.status_code == 303
        db_session.refresh(admin)
        assert admin.password_hash == hash_before
        assert admin.notify_new_ticket == notify


class TestDemoSessionCookie:
    def test_https_only_when_demo_https(self, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "environment", "demo")
        monkeypatch.setattr(settings, "app_base_url", "https://demo.example.com")
        from starlette.middleware.sessions import SessionMiddleware

        app = build_fastapi_app()
        kwargs = next(
            m.kwargs for m in app.user_middleware if m.cls is SessionMiddleware
        )
        assert kwargs["https_only"] is True
