"""Check the public storefront and the private staff desk using isolated records."""

import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "runtime"))

from werkzeug.security import generate_password_hash
from bookbridge import create_app


class StorefrontAccessTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.password = secrets.token_urlsafe(32)
        self.credentials = root / "staff-users.json"
        self.credentials.write_text(json.dumps({"owner": generate_password_hash(self.password)}))
        self.config = {
            "DATABASE": str(root / "test.sqlite"),
            "ADMIN_CREDENTIALS": str(self.credentials),
            "SECRET_KEY": secrets.token_hex(32),
            "TESTING": True,
            "SESSION_COOKIE_SECURE": True,
        }
        self.app = create_app(self.config)
        self.customer = self.app.test_client()
        self.other = self.app.test_client()
        self.staff = self.app.test_client()

    def get(self, browser, path):
        return browser.get(path, base_url="https://bookbridge.test")

    def post(self, browser, path, data):
        token = self.get(browser, "/api/session").get_json()["csrf_token"]
        return browser.post(path, json=data, headers={"X-CSRF-Token": token},
                            base_url="https://bookbridge.test")

    def sign_in(self, browser):
        response = self.post(browser, "/api/staff/login",
                             {"username": "owner", "password": self.password})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["identity"]["role"], "staff")

    def test_storefront_and_staff_entry(self):
        home = self.get(self.customer, "/")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn(b'id="view-staff"', home.data)
        self.assertNotIn(b'id="identity-select"', home.data)
        self.assertIn(b'password', self.get(self.customer, "/staff").data)
        self.assertEqual(self.get(self.customer, "/api/books").get_json()["books"], [])
        self.assertIn(self.get(self.customer, "/api/summary").status_code, {401, 403})
        self.assertNotEqual(self.post(self.customer, "/api/staff/login",
                                      {"username": "owner", "password": "incorrect"}).status_code, 200)
        self.sign_in(self.staff)
        self.assertIn(b'id="view-staff"', self.get(self.staff, "/staff").data)
        self.assertEqual(self.get(self.staff, "/api/summary").get_json()["count"], 0)
        self.post(self.staff, "/api/staff/logout", {})
        self.assertIn(self.get(self.staff, "/api/summary").status_code, {401, 403})

    def add_unstocked_book(self):
        self.sign_in(self.staff)
        result = self.post(self.staff, "/api/books", {
            "title": "Acceptance test title", "author": "Test", "category": "Test",
            "price": "12.00", "available_quantity": 0,
        })
        self.assertEqual(result.status_code, 201)
        return result.get_json()["book"]["id"]

    def reserve(self, browser, book_id, key, quantity=1, name="小林"):
        response = self.post(browser, "/api/reservations", {
            "book_id": book_id, "quantity": quantity, "request_key": key, "pickup_name": name,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        record = response.get_json()["reservation"]
        self.assertEqual(record["status"], "Requested")
        self.assertEqual(record["pickup_name"], name.strip())
        self.assertRegex(record["pickup_code"], r"^[0-9]{6}$")
        return record

    def available(self, book_id):
        return self.get(self.staff, f"/api/books/{book_id}").get_json()["book"]["available_quantity"]

    def orders(self, browser, **filters):
        response = browser.get("/api/reservations", query_string=filters, base_url="https://bookbridge.test")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["reservations"]

    def test_two_customers_sharing_one_nickname(self):
        book_id = self.add_unstocked_book()
        first = self.reserve(self.customer, book_id, "same-key")
        second = self.reserve(self.other, book_id, "same-key")
        self.assertNotEqual(first["reference"], second["reference"])
        self.assertEqual([r["id"] for r in self.orders(self.customer)], [first["id"]])
        self.assertEqual([r["id"] for r in self.orders(self.other)], [second["id"]])
        first_path = f"/api/reservations/{first['id']}"
        self.assertEqual(self.get(self.other, first_path).status_code, 404)
        self.assertIn(self.post(self.other, first_path + "/cancel", {}).status_code, {403, 404})
        results = self.orders(self.staff, q="小林")
        self.assertEqual({r["id"] for r in results}, {first["id"], second["id"]})
        self.assertEqual([r["id"] for r in self.orders(self.staff, q=second["reference"])],
                         [second["id"]])
        for row in results + [self.get(self.staff, first_path).get_json()["reservation"]]:
            self.assertNotIn("pickup_code", row)
        self.assertEqual(self.get(self.customer, first_path).get_json()["reservation"]["pickup_code"],
                         first["pickup_code"])
        self.sign_in(self.customer)
        self.assertNotIn("pickup_code", self.get(self.customer, first_path).get_json()["reservation"])
        self.post(self.customer, "/api/staff/logout", {})
        self.assertEqual(self.get(self.customer, first_path).get_json()["reservation"]["pickup_code"],
                         first["pickup_code"])

    def test_pickup_name_required_and_replayed_submissions(self):
        book_id = self.add_unstocked_book()
        data = {"book_id": book_id, "quantity": 1, "request_key": "test-request"}
        for invalid_name in (None, " ", "林" * 41):
            with self.subTest(name=invalid_name):
                bad = self.post(self.customer, "/api/reservations", dict(data, pickup_name=invalid_name))
                self.assertEqual(bad.status_code, 400)
        first = self.reserve(self.customer, book_id, "test-request", name="  小林  ")
        replay = self.post(self.customer, "/api/reservations", dict(data, pickup_name="小林"))
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.get_json()["reservation"]["reference"], first["reference"])
        self.assertEqual(replay.get_json()["reservation"]["pickup_code"], first["pickup_code"])
        self.assertEqual(len(self.orders(self.customer)), 1)
        conflict = self.post(self.customer, "/api/reservations", dict(data, quantity=2, pickup_name="小林"))
        self.assertEqual(conflict.status_code, 409)

    def test_preparation_and_verified_collection(self):
        book_id = self.add_unstocked_book()
        order = self.reserve(self.customer, book_id, "request", quantity=2)
        path = f"/api/reservations/{order['id']}"
        code = {"pickup_code": order["pickup_code"]}
        self.assertEqual(self.available(book_id), 0)
        self.assertEqual(self.post(self.staff, path + "/ready", {}).status_code, 409)
        self.assertEqual(self.post(self.staff, path + "/complete", code).status_code, 409)
        receipt = self.post(self.staff, f"/api/books/{book_id}/receipts", {"quantity": 3})
        self.assertEqual(receipt.get_json()["book"]["available_quantity"], 3)
        self.assertEqual(self.post(self.customer, path + "/ready", {}).status_code, 403)
        ready = self.post(self.staff, path + "/ready", {}).get_json()["reservation"]
        self.assertEqual(ready["status"], "Ready")
        self.assertNotIn("pickup_code", ready)
        self.assertEqual(self.post(self.staff, path + "/ready", {}).status_code, 409)
        self.assertEqual(self.available(book_id), 1)

        wrong = f"{(int(order['pickup_code']) + 1) % 1000000:06d}"
        for incorrect in ({}, {"pickup_code": wrong}):
            self.assertEqual(self.post(self.staff, path + "/complete", incorrect).status_code, 400)
        self.assertEqual(self.post(self.customer, path + "/complete", code).status_code, 403)
        self.assertEqual(self.get(self.customer, path).get_json()["reservation"]["status"], "Ready")
        self.assertEqual(self.get(self.staff, "/api/summary").get_json()["count"], 0)
        collected = self.post(self.staff, path + "/complete", code).get_json()["reservation"]
        self.assertEqual(collected["status"], "Completed")
        self.assertNotIn("pickup_code", collected)
        self.assertEqual(self.post(self.staff, path + "/complete", code).status_code, 409)
        self.assertEqual(self.post(self.customer, path + "/cancel", {}).status_code, 409)
        self.assertEqual(self.available(book_id), 1)
        summary = self.get(self.staff, "/api/summary").get_json()
        self.assertEqual((summary["count"], summary["completed_quantity"], summary["amount_cents"]),
                         (1, 2, 2400))

    def test_refusal_and_cancellation_preserve_verified_stock(self):
        book_id = self.add_unstocked_book()
        for initial, action, status in (("Requested", "decline", "Unavailable"),
                                        ("Requested", "cancel", "Cancelled"),
                                        ("Ready", "cancel", "Cancelled")):
            with self.subTest(initial=initial, action=action):
                order = self.reserve(self.customer, book_id, initial + action)
                path = f"/api/reservations/{order['id']}"
                initial_stock = self.available(book_id)
                expected_stock = initial_stock
                if initial == "Ready":
                    self.post(self.staff, f"/api/books/{book_id}/receipts", {"quantity": 1})
                    self.assertEqual(self.post(self.staff, path + "/ready", {}).status_code, 200)
                    self.assertEqual(self.available(book_id), initial_stock)
                    expected_stock += 1
                actor = self.staff if action == "decline" else self.customer
                result = self.post(actor, path + "/" + action, {})
                self.assertEqual(result.get_json()["reservation"]["status"], status)
                self.assertEqual(self.post(actor, path + "/" + action, {}).status_code, 409)
                self.assertEqual(self.available(book_id), expected_stock)
        self.assertEqual(self.get(self.staff, "/api/summary").get_json()["count"], 0)

    def test_customer_receipt_survives_restart_in_original_browser(self):
        book_id = self.add_unstocked_book()
        order = self.reserve(self.customer, book_id, "retained")
        cookie_name = self.app.config["SESSION_COOKIE_NAME"]
        cookie = self.customer.get_cookie(cookie_name, domain="bookbridge.test")
        reopened = create_app(self.config)
        fresh = reopened.test_client()
        self.assertEqual(self.orders(fresh), [])
        fresh.set_cookie(cookie_name, cookie.value, domain="bookbridge.test")
        recovered = self.orders(fresh)
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["reference"], order["reference"])
        self.assertEqual(recovered[0]["pickup_code"], order["pickup_code"])

    def test_removed_staff_account_loses_access(self):
        self.sign_in(self.staff)
        self.credentials.write_text("{}")
        self.assertIn(self.get(self.staff, "/api/summary").status_code, {401, 403})


if __name__ == "__main__":
    unittest.main()
