"""Check the bookstore catalogue against fresh and reopened, isolated databases."""

from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "runtime"))

from bookbridge import create_app


class StoreCatalogueTest(unittest.TestCase):
    def test_seeding_and_reopening_never_invent_stock_or_orders(self):
        with TemporaryDirectory() as tmp:
            config = {"DATABASE": str(Path(tmp) / "store.sqlite"), "TESTING": True,
                      "SEED_STORE_CATALOG": True, "SECRET_KEY": secrets.token_hex(32)}
            for startup in ("first", "restart"):
                with self.subTest(startup=startup):
                    app = create_app(config)
                    guest = app.test_client()
                    first = guest.get("/api/books?page=1&page_size=24").get_json()
                    last = guest.get("/api/books?page=42&page_size=24").get_json()
                    self.assertEqual((first["total"], len(first["books"]), len(last["books"])),
                                     (1000, 24, 16))
                    item = first["books"][0]
                    found = guest.get("/api/books", query_string={"q": item["barcode"]}).get_json()
                    self.assertEqual([book["id"] for book in found["books"]], [item["id"]])

                    with closing(sqlite3.connect(config["DATABASE"])) as db:
                        verified = db.execute("SELECT COUNT(*) FROM books WHERE available_quantity != 0")
                        self.assertEqual(verified.fetchone()[0], 0)
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM stock_receipts").fetchone()[0], 0)

    def test_old_reservations_database_requires_a_separate_store_database(self):
        with TemporaryDirectory() as tmp:
            database = str(Path(tmp) / "existing.sqlite")
            with closing(sqlite3.connect(database)) as db:
                db.execute("CREATE TABLE reservations(id INTEGER PRIMARY KEY, reference TEXT)")
                db.execute("INSERT INTO reservations(reference) VALUES ('old-record')")
                db.commit()
            with self.assertRaises(RuntimeError):
                create_app({"DATABASE": database, "SEED_STORE_CATALOG": True, "TESTING": True,
                            "SECRET_KEY": secrets.token_hex(32)})
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(db.execute("SELECT reference FROM reservations").fetchall(), [("old-record",)])
