"""Zależności autoryzacyjne — sesja użytkownika."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.middleware.session_sliding import SESSION_ACTIVITY_KEY, SESSION_STARTED_KEY
from app.models.enums import UserRole
from app.models.user import User
from app.utils.i18n import LANG_STORAGE_KEY, available_lang_ids, resolve_lang, t
from app.utils.urls import default_feed_path, normalize_project_key, validate_feed_path

SESSION_USER_ID_KEY = "user_id"
SESSION_AUTH_EPOCH_KEY = "auth_epoch"
SESSION_LAST_PROJECT_KEY = "last_project_key"
SESSION_LAST_FEED_BY_PROJECT = "last_feed_by_project"

DbSession = Annotated[Session, Depends(get_db)]


def set_user_session(request: Request, user: User) -> None:
    now = int(time.time())
    request.session[SESSION_USER_ID_KEY] = str(user.id)
    request.session[SESSION_AUTH_EPOCH_KEY] = int(user.auth_epoch or 0)
    request.session[SESSION_ACTIVITY_KEY] = now
    request.session[SESSION_STARTED_KEY] = now


def clear_user_session(
    request: Request, *, preserve_last_project: bool = False
) -> None:
    last = get_last_project_key(request) if preserve_last_project else None
    request.session.clear()
    if last:
        request.session[SESSION_LAST_PROJECT_KEY] = last


def set_last_project_key(request: Request, key: str) -> None:
    clean = normalize_project_key(key)
    if clean:
        request.session[SESSION_LAST_PROJECT_KEY] = clean


def get_last_project_key(request: Request) -> str | None:
    raw = request.session.get(SESSION_LAST_PROJECT_KEY)
    if not raw:
        return None
    return normalize_project_key(str(raw)) or None


def set_last_feed(request: Request, key: str, path: str) -> None:
    clean = normalize_project_key(key)
    validated = validate_feed_path(path, clean)
    if not clean or not validated:
        return
    feeds = request.session.get(SESSION_LAST_FEED_BY_PROJECT)
    if not isinstance(feeds, dict):
        feeds = {}
    else:
        feeds = dict(feeds)
    feeds[clean] = validated
    request.session[SESSION_LAST_FEED_BY_PROJECT] = feeds


def get_last_feed(request: Request, key: str) -> str | None:
    clean = normalize_project_key(key)
    if not clean:
        return None
    feeds = request.session.get(SESSION_LAST_FEED_BY_PROJECT)
    if not isinstance(feeds, dict):
        return None
    raw = feeds.get(clean)
    if not isinstance(raw, str):
        return None
    return validate_feed_path(raw, clean)


def resolve_last_feed_url(request: Request, key: str) -> str:
    return get_last_feed(request, key) or default_feed_path(key)


def get_optional_user_id(request: Request) -> int | None:
    raw = request.session.get(SESSION_USER_ID_KEY)
    if not raw:
        return None
    try:
        return int(str(raw))
    except (ValueError, TypeError):
        return None


def get_optional_user(request: Request, db: DbSession) -> User | None:
    user_id = get_optional_user_id(request)
    if not user_id:
        return None
    user = db.get(User, user_id)
    if not user:
        clear_user_session(request)
        return None
    if not user.is_active:
        clear_user_session(request)
        return None
    if user.activated_at is None:
        clear_user_session(request)
        return None
    session_epoch = request.session.get(SESSION_AUTH_EPOCH_KEY)
    try:
        session_epoch_int = int(session_epoch) if session_epoch is not None else 0
    except (TypeError, ValueError):
        session_epoch_int = -1
    if session_epoch_int != int(user.auth_epoch or 0):
        clear_user_session(request)
        return None
    return user


def require_user(request: Request, db: DbSession) -> User:
    user = get_optional_user(request, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=t(resolve_lang(request), "messages.http.login_required"),
        )
    if not get_settings().demo_mode:
        cookie = (request.cookies.get(LANG_STORAGE_KEY) or "").strip().lower()
        if cookie in available_lang_ids() and cookie != user.ui_lang:
            from app.services import auth as auth_service

            auth_service.update_ui_lang(db, user, cookie)
    return user


def require_admin(
    request: Request, user: Annotated[User, Depends(require_user)]
) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=t(resolve_lang(request), "messages.http.admin_required"),
        )
    return user


CurrentUser = Annotated[User, Depends(require_user)]
AdminUser = Annotated[User, Depends(require_admin)]
