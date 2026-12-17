from collections.abc import Generator
from urllib.parse import parse_qsl
from uuid import UUID

from sqlalchemy import URL, create_engine, event, make_url, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def _normalize_database_url(raw_url: str) -> str | URL:
    """Ensure postgresql:// uses psycopg v3 and safely parse passwords containing '@'."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]

    if url.startswith("postgresql+psycopg://"):
        try:
            parsed = make_url(url)
            if parsed.host and "supabase.co" in parsed.host and "sslmode" not in parsed.query:
                parsed = parsed.update_query_dict({"sslmode": "require"})
            return parsed
        except Exception:
            pass
        rest = url[len("postgresql+psycopg://"):]
        if "@" in rest:
            userinfo, host_and_path = rest.rsplit("@", 1)
            username, _, password = userinfo.partition(":")
            host_port, _, path_and_query = host_and_path.partition("/")
            db_name, _, query_str = path_and_query.partition("?")
            host, _, port_str = host_port.partition(":")
            query = dict(parse_qsl(query_str)) if query_str else {}
            if "sslmode" not in query and "supabase.co" in host:
                query["sslmode"] = "require"
            return URL.create(
                drivername="postgresql+psycopg",
                username=username or None,
                password=password or None,
                host=host or None,
                port=int(port_str) if port_str.isdigit() else None,
                database=db_name or "postgres",
                query=query,
            )
    return url


def _build_engine():
    url = _normalize_database_url(settings.DATABASE_URL)
    connect_args = {}
    if isinstance(url, str) and url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@event.listens_for(SessionLocal, "after_begin")
def _apply_rls_on_transaction_begin(session: Session, transaction, connection) -> None:
    """Re-apply transaction-local app.current_user_id whenever a transaction begins."""
    uid = session.info.get("rls_user_id")
    if uid and connection.dialect.name == "postgresql":
        connection.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(uid)},
        )


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session per request and clear RLS context on close."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.info.pop("rls_user_id", None)
        db.close()


def set_rls_user(db: Session, user_id: UUID) -> None:
    """Bind current_user_id in PostgreSQL transaction-local config for Row Level Security."""
    db.info["rls_user_id"] = str(user_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(user_id)},
        )
