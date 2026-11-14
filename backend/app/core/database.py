from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def _engine_kwargs(url: str) -> dict:
    if url.startswith("sqlite"):
        # Sync engine kwargs remain unchanged for legacy usage
        sync_kwargs = {"connect_args": {"check_same_thread": False}}
    else:
        sync_kwargs = {"pool_pre_ping": True}
    # Async engine uses asyncpg or aiosqlite equivalents
    if url.startswith("postgresql"):
        async_url = url.replace("postgresql", "postgresql+asyncpg")
    elif url.startswith("sqlite"):
        async_url = url.replace("sqlite", "sqlite+aiosqlite")
    else:
        async_url = url
    return {
        "sync_url": url,
        "async_url": async_url,
        "sync_kwargs": sync_kwargs,
    }

# --- sync engine (kept for existing sync routes) ---
engine_kwargs = _engine_kwargs(settings.database_url)
engine = create_engine(engine_kwargs["sync_url"], **engine_kwargs["sync_kwargs"])
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# --- async engine ---
async_engine = create_async_engine(engine_kwargs["async_url"], future=True, echo=False)
AsyncSessionLocal = async_sessionmaker(bind=async_engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Legacy sync DB dependency (unchanged)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def get_async_db() -> AsyncSession:
    """Async DB dependency – to be used with async routes.
    Caller must ``await`` the yielded session and close it when done.
    """
    async with AsyncSessionLocal() as session:
        yield session
