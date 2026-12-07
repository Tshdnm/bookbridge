"""Prepare the bookstore's private data directory and signing key."""
import json
import os
from pathlib import Path
import secrets
import tempfile

DATA = Path.home() / ".bookbridge-store"
SESSION_KEY = DATA / "session-key.txt"
STAFF_FILE = Path.home() / ".bookbridge-public" / "staff-users.json"


def prepare():
    accounts = json.loads(STAFF_FILE.read_text(encoding="utf-8"))
    if not accounts.get("owner"):
        raise ValueError("The existing owner's staff registry must be available.")
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (DATA / ".setup.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if not SESSION_KEY.exists():
            with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as staging:
                staged = Path(staging.name)
                staging.write((secrets.token_urlsafe(48) + "\n").encode("ascii"))
            try:
                os.replace(staged, SESSION_KEY)
            finally:
                staged.unlink(missing_ok=True)
    print("Store data directory ready. Existing owner credentials will be used.")


if __name__ == "__main__":
    prepare()
