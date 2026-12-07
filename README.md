# BookBridge

BookBridge opened for reservations at 星星草书屋下角总店 on 7 December 2026. Customers can request a title from the store catalogue and collect it after staff confirm it is ready. [Open the storefront](https://ceg6657.pythonanywhere.com/) · [Deployed source](bookbridge-store/) · [Launch, workflow tests and manual acceptance](docs/store-launch-2026-12-07.md)

## Course prototype

BookBridge helps customers find books at a local bookstore and reserve copies for in-store collection. Staff can receive stock, manage listings, confirm collections and see how many books customers have collected. D2-Team7 built this Flask and SQLite prototype for Software Engineering using fictional books and predefined customer and staff identities.

### Run the course prototype locally

Use Python 3.9 or later. Download and extract the repository, or clone it with Git. From the folder containing `run.py`, run the commands for your system.

**Windows · PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

Open [BookBridge on this computer](http://127.0.0.1:5000) and keep the terminal open. The first run creates a local database with 20 sample titles. Later runs reuse that database. Press Ctrl+C in the terminal to stop the server.

## Try a reservation

On a fresh sample database, use **Demo customer A** to find *The Quiet Bookshop*. The starting stock is 5 and the price is 30.00 per copy.

1. Reserve 2 copies. Open **My reservations** and check the amount of 60.00. The catalogue now shows 3 available.
2. Switch to **Demo staff**, open **Staff reservations** and confirm collection. Stock stays at 3 because the copies were set aside at reservation time.
3. Open **Catalogue & summary**. The completed total is 1 reservation, 2 copies and 60.00.
4. To try cancellation, switch back to the customer, reserve 1 more copy and cancel that pending reservation. Available stock returns to 3.

## Modules and team assignments

| Module | Responsibilities | Requirements | Assigned owner |
| --- | --- | --- | --- |
| F1 | Maintain the catalogue, change listing status and receive stock | FR-01–02 | 张羽腾 |
| F2 | Browse book details, search by title or author, filter by category and sort by price | FR-03 | 曾弈翔 |
| F3 | Create and cancel reservations, confirm collection | FR-04–06 | 林浩楠 |
| F4 | Query personal and staff reservations, filter by status and total completed collections | FR-07–09 | 谢直刚 |

Each reservation covers one title and saves its unit price when booked. Only the customer who placed a pending reservation can cancel it. Taking a title off the shelf blocks new reservations and preserves existing ones. The completed figures use saved reservation prices and quantities.

## Verification

On 1 December 2026 all 10 automated tests passed. Separate Chrome runs exercised all four modules through the customer and staff screens. With 20 titles and up to 100 reservations, 11 measured actions took 33.1–327.0 ms on the test machine. The 100 reservations were still present after a normal restart. The review records how the tools executed each check. [Results and original evidence](docs/review-2026-12-01.md)

To run the automated suite on Windows, use `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. On macOS or Linux, use `.venv/bin/python -m unittest discover -s tests -v`. The tests create temporary databases.

## Course materials

| Material | Where to find it |
| --- | --- |
| Task2 functional scope and acceptance criteria | [Requirements baseline](docs/requirements-baseline.md) |
| Task3 models used in the report submitted on 8 November | [Final use-case, object, sequence and state diagrams](docs/task3-final/README.md) |
| First presentation, delivered on 12 November | [Outline and four Chinese speaking scripts](docs/presentation-1/README.md) |
| Weekly plans | [2–8 November](docs/week-2026-11-02.md) · [9–15 November](docs/week-2026-11-09.md) · [23–29 November](docs/week-2026-11-23.md) |
| Dated development and review records | [Development history](docs/development-status.md) |

The prototype, report and presentation materials were prepared with AI assistance.

## Source layout

- [run.py](run.py) starts the local server.
- [bookbridge/](bookbridge/) contains the Flask application, SQLite schema, sample data and browser interface.
- [tests/](tests/) contains the automated acceptance suite.
- [docs/](docs/) contains requirements, models, presentation notes and verification records.
