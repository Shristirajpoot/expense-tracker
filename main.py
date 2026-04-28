"""
Expense Tracker API
-------------------
Production-minded FastAPI backend with:
  - Integer paise storage (no float money bugs)
  - Idempotency keys (safe retries / double-submits)
  - SQLite with WAL mode (better concurrent reads)
  - Structured per-request logging with correlation IDs
  - Full CRUD: create, list, delete
  - Summary endpoint: per-category totals
  - Date range filtering
"""

from fastapi import FastAPI, Header, Query, Response, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from decimal import Decimal, InvalidOperation
from typing import Optional
import sqlite3, uuid, json, os, logging, time
from datetime import datetime, date, timezone

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":%(message)s}',
)
logger = logging.getLogger("expense_tracker")

# ─── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Expense Tracker API",
    version="1.0.0",
    description="Personal finance tracker with idempotent writes and per-category summaries.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_PATH = os.environ.get("DATABASE_PATH", "expenses.db")


# ─── Request logging middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
    start = time.perf_counter()
    response = await call_next(request)
    ms = round((time.perf_counter() - start) * 1000, 1)
    logger.info(
        f'"req_id":"{req_id}","method":"{request.method}","path":"{request.url.path}",'
        f'"status":{response.status_code},"ms":{ms}'
    )
    response.headers["X-Request-ID"] = req_id
    return response


# ─── Database ─────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    # WAL mode: readers don't block writers and vice-versa
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id TEXT PRIMARY KEY,
            amount_paise INTEGER NOT NULL,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            key TEXT PRIMARY KEY,
            response_body TEXT NOT NULL,
            status_code INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    # Index for common query patterns
    c.execute("CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(LOWER(category))")
    conn.commit()
    conn.close()


init_db()


# ─── Models ───────────────────────────────────────────────────────────────────
class ExpenseCreate(BaseModel):
    amount: Decimal
    category: str
    description: str
    date: date

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v):
        if v <= 0:
            raise ValueError("Amount must be positive")
        if v.as_tuple().exponent < -2:
            raise ValueError("Amount can have at most 2 decimal places")
        if v > Decimal("10000000"):
            raise ValueError("Amount exceeds maximum allowed value")
        return v

    @field_validator("category", "description")
    @classmethod
    def not_empty(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Field cannot be empty")
        return v

    @field_validator("date")
    @classmethod
    def not_future(cls, v):
        if v > date.today():
            raise ValueError("Date cannot be in the future")
        return v


# ─── Helpers ──────────────────────────────────────────────────────────────────
def row_to_dict(row):
    amount = (Decimal(row["amount_paise"]) / 100).quantize(Decimal("0.01"))
    return {
        "id": row["id"],
        "amount": str(amount),
        "category": row["category"],
        "description": row["description"],
        "date": row["date"],
        "created_at": row["created_at"],
    }


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.get("/health", tags=["ops"])
def health():
    """Liveness probe — confirms DB is reachable."""
    try:
        conn = get_db()
        conn.execute("SELECT 1")
        conn.close()
        return {"status": "ok", "db": DATABASE_PATH}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"DB unavailable: {e}")


@app.post("/expenses", status_code=201, tags=["expenses"])
async def create_expense(
    expense: ExpenseCreate,
    x_idempotency_key: Optional[str] = Header(default=None),
):
    """
    Create a new expense.

    Idempotent when `X-Idempotency-Key` header is provided.
    Retrying with the same key returns the original response without
    inserting a duplicate row.
    """
    conn = get_db()
    try:
        c = conn.cursor()

        # Check idempotency cache first
        if x_idempotency_key:
            c.execute(
                "SELECT response_body, status_code FROM idempotency_keys WHERE key = ?",
                (x_idempotency_key,),
            )
            cached = c.fetchone()
            if cached:
                logger.info(f'"event":"idempotency_hit","key":"{x_idempotency_key}"')
                return Response(
                    content=cached["response_body"],
                    media_type="application/json",
                    status_code=cached["status_code"],
                )

        amount_paise = int(expense.amount.quantize(Decimal("0.01")) * 100)
        expense_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        c.execute(
            "INSERT INTO expenses (id, amount_paise, category, description, date, created_at) VALUES (?,?,?,?,?,?)",
            (expense_id, amount_paise, expense.category, expense.description, expense.date.isoformat(), now),
        )

        result = {
            "id": expense_id,
            "amount": str((Decimal(amount_paise) / 100).quantize(Decimal("0.01"))),
            "category": expense.category,
            "description": expense.description,
            "date": expense.date.isoformat(),
            "created_at": now,
        }
        body = json.dumps(result)

        if x_idempotency_key:
            c.execute(
                "INSERT OR REPLACE INTO idempotency_keys (key, response_body, status_code, created_at) VALUES (?,?,?,?)",
                (x_idempotency_key, body, 201, now),
            )

        conn.commit()
        logger.info(f'"event":"expense_created","id":"{expense_id}","paise":{amount_paise}')
        return Response(content=body, media_type="application/json", status_code=201)
    finally:
        conn.close()


@app.get("/expenses", tags=["expenses"])
async def list_expenses(
    category: Optional[str] = Query(default=None, description="Filter by category (case-insensitive)"),
    sort: Optional[str] = Query(default=None, description="sort=date_desc for newest first"),
    date_from: Optional[date] = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    date_to: Optional[date] = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
):
    """List expenses with optional category filter, date range, and sort order."""
    conn = get_db()
    try:
        c = conn.cursor()
        query = "SELECT * FROM expenses WHERE 1=1"
        params = []

        if category:
            query += " AND LOWER(category) = LOWER(?)"
            params.append(category)

        if date_from:
            query += " AND date >= ?"
            params.append(date_from.isoformat())

        if date_to:
            query += " AND date <= ?"
            params.append(date_to.isoformat())

        if sort == "date_desc":
            query += " ORDER BY date DESC, created_at DESC"
        else:
            query += " ORDER BY created_at DESC"

        c.execute(query, params)
        rows = c.fetchall()
        return [row_to_dict(r) for r in rows]
    finally:
        conn.close()


@app.delete("/expenses/{expense_id}", status_code=204, tags=["expenses"])
async def delete_expense(expense_id: str):
    """Delete an expense by ID. Returns 404 if not found."""
    conn = get_db()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        if c.rowcount == 0:
            raise HTTPException(status_code=404, detail="Expense not found")
        conn.commit()
        logger.info(f'"event":"expense_deleted","id":"{expense_id}"')
        return Response(status_code=204)
    finally:
        conn.close()


@app.get("/expenses/summary", tags=["expenses"])
async def expenses_summary(
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
):
    """
    Per-category spending totals.
    Returns [{category, total, count}] sorted by total descending.
    Optionally scoped to a date range.
    """
    conn = get_db()
    try:
        c = conn.cursor()
        query = """
            SELECT category,
                   SUM(amount_paise) AS total_paise,
                   COUNT(*) AS count
            FROM expenses
            WHERE 1=1
        """
        params = []
        if date_from:
            query += " AND date >= ?"
            params.append(date_from.isoformat())
        if date_to:
            query += " AND date <= ?"
            params.append(date_to.isoformat())

        query += " GROUP BY LOWER(category) ORDER BY total_paise DESC"
        c.execute(query, params)
        rows = c.fetchall()
        return [
            {
                "category": r["category"],
                "total": str((Decimal(r["total_paise"]) / 100).quantize(Decimal("0.01"))),
                "count": r["count"],
            }
            for r in rows
        ]
    finally:
        conn.close()


@app.get("/categories", tags=["expenses"])
async def list_categories():
    """Return distinct categories, sorted alphabetically."""
    conn = get_db()
    try:
        c = conn.cursor()
        c.execute("SELECT DISTINCT category FROM expenses ORDER BY category")
        return [r["category"] for r in c.fetchall()]
    finally:
        conn.close()


# ─── Static frontend ──────────────────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_frontend(full_path: str):
    return FileResponse("static/index.html")
