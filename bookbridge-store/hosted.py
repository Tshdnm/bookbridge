"""WSGI application for the bookstore reservation service."""
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT / "runtime"))

from bookbridge import create_app
from prepare import DATA, SESSION_KEY, STAFF_FILE


def build_application():
    secret = SESSION_KEY.read_text(encoding="ascii").strip()
    if len(secret) < 32 or not STAFF_FILE.is_file():
        raise RuntimeError("Run prepare.py for the public site before starting its web worker.")
    return create_app({
        "DATABASE": str(DATA / "bookbridge.sqlite"),
        "ADMIN_CREDENTIALS": str(STAFF_FILE),
        "SECRET_KEY": secret,
        "SEED_STORE_CATALOG": True,
        "SESSION_COOKIE_NAME": "__Host-bookbridge_store",
        "SESSION_COOKIE_PATH": "/",
        "SESSION_COOKIE_SECURE": True,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_REFRESH_EACH_REQUEST": False,
    })
