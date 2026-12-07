"""Load the store catalogue. On-hand stock is recorded separately by staff."""
import json
from pathlib import Path


def seed_store_catalogue(connection, timestamp):
    items = json.loads(Path(__file__).with_name("catalogue.json").read_text(encoding="utf-8"))
    if len(items) != 1000 or len({item["barcode"] for item in items}) != 1000:
        raise ValueError("The store catalogue must contain 1,000 distinct barcodes.")
    connection.executemany(
        """INSERT INTO books
           (barcode, title, category, price_cents, available_quantity, created_at, updated_at)
           VALUES (?, ?, ?, ?, 0, ?, ?)""",
        ((item["barcode"], item["title"], item["category"], item["price_cents"], timestamp, timestamp)
         for item in items),
    )
