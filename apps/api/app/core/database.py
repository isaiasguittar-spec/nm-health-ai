from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


def _prepare_sqlite_dir(url: str) -> None:
    if url.startswith("sqlite:///"):
        db_path = Path(url.replace("sqlite:///", "", 1))
        db_path.parent.mkdir(parents=True, exist_ok=True)


_prepare_sqlite_dir(settings.database_url)

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    future=True,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def set_tenant_rls_context(db: Session, clinic_id: str) -> None:
    """Apply PostgreSQL Row-Level Security tenant context when running on Postgres."""
    if engine.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_clinic_id', :clinic_id, true)"),
            {"clinic_id": clinic_id},
        )


def ensure_schema_columns() -> None:
    """Idempotent additive column sync for existing SQLite and PostgreSQL databases."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        if "users" in tables:
            cols = {c["name"] for c in inspector.get_columns("users")}
            if "mfa_enrolled" not in cols:
                if engine.dialect.name == "postgresql":
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enrolled BOOLEAN NOT NULL DEFAULT FALSE")
                    )
                else:
                    conn.execute(text("ALTER TABLE users ADD COLUMN mfa_enrolled BOOLEAN NOT NULL DEFAULT 0"))
            if "active" not in cols:
                if engine.dialect.name == "postgresql":
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE")
                    )
                else:
                    conn.execute(text("ALTER TABLE users ADD COLUMN active BOOLEAN NOT NULL DEFAULT 1"))
        if "whatsapp_channels" in tables:
            wcols = {c["name"] for c in inspector.get_columns("whatsapp_channels")}
            if "access_token" not in wcols:
                if engine.dialect.name == "postgresql":
                    conn.execute(
                        text("ALTER TABLE whatsapp_channels ADD COLUMN IF NOT EXISTS access_token TEXT")
                    )
                else:
                    conn.execute(text("ALTER TABLE whatsapp_channels ADD COLUMN access_token TEXT"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
