# Expense Tracker

A minimal full-stack expense tracking application built as part of the Fenmo Technical Assessment.

**Live Demo:** [https://expense-tracker-bx21.onrender.com](https://expense-tracker-bx21.onrender.com)  
**Repository:** [https://github.com/Shristirajpoot/expense-tracker](https://github.com/Shristirajpoot/expense-tracker)

---

## Features

| Feature | Details |
|---|---|
| Add expenses | Amount, category, description, date — with full validation |
| View expenses | Sortable table, newest-first by default |
| Filter by category | Dropdown synced from live `/categories` endpoint |
| Date range filter | `date_from` / `date_to` query params + UI inputs |
| Running total | Updates live as filters change |
| Delete expense | Trash icon per row, confirmation modal |
| Spending chart | Doughnut chart with category % breakdown |
| CSV export | One-click download of the current filtered list |
| Per-category summary | `GET /expenses/summary` API + UI chip breakdown |
| Retry-safe submissions | Idempotency keys prevent duplicate records |
| Loading & error states | Skeletons, toasts, inline field errors |

---

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Backend | **FastAPI** (Python) | Fast to build, async, auto-generates OpenAPI docs |
| Persistence | **SQLite (WAL mode)** | Zero-config, file-based; WAL gives better concurrent reads |
| Frontend | **Vanilla JS + HTML/CSS** | No build step, no dependencies, runs anywhere |
| Charts | **Chart.js (CDN)** | Lightweight, zero-config doughnut chart |

---

## Key Design Decisions

### Money Handling
Amounts are stored as **integers in paise** (1 INR = 100 paise). This eliminates all floating-point precision issues. Python's `Decimal` type is used throughout the backend. The API returns amounts as strings (e.g. `"250.50"`) to preserve precision across the wire. The frontend uses `Intl.NumberFormat` for locale-aware display.

### Idempotency
Every `POST /expenses` request accepts an optional `X-Idempotency-Key` header. The server caches the response; retrying with the same key returns the cached response without inserting a duplicate. On the frontend, a UUID is generated per form session and rotated **only on success** — so double-clicks and network retries are safely deduplicated without blocking fresh submissions.

### SQLite + WAL Mode
`PRAGMA journal_mode=WAL` allows concurrent readers alongside a writer, avoiding the default exclusive-lock behaviour. Indexed on `date DESC` and `LOWER(category)` for the most common query patterns.

### Structured Logging
Every HTTP request is logged as a JSON line with `req_id`, `method`, `path`, `status`, and `ms`. This makes logs grep-able and ready for ingestion by any log aggregator.

### No ORM
Raw `sqlite3` (stdlib) is used intentionally. For this small, explicit schema an ORM adds abstraction without value. Queries are easy to audit and optimise.

---

## API Reference

### `POST /expenses`
Create a new expense. Idempotent with `X-Idempotency-Key`.

### `GET /expenses`
| Param | Description |
|---|---|
| `category` | Filter (case-insensitive) |
| `sort=date_desc` | Newest first |
| `date_from` | Inclusive start date `YYYY-MM-DD` |
| `date_to` | Inclusive end date `YYYY-MM-DD` |

### `DELETE /expenses/{id}`
Delete by ID. Returns `204` or `404`.

### `GET /expenses/summary`
Per-category totals: `[{category, total, count}]`. Accepts same `date_from`/`date_to` params.

### `GET /categories`
Distinct categories from existing expenses.

### `GET /health`
Liveness probe — confirms DB is reachable.

---

## Validation Rules

- Amount must be positive, ≤ 2 decimal places, ≤ ₹1,00,00,000
- Date cannot be in the future
- Category and description cannot be blank (whitespace stripped)

---

## Trade-offs (timebox)

- **No authentication** — out of scope for a single-user personal tool
- **No pagination** — acceptable at personal scale; trivial to add with `LIMIT`/`OFFSET`
- **No real-time updates** — refresh button instead of WebSockets
- **SQLite** — won't horizontally scale; would swap to PostgreSQL for multi-server

---

## Running Locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload
# Open http://localhost:8000
```

### Tests

```bash
pip install pytest httpx
pytest test_main.py -v
# 30+ tests covering create, list, filter, sort, delete, summary, idempotency, edge cases
```

---

## Project Structure

```
.
├── main.py            # FastAPI: routes, DB, idempotency, logging
├── test_main.py       # Integration tests (pytest + TestClient)
├── requirements.txt
├── Procfile           # Render / Heroku start command
├── render.yaml        # Render deployment config
└── static/
    ├── index.html     # Single-page UI
    ├── style.css      # Dark-mode design system
    └── app.js         # Fetch, render, chart, CSV export
```
