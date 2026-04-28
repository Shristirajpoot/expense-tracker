# Expense Tracker

A minimal full-stack expense tracking application built as part of the Fenmo Technical Assessment.

**Live Demo:** [https://expense-tracker-bx21.onrender.com](https://expense-tracker-bx21.onrender.com)  
**Repository:** [https://github.com/Shristirajpoot/expense-tracker](https://github.com/Shristirajpoot/expense-tracker)

---

## Features

- Add expenses with amount, category, description, and date
- View all expenses in a sortable table (newest-first by default)
- Filter by category
- Live total of currently visible expenses
- Per-category spending breakdown
- Handles retries / double-submits safely via **idempotency keys**
- Loading, error, and empty states throughout the UI

---

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Backend | **FastAPI** (Python) | Fast to build, async, auto-generates OpenAPI docs |
| Persistence | **SQLite** | Zero-config, file-based, perfectly adequate for this scale |
| Frontend | **Vanilla JS + HTML/CSS** | No build step, no dependencies, runs anywhere |

---

## Key Design Decisions

### Money Handling
Monetary amounts are stored as **integers in paise** (1 INR = 100 paise) in the SQLite database. This avoids all floating-point precision issues. Python's `Decimal` type is used throughout the backend for arithmetic. The API returns amounts as strings (e.g. `"250.50"`) to preserve precision across the wire. The frontend uses `Intl.NumberFormat` for locale-aware display.

### Idempotency
Every POST `/expenses` request accepts an optional `X-Idempotency-Key` header. The server stores the response keyed to this value; if the same key is received again, it returns the cached response without creating a duplicate. On the frontend, a UUID is generated when the form resets and sent with every submission. After a successful submit the key is rotated, so only true retries (button double-click, network retry) are deduplicated — not separate valid submissions.

### Persistence Choice (SQLite)
SQLite fits this use case well: single-server deployment, low concurrent write volume, and no need for a separate DB process. For a production multi-server scenario, I would swap to PostgreSQL with minimal schema changes.

### No ORM
Raw `sqlite3` (stdlib) is used intentionally. For this small schema, an ORM adds more abstraction than value. The queries are simple, explicit, and easy to audit.

---

## Trade-offs (due to timebox)

- **No authentication** — Out of scope for a single-user personal finance tool in this exercise
- **SQLite** — Won't horizontally scale, but appropriate here
- **No pagination** — Acceptable for personal use at this scale; would add for production
- **No real-time updates** — Page refresh / explicit refresh button instead of WebSockets

---

## Running Locally

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Start the server
uvicorn main:app --reload

# 3. Open browser at http://localhost:8000
```

### Running Tests

```bash
pip install pytest httpx
pytest test_main.py -v
```

---

## API Reference

### `POST /expenses`
Create a new expense.

**Headers:** `X-Idempotency-Key: <uuid>` (optional but recommended)

**Body:**
```json
{
  "amount": 250.50,
  "category": "Food & Dining",
  "description": "Lunch at cafe",
  "date": "2024-01-15"
}
```

**Response `201`:**
```json
{
  "id": "uuid",
  "amount": "250.50",
  "category": "Food & Dining",
  "description": "Lunch at cafe",
  "date": "2024-01-15",
  "created_at": "2024-01-15T08:30:00+00:00"
}
```

### `GET /expenses`
List all expenses.

**Query params:**
- `category` — Filter by category (case-insensitive)
- `sort=date_desc` — Sort newest first

### `GET /categories`
Returns list of distinct categories used so far.

---

## Project Structure

```
.
├── main.py          # FastAPI app — API routes + static file serving
├── requirements.txt
├── Procfile         # Render / Heroku start command
├── render.yaml      # Render deployment config
├── test_main.py     # Integration tests (pytest)
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js
└── README.md
```
