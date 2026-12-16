"""SQLAlchemy engine, session factory, database health check, and table initialization."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config.settings import settings

REPO_ROOT = Path(__file__).resolve().parents[2]


class Base(DeclarativeBase):
    """Base declarative class for TokenMinimizer ORM models."""


def resolve_database_url(raw_url: str | None = None) -> str:
    """Resolve DATABASE_URL consistently relative to the repository root for default SQLite."""
    url = raw_url or settings.DATABASE_URL
    if url == "sqlite:///./state/finops.db":
        db_path = REPO_ROOT / "state" / "finops.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path.as_posix()}"
    if url.startswith("sqlite:///") and not url.endswith(":memory:"):
        file_part = url.removeprefix("sqlite:///")
        Path(file_part).parent.mkdir(parents=True, exist_ok=True)
    return url


def build_engine(database_url: str | None = None):
    """Create a SQLAlchemy Engine with SQLite-safe connection arguments."""
    url = resolve_database_url(database_url)
    kwargs: dict[str, object] = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    """Create persistence tables if they do not yet exist."""
    import backend.db.models  # noqa: F401

    Base.metadata.create_all(bind=target_engine or engine)


def check_db_health(target_engine=None) -> bool:
    """Return True if the configured database responds to a trivial SELECT 1."""
    try:
        with (target_engine or engine).connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session for FastAPI dependency injection."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
