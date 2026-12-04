from collections.abc import AsyncIterator, Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def _build_async_url(url: str) -> str:
    """Ensure the URL uses an async driver (aiosqlite for sqlite, psycopg 3 for postgresql)."""
    u = make_url(url)
    if u.drivername == "sqlite":
        return str(u.set(drivername="sqlite+aiosqlite"))
    elif u.drivername == "postgresql":
        return str(u.set(drivername="postgresql+psycopg"))
    return str(u)


def _engine_kwargs(url: str) -> dict:
    if url.startswith("sqlite"):
        sync_kwargs = {"connect_args": {"check_same_thread": False}}
        async_kwargs = {}
    else:
        pool_kwargs = {
            "pool_pre_ping": True,
            "pool_size": settings.db_pool_size,
            "max_overflow": settings.db_max_overflow,
            "pool_timeout": settings.db_pool_timeout,
            "pool_recycle": settings.db_pool_recycle,
        }
        sync_kwargs = dict(pool_kwargs)
        async_kwargs = dict(pool_kwargs)
    return {
        "sync_url": url,
        "async_url": _build_async_url(url),
        "sync_kwargs": sync_kwargs,
        "async_kwargs": async_kwargs,
    }


# --- sync engine (kept for existing sync routes) ---
engine_kwargs = _engine_kwargs(settings.database_url)
engine = create_engine(engine_kwargs["sync_url"], **engine_kwargs["sync_kwargs"])
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# --- async engine ---
async_engine = create_async_engine(engine_kwargs["async_url"], future=True, echo=False, **engine_kwargs["async_kwargs"])
AsyncSessionLocal = async_sessionmaker(bind=async_engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Legacy sync DB dependency (unchanged)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def get_async_db() -> AsyncIterator[AsyncSession]:
    """Async DB dependency for async routes."""
    async with AsyncSessionLocal() as session:
        yield session

