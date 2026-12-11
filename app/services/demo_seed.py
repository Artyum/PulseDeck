from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings, resolve_upload_dir
from app.db.base import Base
from app.models.enums import (
    ProjectMemberRole,
    TicketPriority,
    TicketStatus,
    TicketType,
    UserRole,
)
from app.models.ticket import Ticket
from app.models.user import User
from app.services import auth as auth_service
from app.services import projects as project_service
from app.services import tickets as ticket_service
from app.services.portal_settings import (
    ensure_portal_settings_seed,
    invalidate_cache,
)

logger = logging.getLogger("pulsedeck.demo")

_LANG = "en"


def _password() -> str:
    return get_settings().admin_password


def _make_user(
    db: Session,
    *,
    email: str,
    first: str,
    last: str,
    role: UserRole,
    project_ids: list[int] | None = None,
) -> User:
    user = auth_service.create_user(
        db,
        first_name=first,
        last_name=last,
        email=email,
        role=role,
        project_ids=project_ids or [],
        lang=_LANG,
        ui_lang=_LANG,
        activate=True,
    )
    auth_service.set_password(user, _password())
    db.commit()
    db.refresh(user)
    return user


def _staff_on(db: Session, project_id: int, user_id: int) -> None:
    project_service.set_member_role(
        db, project_id, user_id, ProjectMemberRole.STAFF, lang=_LANG
    )


def seed_demo(db: Session) -> None:
    existing = db.scalar(select(func.count()).select_from(User)) or 0
    if existing:
        logger.info("Demo seed skipped — %s user(s) already exist", existing)
        return
    settings = get_settings()
    email = (settings.admin_email or "").strip().lower()
    password = settings.admin_password or ""
    if not email or not password:
        logger.error("ENVIRONMENT=demo seed requires ADMIN_EMAIL and ADMIN_PASSWORD")
        return

    admin = _make_user(
        db,
        email=email,
        first=settings.admin_first_name or "Alex",
        last=settings.admin_last_name or "Rivera",
        role=UserRole.ADMIN,
    )
    web = project_service.create_project(
        db,
        "Marketing website",
        "WEB",
        "Public marketing site and CMS.",
        initial_staff_ids=[admin.id],
        lang=_LANG,
    )
    app = project_service.create_project(
        db,
        "Mobile app",
        "APP",
        "iOS and Android client.",
        initial_staff_ids=[admin.id],
        lang=_LANG,
    )
    it = project_service.create_project(
        db,
        "Internal IT",
        "IT",
        "Workstations, access, and office tools.",
        initial_staff_ids=[admin.id],
        lang=_LANG,
    )

    jordan = _make_user(
        db,
        email="jordan.lee@demo.pulsedeck.test",
        first="Jordan",
        last="Lee",
        role=UserRole.USER,
        project_ids=[web.id, app.id, it.id],
    )
    sam = _make_user(
        db,
        email="sam.patel@demo.pulsedeck.test",
        first="Sam",
        last="Patel",
        role=UserRole.USER,
        project_ids=[web.id, app.id, it.id],
    )
    riley = _make_user(
        db,
        email="riley.chen@demo.pulsedeck.test",
        first="Riley",
        last="Chen",
        role=UserRole.USER,
        project_ids=[it.id, web.id, app.id],
    )
    for pid in (web.id, app.id, it.id):
        _staff_on(db, pid, jordan.id)

    specs: list[tuple] = [
        (
            web,
            sam,
            "Homepage hero image is cropped on mobile",
            "On phones the hero image is cut off on the right. Desktop looks fine.",
            TicketType.BUG,
            TicketPriority.HIGH,
            TicketStatus.IN_PROGRESS,
            jordan,
            ["css", "mobile"],
            [
                (sam, "Screenshot attached in the description — iPhone 15, Safari."),
                (jordan, "Reproduced. Checking the hero breakpoint next."),
            ],
        ),
        (
            web,
            riley,
            "Add a pricing FAQ section",
            "Sales asked for a short FAQ under the pricing table before the next campaign.",
            TicketType.CHANGE,
            TicketPriority.NORMAL,
            TicketStatus.NEW,
            None,
            ["content"],
            [],
        ),
        (
            web,
            sam,
            "Contact form sends twice",
            "Submitting the contact form sometimes creates two tickets in the inbox.",
            TicketType.BUG,
            TicketPriority.HIGH,
            TicketStatus.WAITING_ON_CLIENT,
            jordan,
            ["forms"],
            [
                (jordan, "Can you confirm the browser and whether you double-clicked?"),
                (sam, "Chrome 131, single click. Happened twice this morning."),
            ],
        ),
        (
            app,
            sam,
            "Login screen keyboard covers the submit button",
            "On smaller Android phones the keyboard hides Sign in. Users cannot tap it.",
            TicketType.BUG,
            TicketPriority.HIGH,
            TicketStatus.IN_PROGRESS,
            jordan,
            ["android", "ux"],
            [(jordan, "Scrolling the form into view on focus. Build later today.")],
        ),
        (
            app,
            riley,
            "How do I switch the app language?",
            "I only see English. Is there a language switch in settings?",
            TicketType.QUESTION,
            TicketPriority.LOW,
            TicketStatus.DONE,
            admin,
            ["i18n"],
            [
                (riley, "Found it, thanks."),
                (admin, "Profile → Language. Closing this out."),
            ],
        ),
        (
            app,
            sam,
            "Push notification for ticket replies",
            "We want a push when a staff member replies, not only email.",
            TicketType.CHANGE,
            TicketPriority.NORMAL,
            TicketStatus.NEW,
            None,
            ["notifications"],
            [],
        ),
        (
            app,
            jordan,
            "Release 2.4 checklist",
            "QA pass, store screenshots, and freeze strings for 2.4.",
            TicketType.TASK,
            TicketPriority.NORMAL,
            TicketStatus.IN_PROGRESS,
            jordan,
            ["release"],
            [(admin, "Store listing copy is ready. Waiting on QA.")],
        ),
        (
            it,
            riley,
            "Cannot connect to the office VPN",
            "Laptop shows a TLS error after the certificate rotation last night.",
            TicketType.BUG,
            TicketPriority.HIGH,
            TicketStatus.IN_PROGRESS,
            jordan,
            ["vpn"],
            [
                (riley, "macOS 15, official client. Error: handshake failure."),
                (jordan, "New profile is in the wiki. Try importing it and reconnect."),
            ],
        ),
        (
            it,
            riley,
            "New laptop for the design hire",
            "Need a 14-inch machine, local admin, and Adobe access by Monday.",
            TicketType.TASK,
            TicketPriority.NORMAL,
            TicketStatus.NEW,
            admin,
            ["hardware"],
            [],
        ),
        (
            it,
            sam,
            "Shared drive folder for Q1 invoices",
            "Finance needs a folder that only they and accounting can open.",
            TicketType.CHANGE,
            TicketPriority.LOW,
            TicketStatus.DONE,
            jordan,
            ["access"],
            [(jordan, "Folder created. Permissions match the request.")],
        ),
    ]

    for (
        project,
        author,
        title,
        description,
        ttype,
        priority,
        status,
        assignee,
        tags,
        comments,
    ) in specs:
        ticket = ticket_service.create_ticket(
            db,
            project_id=project.id,
            author=author,
            title=title,
            description=description,
            ticket_type=ttype,
            priority=priority,
            lang=_LANG,
        )
        actor = assignee or admin
        if assignee is not None:
            ticket = ticket_service.assign_ticket(
                db, ticket, actor, assignee.id, lang=_LANG
            )
        for tag in tags:
            ticket = ticket_service.add_ticket_tag(db, ticket, actor, tag, lang=_LANG)
        for idx, (commenter, body) in enumerate(comments):
            ticket = ticket_service.get_ticket(db, ticket.id) or ticket
            allowed = ticket_service.reply_status_options(db, commenter, ticket)
            if idx == len(comments) - 1 and status in allowed:
                reply = status
            elif ticket.status in allowed:
                reply = ticket.status
            else:
                reply = allowed[0]
            ticket_service.add_comment(
                db,
                ticket,
                commenter,
                body,
                reply_status=reply,
                lang=_LANG,
            )
        ticket = ticket_service.get_ticket(db, ticket.id) or ticket
        if not comments and status != TicketStatus.NEW:
            allowed = ticket_service.reply_status_options(db, actor, ticket)
            reply = status if status in allowed else allowed[0]
            ticket_service.add_comment(
                db,
                ticket,
                actor,
                "Status updated.",
                reply_status=reply,
                lang=_LANG,
            )

    count = db.scalar(select(func.count()).select_from(Ticket)) or 0
    logger.info("Demo seed done users=%s tickets=%s", 4, count)


def wipe_upload_dir() -> None:
    root = resolve_upload_dir()
    logger.info("Wiping upload dir %s", root)
    for child in root.iterdir():
        if child.name == ".gitkeep":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def truncate_app_tables(db: Session) -> None:
    tables = list(Base.metadata.sorted_tables)
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    if dialect == "postgresql":
        names = ", ".join(f'"{table.name}"' for table in tables)
        db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    else:
        db.execute(text("PRAGMA foreign_keys=OFF"))
        for table in reversed(tables):
            db.execute(table.delete())
        db.execute(text("PRAGMA foreign_keys=ON"))
    db.commit()
    invalidate_cache()


def reset_demo() -> None:
    from app.db.session import SessionLocal

    logger.info("Demo reset starting")
    wipe_upload_dir()
    db = SessionLocal()
    try:
        truncate_app_tables(db)
        ensure_portal_settings_seed(db)
        seed_demo(db)
        logger.info("Demo reset finished")
    except Exception:
        logger.exception("Demo reset failed")
        raise
    finally:
        db.close()


def seconds_until_daily_reset(now: datetime | None = None, *, hour: int = 3) -> float:
    local = now or datetime.now().astimezone()
    if local.tzinfo is None:
        local = local.astimezone()
    target = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if local >= target:
        target += timedelta(days=1)
    return max(1.0, (target - local).total_seconds())
