"""SQLite connection lifetime and atomic write transactions."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from flask import current_app, g

from .seed import seed_store_catalogue


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(
            current_app.config["DATABASE"], timeout=10, isolation_level=None
        )
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 10000")
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@contextmanager
def transaction():
    """Reserve the write lock before checking stock or a reservation state."""
    connection = get_db()
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def init_db():
    """Initialize only the store database. Older experience data stays separate."""
    connection = get_db()
    existing = connection.execute("PRAGMA table_info(reservations)").fetchall()
    if existing and "pickup_name" not in {column["name"] for column in existing}:
        raise RuntimeError("Point DATABASE at a separate BookBridge store database.")
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    connection.executescript(schema)
    with transaction() as connection:
        if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
            if current_app.config["SEED_STORE_CATALOG"] and not connection.execute(
                "SELECT 1 FROM books LIMIT 1"
            ).fetchone():
                seed_store_catalogue(connection, timestamp())
            connection.execute("PRAGMA user_version = 1")
