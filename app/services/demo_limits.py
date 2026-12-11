from __future__ import annotations

from typing import Literal

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.ticket import Attachment, Comment, Tag, Ticket
from app.models.user import Project, User
from app.utils.i18n import DEFAULT_LANG, t

DEMO_CAPS = {
    "users": (User, 30),
    "projects": (Project, 10),
    "tickets": (Ticket, 100),
    "comments": (Comment, 200),
    "tags": (Tag, 50),
    "attachments": (Attachment, 10),
}

DEMO_PORTAL = {
    "smtp_server": "",
    "smtp_user": "",
    "smtp_pass": "",
    "email_from": "",
    "upload_max_image_bytes": 500 * 1024,
    "upload_max_file_bytes": 500 * 1024,
    "upload_max_files": 2,
    "ticket_reopen_days": 7,
    "ticket_description_max_len": 20_000,
    "ticket_reply_max_len": 10_000,
    "auth_link_ttl_days": 7,
    "email_confirm_ttl_minutes": 60,
}

DemoCapKey = Literal["users", "projects", "tickets", "comments", "tags", "attachments"]


def enabled() -> bool:
    return get_settings().demo_mode


def reject_demo_write(lang: str | None = None) -> JSONResponse | None:
    if not enabled():
        return None
    return JSONResponse(
        {"detail": t(lang or DEFAULT_LANG, "messages.admin.settings_locked")},
        status_code=403,
    )


def reject_demo_identity(lang: str | None = None) -> None:
    if not enabled():
        return
    raise HTTPException(
        status_code=403,
        detail=t(lang or DEFAULT_LANG, "messages.admin.settings_locked"),
    )


def enforce_demo_count(db: Session, key: DemoCapKey, lang: str | None = None) -> None:
    if not enabled():
        return
    model, cap = DEMO_CAPS[key]
    n = db.scalar(select(func.count()).select_from(model)) or 0
    if n >= cap:
        raise HTTPException(
            status_code=403,
            detail=t(lang or DEFAULT_LANG, "messages.demo.limit_reached"),
        )
