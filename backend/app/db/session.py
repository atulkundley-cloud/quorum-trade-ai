import ssl
from typing import Any, Dict, Generator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings

settings = get_settings()


def _prepare_db_url_and_args(raw_url: str) -> tuple[str, Dict[str, Any]]:
    url = raw_url.strip()
    if url.startswith("sqlite"):
        return url, {"check_same_thread": False, "timeout": 30}

    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+pg8000://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+pg8000://", 1)

    parsed = urlparse(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    sslmode = next((v.lower() for k, v in query_pairs if k.lower() == "sslmode"), "require")
    # pg8000 does not accept libpq query params like sslmode or channel_binding
    filtered = [(k, v) for k, v in query_pairs if k.lower() not in ("sslmode", "channel_binding")]
    clean_url = urlunparse(parsed._replace(query=urlencode(filtered)))

    connect_args: Dict[str, Any] = {}
    if sslmode != "disable":
        connect_args["ssl_context"] = ssl.create_default_context()
    return clean_url, connect_args


def build_sa_engine(raw_url: str):
    sa_url, connect_args = _prepare_db_url_and_args(raw_url)
    eng = create_engine(
        sa_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_recycle=300,
    )
    if sa_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA foreign_keys=ON")
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            cursor.close()
    return eng


# Pooled connection for application & worker queries
engine = build_sa_engine(settings.DATABASE_URL)
# Direct (unpooled) connection for schema creation & migrations per Neon best practices
migration_engine = build_sa_engine(settings.DATABASE_URL_UNPOOLED or settings.DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
