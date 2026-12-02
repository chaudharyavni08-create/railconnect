from contextlib import contextmanager
from typing import Generator

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings


def build_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy/SQLModel engine configured for SQLite concurrency."""
    url = database_url or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    eng = create_engine(url, echo=False, connect_args=connect_args)

    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.close()

    return eng


engine = build_engine()


def init_db(target_engine: Engine | None = None) -> None:
    """Create all database tables if they do not already exist."""
    import app.models  # noqa: F401  Ensure all SQLModel tables are registered

    SQLModel.metadata.create_all(target_engine or engine)


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency providing a database session."""
    with Session(engine) as session:
        yield session


@contextmanager
def immediate_write_session(session: Session) -> Generator[Session, None, None]:
    """
    Execute a SQLite write transaction using BEGIN IMMEDIATE so concurrent
    booking/cancellation/reset requests serialize cleanly at lock acquisition.
    """
    if session.in_transaction():
        # Close any prior implicit read-only transaction (e.g. from auth dependencies)
        session.rollback()

    bind = session.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    if is_sqlite:
        conn = session.connection()
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
