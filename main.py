from fastapi import FastAPI, Header, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from decimal import Decimal, InvalidOperation
from typing import Optional, List
import sqlite3, uuid, json, os
from datetime import datetime, date, timezone

app = FastAPI(title="Expense Tracker API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_PATH = os.environ.get("DATABASE_PATH", "expenses.db")


def get_db():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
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
    conn.commit()
    conn.close()


init_db()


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
        return v

    @field_validator("category", "description")
    @classmethod
    def not_empty(cls, v):
        if not v.strip():
            raise ValueError("Field cannot be empty")
        return v.strip()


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


@app.post("/expenses", status_code=201)
async def create_expense(
    expense: ExpenseCreate,
    x_idempotency_key: Optional[str] = Header(default=None),
):
    conn = get_db()
    try:
        c = conn.cursor()

        # Check idempotency cache
        if x_idempotency_key:
            c.execute(
                "SELECT response_body, status_code FROM idempotency_keys WHERE key = ?",
                (x_idempotency_key,),
            )
            cached = c.fetchone()
            if cached:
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
        return Response(content=body, media_type="application/json", status_code=201)
    finally:
        conn.close()


@app.get("/expenses")
async def list_expenses(
    category: Optional[str] = Query(default=None),
    sort: Optional[str] = Query(default=None),
):
    conn = get_db()
    try:
        c = conn.cursor()
        query = "SELECT * FROM expenses WHERE 1=1"
        params = []

        if category:
            query += " AND LOWER(category) = LOWER(?)"
            params.append(category)

        if sort == "date_desc":
            query += " ORDER BY date DESC, created_at DESC"
        else:
            query += " ORDER BY created_at DESC"

        c.execute(query, params)
        rows = c.fetchall()
        return [row_to_dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/categories")
async def list_categories():
    conn = get_db()
    try:
        c = conn.cursor()
        c.execute("SELECT DISTINCT category FROM expenses ORDER BY category")
        rows = c.fetchall()
        return [r["category"] for r in rows]
    finally:
        conn.close()


# Serve static frontend
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/{full_path:path}")
async def serve_frontend(full_path: str):
    return FileResponse("static/index.html")
