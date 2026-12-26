"""SQLAlchemy engine + scoped session (works with SQLite and PostgreSQL).

Usage:
    init_engine(url)        # once at start-up (Flask factory, scripts, tests)
    db = get_session()      # request-scoped session
    with session_scope() as db: ...   # scripts / background work (commit or rollback)
"""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

_engine = None
_Session = None


def init_engine(url: str, echo: bool = False):
    """(Re)create the global engine. Safe to call again (tests switch databases)."""
    global _engine, _Session
    if _Session is not None:
        _Session.remove()
    if _engine is not None:
        _engine.dispose()
    kwargs = {"echo": echo, "future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    _engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # FK enforcement is OFF by default in SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    _Session = scoped_session(sessionmaker(bind=_engine, expire_on_commit=False, future=True))
    return _engine


def get_engine():
    if _engine is None:
        raise RuntimeError("Database engine not initialised - call init_engine() first")
    return _engine


def get_session():
    if _Session is None:
        raise RuntimeError("Database engine not initialised - call init_engine() first")
    return _Session()


def remove_session():
    if _Session is not None:
        _Session.remove()


@contextmanager
def session_scope():
    """Transactional scope for scripts/agents running outside a request."""
    db = get_session()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
