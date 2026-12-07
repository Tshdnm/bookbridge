"""BookBridge customer reservations and staff inventory management."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
import hmac
from pathlib import Path
import secrets
import sqlite3
import time
from uuid import uuid4

from flask import Flask, current_app, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from .db import close_db, get_db, init_db, timestamp, transaction
from .accounts import allow_login_attempt, close_staff_session, load_identity, open_staff_session


REQUESTED = "Requested"
READY = "Ready"
COMPLETED = "Completed"
CANCELLED = "Cancelled"
UNAVAILABLE = "Unavailable"
STATUSES = (REQUESTED, READY, COMPLETED, CANCELLED, UNAVAILABLE)
MAX_QUANTITY = 1_000_000
MAX_PRICE_CENTS = 1_000_000_00


class APIError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise APIError("Send a JSON object with the required fields.")
    return value


def required_text(value, label, maximum=200):
    if not isinstance(value, str) or not value.strip():
        raise APIError(f"{label} is required.")
    value = value.strip()
    if len(value) > maximum:
        raise APIError(f"{label} must contain at most {maximum} characters.")
    return value


def optional_author(value):
    if value is None or isinstance(value, str) and not value.strip():
        return ""
    return required_text(value, "Author")


def integer(value, label, minimum=1):
    # JSON 2.0 and True are not accepted as integer quantity inputs.
    if type(value) is not int or not minimum <= value <= MAX_QUANTITY:
        raise APIError(
            f"{label} must be a whole number from {minimum} to {MAX_QUANTITY}."
        )
    return value


def price_cents(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise APIError("Price must be a non-negative amount with at most two decimals.")
    try:
        price = Decimal(str(value).strip())
        if (
            not price.is_finite()
            or price < 0
            or price.as_tuple().exponent < -2
            or price > Decimal(MAX_PRICE_CENTS) / 100
        ):
            raise InvalidOperation
        return int(price * 100)
    except (InvalidOperation, ValueError, OverflowError):
        raise APIError("Price must be from 0 to 1,000,000 with at most two decimals.") from None


def listed_value(value):
    if type(value) is not bool:
        raise APIError("Listing state must be true or false.")
    return int(value)


def require_role(role):
    def decorator(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            if g.identity["role"] != role:
                raise APIError(f"This action is available to {role} identities only.", 403)
            return function(*args, **kwargs)

        return guarded

    return decorator


def book_record(book_id, connection=None):
    connection = connection or get_db()
    row = connection.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if row is None:
        raise APIError("Book not found.", 404)
    result = dict(row)
    result["is_listed"] = bool(result["is_listed"])
    return result


RESERVATION_SELECT = """
    SELECT r.*, b.title, b.author, r.pickup_name AS customer_name
    FROM reservations AS r
    JOIN books AS b ON b.id = r.book_id
"""


def pickup_code(reference):
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode("utf-8")
    digest = hmac.digest(key, b"bookbridge:store:pickup:v1:" + reference.encode("ascii"), "sha256")
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


def reservation_payload(row):
    result = dict(row)
    result.pop("request_key", None)
    if g.identity["role"] == "customer" and g.identity["id"] == result["customer_id"]:
        result["pickup_code"] = pickup_code(result["reference"])
    return result


def reservation_record(reservation_id, connection=None):
    connection = connection or get_db()
    row = connection.execute(
        RESERVATION_SELECT + " WHERE r.id = ?", (reservation_id,)
    ).fetchone()
    if row is None:
        raise APIError("Reservation not found.", 404)
    return reservation_payload(row)


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "bookbridge-store.sqlite"),
        ADMIN_CREDENTIALS=None,
        SEED_STORE_CATALOG=False,
        SESSION_COOKIE_NAME="bookbridge_store",
        PERMANENT_SESSION_LIFETIME=timedelta(days=180),
        SESSION_REFRESH_EACH_REQUEST=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        secret_path = Path(app.instance_path) / "session-secret.txt"
        try:
            with secret_path.open("x", encoding="ascii") as secret_file:
                secret_file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        app.config["SECRET_KEY"] = secret_path.read_text(encoding="ascii").strip()

    database = app.config["DATABASE"]
    if str(database) != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    @app.before_request
    def load_identity_and_check_csrf():
        if request.endpoint == "static":
            return
        load_identity()
        if request.path.startswith("/api/") and request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            supplied = request.headers.get("X-CSRF-Token", "")
            expected = session.get("csrf_token", "")
            if not expected or not supplied.isascii() or not hmac.compare_digest(supplied, expected):
                raise APIError("Session token is missing or expired. Refresh the page and try again.", 403)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        if request.path.startswith("/api/") or request.path in {"/", "/staff"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(APIError)
    def api_error(error):
        return jsonify(error=error.message), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.exception("Database operation failed")
        return jsonify(error="The local data could not be saved. Please retry the action."), 503

    @app.get("/")
    def index():
        if g.identity["role"] == "staff":
            return redirect(url_for("staff"))
        return render_template("index.html", staff_view=False)

    @app.get("/staff")
    def staff():
        if g.identity["role"] == "staff":
            return render_template("index.html", staff_view=True)
        return render_template("staff_login.html")

    def session_response():
        if not session.get("csrf_token"):
            session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify(identity=g.identity, csrf_token=session["csrf_token"])

    @app.get("/api/session")
    def read_session():
        return session_response()

    @app.post("/api/staff/login")
    def staff_login():
        data = body()
        username = required_text(data.get("username"), "Username", 64).lower()
        password = data.get("password")
        if not isinstance(password, str) or not 1 <= len(password) <= 512:
            raise APIError("Invalid username or password.", 401)
        if not allow_login_attempt(username):
            raise APIError("Too many sign-in attempts. Try again in five minutes.", 429)
        if not open_staff_session(username, password):
            raise APIError("Invalid username or password.", 401)
        return session_response()

    @app.post("/api/staff/logout")
    def staff_logout():
        close_staff_session()
        return session_response()

    @app.get("/api/books")
    def list_books():
        show_unlisted = request.args.get("show_unlisted") == "1"
        if show_unlisted and (not g.identity or g.identity["role"] != "staff"):
            raise APIError("Only staff may view unlisted catalogue records.", 403)
        conditions, values = [], []
        if not show_unlisted:
            conditions.append("is_listed = 1")
        keyword = request.args.get("q", "").strip()
        category = request.args.get("category", "").strip()
        if len(keyword) > 200 or len(category) > 100:
            raise APIError("Search terms are too long.")
        if keyword:
            # Escape SQL wildcard characters so a keyword is searched literally.
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append("(title LIKE ? ESCAPE '\\' OR author LIKE ? ESCAPE '\\' OR barcode = ?)")
            values.extend([f"%{escaped}%", f"%{escaped}%", keyword])
        if category:
            conditions.append("category = ?")
            values.append(category)
        sorting = {
            "title": "title COLLATE NOCASE, id",
            "price_asc": "price_cents ASC, id",
            "price_desc": "price_cents DESC, id",
        }
        sort = request.args.get("sort", "title")
        if sort not in sorting:
            raise APIError("Sort must be title, price_asc or price_desc.")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        query = "SELECT * FROM books" + where + " ORDER BY " + sorting[sort]
        paging = {}
        category_where = "" if show_unlisted else " WHERE is_listed = 1"
        # A simultaneous listing change must not split the count and rows across snapshots.
        with get_db() as db:
            db.execute("BEGIN")
            if "page" in request.args or "page_size" in request.args:
                try:
                    page = int(request.args.get("page", "1"))
                    page_size = int(request.args.get("page_size", "24"))
                except ValueError:
                    raise APIError("Page and page size must be positive integers.") from None
                if page < 1 or not 1 <= page_size <= 100:
                    raise APIError("Page must be positive; page size must be from 1 to 100.")
                total = db.execute("SELECT COUNT(*) FROM books" + where, values).fetchone()[0]
                page = min(page, max(1, (total + page_size - 1) // page_size))
                paging = {"total": total, "page": page, "page_size": page_size}
                query += " LIMIT ? OFFSET ?"
                values.extend((page_size, (page - 1) * page_size))
            rows = db.execute(query, values).fetchall()
            categories = db.execute(
                "SELECT DISTINCT category FROM books" + category_where + " ORDER BY category"
            ).fetchall()
        books = [{**dict(row), "is_listed": bool(row["is_listed"])} for row in rows]
        return jsonify(books=books, categories=[row["category"] for row in categories], **paging)

    @app.get("/api/books/<int:book_id>")
    def read_book(book_id):
        book = book_record(book_id)
        if not book["is_listed"] and (not g.identity or g.identity["role"] != "staff"):
            raise APIError("Book not found.", 404)
        return jsonify(book=book)

    @app.post("/api/books")
    @require_role("staff")
    def add_book():
        data = body()
        title = required_text(data.get("title"), "Title")
        author = optional_author(data.get("author"))
        category = required_text(data.get("category"), "Category", 100)
        price = price_cents(data.get("price"))
        quantity = integer(data.get("available_quantity"), "Initial quantity", 0)
        listed = listed_value(data.get("is_listed", True))
        now = timestamp()
        with transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO books
                   (title, author, category, price_cents, available_quantity, is_listed, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (title, author, category, price, quantity, listed, now, now),
            )
            book = book_record(cursor.lastrowid, connection)
        return jsonify(book=book), 201

    @app.patch("/api/books/<int:book_id>")
    @require_role("staff")
    def edit_book(book_id):
        data = body()
        allowed = {"title", "author", "category", "price", "is_listed"}
        if not data or set(data) - allowed:
            raise APIError("Edit title, author, category, price or listing state. Use stock receipts to add copies.")
        updates = {}
        for field in ("title", "category"):
            if field in data:
                updates[field] = required_text(data[field], field.capitalize(), 100 if field == "category" else 200)
        if "author" in data:
            updates["author"] = optional_author(data["author"])
        if "price" in data:
            updates["price_cents"] = price_cents(data["price"])
        if "is_listed" in data:
            updates["is_listed"] = listed_value(data["is_listed"])
        updates["updated_at"] = timestamp()
        with transaction() as connection:
            book_record(book_id, connection)
            assignments = ", ".join(f"{key} = ?" for key in updates)
            connection.execute(
                f"UPDATE books SET {assignments} WHERE id = ?", (*updates.values(), book_id)
            )
            book = book_record(book_id, connection)
        return jsonify(book=book)

    @app.post("/api/books/<int:book_id>/receipts")
    @require_role("staff")
    def record_receipt(book_id):
        data = body()
        quantity = integer(data.get("quantity"), "Receipt quantity")
        key = required_text(data["request_key"], "Receipt submission key", 128) if "request_key" in data else None
        with transaction() as connection:
            book = book_record(book_id, connection)
            if key is not None:
                previous = connection.execute(
                    "SELECT book_id, quantity FROM stock_receipts WHERE staff_id = ? AND request_key = ?",
                    (g.identity["id"], key),
                ).fetchone()
                if previous:
                    if previous["book_id"] != book_id or previous["quantity"] != quantity:
                        raise APIError("That submission key belongs to a different receipt.", 409)
                    return jsonify(book=book)
            if book["available_quantity"] + quantity > MAX_QUANTITY:
                raise APIError("The resulting available quantity is too large.")
            now = timestamp()
            connection.execute(
                "UPDATE books SET available_quantity = available_quantity + ?, updated_at = ? WHERE id = ?",
                (quantity, now, book_id),
            )
            connection.execute(
                "INSERT INTO stock_receipts (book_id, staff_id, request_key, quantity, created_at) VALUES (?, ?, ?, ?, ?)",
                (book_id, g.identity["id"], key, quantity, now),
            )
            book = book_record(book_id, connection)
        return jsonify(book=book)

    @app.get("/api/reservations")
    def list_reservations():
        conditions, values = [], []
        if g.identity["role"] == "customer":
            conditions.append("r.customer_id = ?")
            values.append(g.identity["id"])
        keyword = request.args.get("q", "").strip()
        if keyword:
            if g.identity["role"] != "staff":
                raise APIError("Order search is available to staff only.", 403)
            if len(keyword) > 100:
                raise APIError("Search terms are too long.")
            conditions.append("(instr(lower(r.reference), lower(?)) > 0 OR instr(lower(r.pickup_name), lower(?)) > 0)")
            values.extend((keyword, keyword))
        status = request.args.get("status", "")
        if status:
            if status not in STATUSES:
                raise APIError("Choose a valid reservation status.")
            conditions.append("r.status = ?")
            values.append(status)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = get_db().execute(RESERVATION_SELECT + where + " ORDER BY r.id DESC", values).fetchall()
        return jsonify(reservations=[reservation_payload(row) for row in rows])

    @app.get("/api/reservations/<int:reservation_id>")
    def read_reservation(reservation_id):
        record = reservation_record(reservation_id)
        if g.identity["role"] == "customer" and record["customer_id"] != g.identity["id"]:
            raise APIError("Reservation not found.", 404)
        return jsonify(reservation=record)

    @app.post("/api/reservations")
    @require_role("customer")
    def reserve_book():
        data = body()
        book_id = integer(data.get("book_id"), "Book identifier")
        quantity = integer(data.get("quantity"), "Reservation quantity")
        pickup_name = required_text(data.get("pickup_name"), "Pickup name or nickname", 40)
        if not pickup_name.isprintable():
            raise APIError("Enter a pickup name or nickname on a single line.")
        key = required_text(data.get("request_key"), "Submission key", 128)
        customer_id = g.identity["id"]
        with transaction() as connection:
            previous = connection.execute(
                "SELECT * FROM reservations WHERE customer_id = ? AND request_key = ?",
                (customer_id, key),
            ).fetchone()
            if previous:
                if (previous["book_id"] != book_id or previous["quantity"] != quantity
                        or previous["pickup_name"] != pickup_name):
                    raise APIError("That submission key belongs to a different reservation.", 409)
                record = reservation_record(previous["id"], connection)
                created = False
            else:
                book = book_record(book_id, connection)
                if not book["is_listed"]:
                    raise APIError("This book is no longer listed for new reservations.", 409)
                connection.execute(
                    "INSERT OR IGNORE INTO identities (id, name, role) VALUES (:id,:name,:role)",
                    g.identity,
                )
                now = timestamp()
                cursor = connection.execute(
                    """INSERT INTO reservations
                       (reference, book_id, customer_id, pickup_name, quantity, unit_price_cents,
                        amount_cents, status, request_key, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    ("BB-" + uuid4().hex[:16].upper(), book_id, customer_id, pickup_name, quantity,
                     book["price_cents"], quantity * book["price_cents"], REQUESTED, key, now),
                )
                record = reservation_record(cursor.lastrowid, connection)
                created = True
        return jsonify(reservation=record), 201 if created else 200

    @app.post("/api/reservations/<int:reservation_id>/cancel")
    @require_role("customer")
    def cancel_reservation(reservation_id):
        with transaction() as connection:
            record = reservation_record(reservation_id, connection)
            if record["customer_id"] != g.identity["id"]:
                raise APIError("Reservation not found.", 404)
            if record["status"] not in (REQUESTED, READY):
                raise APIError("Only a requested or ready reservation can be cancelled.", 409)
            now = timestamp()
            connection.execute(
                "UPDATE reservations SET status = ?, cancelled_at = ? WHERE id = ?",
                (CANCELLED, now, reservation_id),
            )
            if record["status"] == READY:
                connection.execute(
                    "UPDATE books SET available_quantity = available_quantity + ?, updated_at = ? WHERE id = ?",
                    (record["quantity"], now, record["book_id"]),
                )
            record = reservation_record(reservation_id, connection)
        return jsonify(reservation=record)

    @app.post("/api/reservations/<int:reservation_id>/ready")
    @require_role("staff")
    def prepare_reservation(reservation_id):
        with transaction() as connection:
            record = reservation_record(reservation_id, connection)
            if record["status"] != REQUESTED:
                raise APIError("Only a requested reservation can be marked ready.", 409)
            now = timestamp()
            quantity = record["quantity"]
            updated = connection.execute(
                """UPDATE books SET available_quantity = available_quantity - ?, updated_at = ?
                   WHERE id = ? AND available_quantity >= ?""",
                (quantity, now, record["book_id"], quantity),
            )
            if not updated.rowcount:
                raise APIError("Not enough confirmed stock. Record a receipt for copies physically received before marking ready.", 409)
            connection.execute("UPDATE reservations SET status = ?, ready_at = ? WHERE id = ?",
                               (READY, now, reservation_id))
            record = reservation_record(reservation_id, connection)
        return jsonify(reservation=record)

    @app.post("/api/reservations/<int:reservation_id>/decline")
    @require_role("staff")
    def decline_reservation(reservation_id):
        with transaction() as connection:
            record = reservation_record(reservation_id, connection)
            if record["status"] != REQUESTED:
                raise APIError("Only a requested reservation can be marked unavailable.", 409)
            connection.execute("UPDATE reservations SET status = ?, declined_at = ? WHERE id = ?",
                               (UNAVAILABLE, timestamp(), reservation_id))
            record = reservation_record(reservation_id, connection)
        return jsonify(reservation=record)

    @app.post("/api/reservations/<int:reservation_id>/complete")
    @require_role("staff")
    def complete_reservation(reservation_id):
        data = body()
        with transaction() as connection:
            record = reservation_record(reservation_id, connection)
            if record["status"] != READY:
                raise APIError("Only a ready reservation can be collected.", 409)
            code = data.get("pickup_code")
            if not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
                raise APIError("Enter the customer's six-digit pickup code.")
            bucket = f"pickup:{reservation_id}"
            now = int(time.time())
            limit = connection.execute(
                "SELECT attempts FROM login_limits WHERE bucket = ? AND expires > ?", (bucket, now)
            ).fetchone()
            if limit and limit["attempts"] >= 8:
                raise APIError("Too many incorrect pickup codes. Try again in five minutes.", 429)
            if not hmac.compare_digest(code, pickup_code(record["reference"])):
                connection.execute(
                    """INSERT INTO login_limits (bucket, attempts, expires) VALUES (?, 1, ?)
                       ON CONFLICT(bucket) DO UPDATE SET attempts =
                         CASE WHEN expires > ? THEN attempts + 1 ELSE 1 END, expires = excluded.expires""",
                    (bucket, now + 300, now),
                )
                return jsonify(error="Incorrect pickup code."), 400
            connection.execute("DELETE FROM login_limits WHERE bucket = ?", (bucket,))
            connection.execute(
                "UPDATE reservations SET status = ?, completed_at = ? WHERE id = ?",
                (COMPLETED, timestamp(), reservation_id),
            )
            record = reservation_record(reservation_id, connection)
        return jsonify(reservation=record)

    @app.get("/api/summary")
    @require_role("staff")
    def completed_summary():
        row = get_db().execute(
            """SELECT COUNT(*) AS count, COALESCE(SUM(quantity), 0) AS completed_quantity,
                      COALESCE(SUM(amount_cents), 0) AS amount_cents
               FROM reservations WHERE status = ?""",
            (COMPLETED,),
        ).fetchone()
        return jsonify(dict(row))

    return app
