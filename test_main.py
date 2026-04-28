"""
Integration tests for the Expense Tracker API.
Run with: pytest test_main.py -v
"""
import pytest
from fastapi.testclient import TestClient
from main import app, init_db, DATABASE_PATH
import os, sqlite3

# Use in-memory DB for tests
os.environ["DATABASE_PATH"] = ":memory:"

@pytest.fixture(autouse=True)
def fresh_db():
    """Reset DB before each test."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.execute("DROP TABLE IF EXISTS expenses")
    conn.execute("DROP TABLE IF EXISTS idempotency_keys")
    conn.commit()
    conn.close()
    init_db()


client = TestClient(app)

VALID_EXPENSE = {
    "amount": 250.50,
    "category": "Food & Dining",
    "description": "Lunch at cafe",
    "date": "2024-01-15",
}


class TestCreateExpense:
    def test_create_returns_201(self):
        res = client.post("/expenses", json=VALID_EXPENSE)
        assert res.status_code == 201
        data = res.json()
        assert data["category"] == "Food & Dining"
        assert data["amount"] == "250.50"
        assert "id" in data
        assert "created_at" in data

    def test_amount_stored_as_paise(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 99.99})
        assert res.status_code == 201
        assert res.json()["amount"] == "99.99"

    def test_reject_negative_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": -10})
        assert res.status_code == 422

    def test_reject_zero_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 0})
        assert res.status_code == 422

    def test_reject_empty_category(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "category": "  "})
        assert res.status_code == 422

    def test_reject_empty_description(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "description": ""})
        assert res.status_code == 422

    def test_idempotency_same_key_returns_same_result(self):
        key = "test-idem-key-001"
        res1 = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key})
        res2 = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key})
        assert res1.json()["id"] == res2.json()["id"]

        # Verify only one row inserted
        list_res = client.get("/expenses")
        assert len(list_res.json()) == 1

    def test_different_keys_create_different_expenses(self):
        client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": "key-1"})
        client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": "key-2"})
        list_res = client.get("/expenses")
        assert len(list_res.json()) == 2


class TestListExpenses:
    def _seed(self):
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "date": "2024-01-10"})
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Transportation", "date": "2024-01-15"})
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "date": "2024-01-20"})

    def test_list_all(self):
        self._seed()
        res = client.get("/expenses")
        assert res.status_code == 200
        assert len(res.json()) == 3

    def test_filter_by_category(self):
        self._seed()
        res = client.get("/expenses?category=Food %26 Dining")
        assert all(e["category"] == "Food & Dining" for e in res.json())
        assert len(res.json()) == 2

    def test_sort_date_desc(self):
        self._seed()
        res = client.get("/expenses?sort=date_desc")
        dates = [e["date"] for e in res.json()]
        assert dates == sorted(dates, reverse=True)

    def test_empty_list(self):
        res = client.get("/expenses")
        assert res.status_code == 200
        assert res.json() == []
