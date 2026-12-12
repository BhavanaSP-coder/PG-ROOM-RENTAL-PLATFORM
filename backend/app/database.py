"""
database.py - the database connection.

SQLite (one file) is used while learning and testing; PostgreSQL can be used
later by changing DATABASE_URL in backend/.env.

SQLite notes:
- Foreign keys are switched on for every connection.
- Transactions are started by us (not by the Python driver), so a write that
  must not race with another write can start with BEGIN IMMEDIATE. That takes
  the database's write lock before anything is read, so two approvals for the
  same bed are handled one after the other (see services/availability.py).
- Every request that can change data (POST, PUT, PATCH, DELETE) gets a session
  whose transactions all start with BEGIN IMMEDIATE. Without that, two writes
  at the same moment fail at once with "database is locked": SQLite cannot
  turn a read transaction into a write one after another writer has
  committed. With it, the second write simply waits its turn (up to 30 s).
  Reads (GET) never wait for writes.
"""
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True)

    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):
        # Let SQLAlchemy (the "begin" listener below) decide when transactions start.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA busy_timeout = 30000")
        if ":memory:" not in url:
            cursor.execute("PRAGMA journal_mode = WAL")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        if conn.get_execution_options().get("sqlite_immediate"):
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            conn.exec_driver_sql("BEGIN")

    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
# Same database; every transaction starts with BEGIN IMMEDIATE on SQLite (no effect elsewhere).
WriteSessionLocal = sessionmaker(
    bind=engine.execution_options(sqlite_immediate=True), autoflush=False, expire_on_commit=False
)


def get_db(request: Request) -> Iterator[Session]:
    db = WriteSessionLocal() if request.method in UNSAFE_METHODS else SessionLocal()
    try:
        yield db
    finally:
        db.close()


def begin_write_transaction(db: Session) -> None:
    """End whatever the session was doing and start a transaction that holds the write lock.

    On SQLite this is BEGIN IMMEDIATE. On other databases it starts a normal
    transaction; callers also lock the rows they care about with SELECT ... FOR UPDATE.
    """
    db.commit()
    db.expire_all()  # re-read every row inside the locked transaction, never from the session's cache
    if db.get_bind().dialect.name == "sqlite":
        db.connection(execution_options={"sqlite_immediate": True})
