"""
Integration tests for the Expense Tracker API.
Run with: pytest test_main.py -v

Covers:
  - Basic CRUD (create, list, delete)
  - Idempotency (retries, distinct keys)
  - Input validation (negative, zero, empty fields, future date, too-large amount)
  - Filtering: category, date range
  - Sorting: date_desc
  - Summary endpoint
  - Health endpoint
  - Edge cases: Unicode descriptions, exact boundary amounts
"""
import pytest
from fastapi.testclient import TestClient
from main import app, init_db, DATABASE_PATH
import os, sqlite3

# Use a dedicated test DB (separate from dev DB)
os.environ["DATABASE_PATH"] = ":memory:"


@pytest.fixture(autouse=True)
def fresh_db():
    """Wipe and recreate schema before every test for full isolation."""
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


# ─── Health ───────────────────────────────────────────────────────────────────
class TestHealth:
    def test_health_ok(self):
        res = client.get("/health")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"


# ─── Create ───────────────────────────────────────────────────────────────────
class TestCreateExpense:
    def test_create_returns_201(self):
        res = client.post("/expenses", json=VALID_EXPENSE)
        assert res.status_code == 201
        data = res.json()
        assert data["category"] == "Food & Dining"
        assert data["amount"] == "250.50"
        assert "id" in data
        assert "created_at" in data

    def test_amount_stored_as_paise_precision(self):
        """99.99 must round-trip exactly — no float drift."""
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 99.99})
        assert res.status_code == 201
        assert res.json()["amount"] == "99.99"

    def test_minimum_valid_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 0.01})
        assert res.status_code == 201
        assert res.json()["amount"] == "0.01"

    def test_reject_negative_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": -10})
        assert res.status_code == 422

    def test_reject_zero_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 0})
        assert res.status_code == 422

    def test_reject_too_large_amount(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 99_999_999})
        assert res.status_code == 422

    def test_reject_more_than_2_decimal_places(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "amount": 1.999})
        assert res.status_code == 422

    def test_reject_empty_category(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "category": "   "})
        assert res.status_code == 422

    def test_reject_empty_description(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "description": ""})
        assert res.status_code == 422

    def test_reject_future_date(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "date": "2099-01-01"})
        assert res.status_code == 422

    def test_unicode_description(self):
        """Emoji and non-ASCII must survive the round trip."""
        desc = "कैफे में खाना 🍛"
        res = client.post("/expenses", json={**VALID_EXPENSE, "description": desc})
        assert res.status_code == 201
        assert res.json()["description"] == desc

    def test_category_whitespace_is_stripped(self):
        res = client.post("/expenses", json={**VALID_EXPENSE, "category": "  Food & Dining  "})
        assert res.status_code == 201
        assert res.json()["category"] == "Food & Dining"

    def test_idempotency_same_key_returns_same_result(self):
        key = "test-idem-key-001"
        res1 = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key})
        res2 = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key})
        assert res1.json()["id"] == res2.json()["id"]
        # Only one row must exist
        assert len(client.get("/expenses").json()) == 1

    def test_different_keys_create_different_expenses(self):
        client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": "key-A"})
        client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": "key-B"})
        assert len(client.get("/expenses").json()) == 2


# ─── List & filter ────────────────────────────────────────────────────────────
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

    def test_empty_list(self):
        res = client.get("/expenses")
        assert res.status_code == 200
        assert res.json() == []

    def test_filter_by_category(self):
        self._seed()
        res = client.get("/expenses?category=Food %26 Dining")
        assert res.status_code == 200
        assert all(e["category"] == "Food & Dining" for e in res.json())
        assert len(res.json()) == 2

    def test_filter_case_insensitive(self):
        self._seed()
        res = client.get("/expenses?category=food %26 dining")
        assert len(res.json()) == 2

    def test_sort_date_desc(self):
        self._seed()
        res = client.get("/expenses?sort=date_desc")
        dates = [e["date"] for e in res.json()]
        assert dates == sorted(dates, reverse=True)

    def test_date_from_filter(self):
        self._seed()
        res = client.get("/expenses?date_from=2024-01-15")
        assert len(res.json()) == 2

    def test_date_to_filter(self):
        self._seed()
        res = client.get("/expenses?date_to=2024-01-15")
        assert len(res.json()) == 2

    def test_date_range_combined(self):
        self._seed()
        res = client.get("/expenses?date_from=2024-01-10&date_to=2024-01-15")
        assert len(res.json()) == 2

    def test_date_range_no_match(self):
        self._seed()
        res = client.get("/expenses?date_from=2023-01-01&date_to=2023-12-31")
        assert res.json() == []


# ─── Delete ───────────────────────────────────────────────────────────────────
class TestDeleteExpense:
    def test_delete_returns_204(self):
        created = client.post("/expenses", json=VALID_EXPENSE).json()
        res = client.delete(f"/expenses/{created['id']}")
        assert res.status_code == 204
        assert len(client.get("/expenses").json()) == 0

    def test_delete_nonexistent_returns_404(self):
        res = client.delete("/expenses/does-not-exist")
        assert res.status_code == 404

    def test_delete_idempotency_key_not_reused_after_delete(self):
        """Deleting an expense doesn't invalidate the idempotency key."""
        key = "idem-del-test"
        created = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key}).json()
        client.delete(f"/expenses/{created['id']}")
        # Same key still returns cached response (correct — idempotency is about request dedup)
        res = client.post("/expenses", json=VALID_EXPENSE, headers={"X-Idempotency-Key": key})
        assert res.json()["id"] == created["id"]


# ─── Summary ──────────────────────────────────────────────────────────────────
class TestSummary:
    def test_summary_groups_by_category(self):
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "amount": 100})
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "amount": 200})
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Transportation", "amount": 50})
        res = client.get("/expenses/summary")
        assert res.status_code == 200
        data = {r["category"]: r for r in res.json()}
        assert data["Food & Dining"]["total"] == "300.00"
        assert data["Food & Dining"]["count"] == 2
        assert data["Transportation"]["total"] == "50.00"

    def test_summary_empty(self):
        res = client.get("/expenses/summary")
        assert res.status_code == 200
        assert res.json() == []

    def test_summary_date_range(self):
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "amount": 100, "date": "2024-01-10"})
        client.post("/expenses", json={**VALID_EXPENSE, "category": "Food & Dining", "amount": 999, "date": "2024-06-01"})
        res = client.get("/expenses/summary?date_from=2024-01-01&date_to=2024-02-01")
        data = {r["category"]: r for r in res.json()}
        assert data["Food & Dining"]["total"] == "100.00"
