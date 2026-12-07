"""Browser-owned customer identities and private staff sessions."""

from hashlib import sha256
import hmac
import json
from pathlib import Path
import re
import secrets
import time

from flask import current_app, g, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, transaction


USERNAME = re.compile(r"[a-z0-9._-]{1,64}", re.ASCII)
STAFF_SESSION_SECONDS = 8 * 3600
LOGIN_WINDOW_SECONDS = 300
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))


def credential(username):
    path = current_app.config.get("ADMIN_CREDENTIALS")
    if not path or not USERNAME.fullmatch(username):
        return None
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = entries.get(username) if isinstance(entries, dict) else None
    if isinstance(value, str) and value.startswith(("scrypt:", "pbkdf2:")):
        return value
    return None


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def customer_identity():
    if "customer_id" not in session:
        session["customer_id"] = "guest:" + secrets.token_urlsafe(24)
        session.permanent = True
    return {"id": session["customer_id"], "role": "customer", "name": "Customer"}


def clear_role_session():
    # Keep the previous customer basket/receipts when switching to or from staff.
    customer_id = customer_identity()["id"]
    session.clear()
    session.permanent = True
    session["customer_id"] = customer_id
    session["csrf_token"] = secrets.token_urlsafe(32)


def load_identity():
    g.identity = customer_identity()
    ticket = session.get("staff_ticket")
    if ticket:
        record = get_db().execute(
            "SELECT username,credential_version FROM staff_sessions WHERE ticket=? AND expires>?",
            (digest(ticket), int(time.time())),
        ).fetchone()
        if record:
            username = record["username"]
            stored = credential(username)
            if stored and hmac.compare_digest(record["credential_version"], digest(stored)):
                g.identity = {"id": "staff:" + username, "role": "staff", "name": username}
                return
        close_staff_session()


def allow_login_attempt(username):
    """Reserve one attempt atomically against a source and account budget."""
    now = int(time.time())
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    peer = request.remote_addr or "unknown"
    peer_key = hmac.digest(secret, peer.encode("utf-8"), "sha256").hex()
    # Never trust a forwarding header supplied by the browser.
    limits = [("peer:" + peer_key, 12), ("account:" + digest(username), 8)]
    with transaction() as connection:
        connection.execute("DELETE FROM login_limits WHERE expires <= ?", (now,))
        for bucket, maximum in limits:
            row = connection.execute(
                "SELECT attempts FROM login_limits WHERE bucket=?", (bucket,)
            ).fetchone()
            if row and row["attempts"] >= maximum:
                return False
        for bucket, _ in limits:
            connection.execute(
                """INSERT INTO login_limits(bucket,attempts,expires) VALUES (?,1,?)
                   ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1""",
                (bucket, now + LOGIN_WINDOW_SECONDS),
            )
        return True


def open_staff_session(username, password):
    stored = credential(username)
    try:
        valid = check_password_hash(stored or DUMMY_HASH, password)
    except (ValueError, TypeError):
        valid = False
    if not valid or not stored:
        return False
    now = int(time.time())
    ticket = secrets.token_urlsafe(32)
    identity = {"id": "staff:" + username, "role": "staff", "name": username}
    with transaction() as connection:
        connection.execute("DELETE FROM staff_sessions WHERE expires <= ?", (now,))
        if session.get("staff_ticket"):
            connection.execute("DELETE FROM staff_sessions WHERE ticket=?", (digest(session["staff_ticket"]),))
        connection.execute(
            "INSERT OR IGNORE INTO identities (id, name, role) VALUES (:id,:name,:role)", identity
        )
        connection.execute(
            "INSERT INTO staff_sessions(ticket,username,credential_version,expires) VALUES (?,?,?,?)",
            (digest(ticket), username, digest(stored), now + STAFF_SESSION_SECONDS),
        )
    clear_role_session()
    session["staff_ticket"] = ticket
    g.identity = identity
    return True


def close_staff_session():
    if session.get("staff_ticket"):
        get_db().execute(
            "DELETE FROM staff_sessions WHERE ticket=?", (digest(session["staff_ticket"]),)
        )
    clear_role_session()
    g.identity = customer_identity()
