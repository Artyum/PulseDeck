from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

engine: Engine
SessionLocal: sessionmaker[Session]


def _engine_kwargs(url: str) -> dict[str, object]:
    kwargs: dict[str, object] = {"echo": False}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs.update(pool_size=10, max_overflow=20, pool_pre_ping=True)
    return kwargs


def configure_engine(url: str | None = None) -> None:
    global engine, SessionLocal
    db_url = url or get_settings().database_url
    previous = globals().get("engine")
    if previous is not None:
        previous.dispose()
    engine = create_engine(db_url, **_engine_kwargs(db_url))
    SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, class_=Session
    )


configure_engine()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
