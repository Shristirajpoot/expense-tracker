/* ─── State ─────────────────────────────────── */
let expenses = [];
let currentCategory = "";
let sortDesc = true;
let idempotencyKey = generateUUID();
let toastTimer = null;

/* ─── Utils ─────────────────────────────────── */
function generateUUID() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function formatAmount(amount) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
  }).format(parseFloat(amount));
}

function formatDate(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

function showToast(msg, type = "success") {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className = `toast ${type}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), 3500);
}

function showAlert(id, msg, type) {
  const el = document.getElementById(id);
  el.textContent = msg;
  el.className = `alert ${type}`;
}

function clearAlert(id) {
  const el = document.getElementById(id);
  el.textContent = "";
  el.classList.add("hidden");
}

function setFieldError(fieldId, msg) {
  document.getElementById(fieldId + "-err").textContent = msg;
}

function clearFieldErrors() {
  ["amount", "category", "description", "date"].forEach((f) =>
    setFieldError(f, "")
  );
}

/* ─── API ───────────────────────────────────── */
async function fetchExpenses() {
  showLoading(true);
  clearAlert("list-alert");
  try {
    const params = new URLSearchParams();
    if (currentCategory) params.set("category", currentCategory);
    params.set("sort", sortDesc ? "date_desc" : "date_asc");

    const res = await fetch(`/expenses?${params}`);
    if (!res.ok) throw new Error(`Server error: ${res.status}`);
    expenses = await res.json();
    renderExpenses();
    updateHeaderTotal();
    populateCategoryFilter();
  } catch (err) {
    showAlert("list-alert", "Failed to load expenses. " + err.message, "error");
  } finally {
    showLoading(false);
  }
}

async function submitExpense(data) {
  const btn = document.getElementById("submit-btn");
  const lbl = document.getElementById("btn-label");
  const spinner = document.getElementById("btn-spinner");

  btn.disabled = true;
  lbl.textContent = "Saving…";
  spinner.classList.remove("hidden");
  clearAlert("form-alert");

  try {
    const res = await fetch("/expenses", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(data),
    });

    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: "Unknown error" }));
      const detail = Array.isArray(body.detail)
        ? body.detail.map((e) => e.msg).join(", ")
        : body.detail || "Unknown error";
      showAlert("form-alert", detail, "error");
      return;
    }

    // Success — regenerate key for next submission
    idempotencyKey = generateUUID();
    document.getElementById("expense-form").reset();
    setDefaultDate();
    showToast("Expense added!", "success");
    await fetchExpenses();
  } catch (err) {
    showAlert("form-alert", "Network error. Please try again.", "error");
  } finally {
    btn.disabled = false;
    lbl.textContent = "Add Expense";
    spinner.classList.add("hidden");
  }
}

/* ─── Render ─────────────────────────────────── */
function renderExpenses() {
  const tbody = document.getElementById("expense-tbody");
  const tableWrap = document.getElementById("table-wrap");
  const empty = document.getElementById("empty-state");

  tbody.innerHTML = "";

  if (!expenses.length) {
    tableWrap.classList.add("hidden");
    empty.classList.remove("hidden");
    document.getElementById("count-label").textContent = "0 expenses";
    document.getElementById("total-label").textContent = "₹0.00";
    renderBreakdown([]);
    return;
  }

  empty.classList.add("hidden");
  tableWrap.classList.remove("hidden");

  let total = 0;
  expenses.forEach((e) => {
    const amt = parseFloat(e.amount);
    total += amt;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="td-date">${formatDate(e.date)}</td>
      <td><span class="category-badge">${escHtml(e.category)}</span></td>
      <td class="td-desc" title="${escHtml(e.description)}">${escHtml(e.description)}</td>
      <td class="td-amount">${formatAmount(amt)}</td>
    `;
    tbody.appendChild(tr);
  });

  document.getElementById("count-label").textContent = `${expenses.length} expense${expenses.length !== 1 ? "s" : ""}`;
  document.getElementById("total-label").textContent = formatAmount(total);

  renderBreakdown(expenses);
}

function renderBreakdown(expenses) {
  const el = document.getElementById("category-breakdown");
  if (!expenses.length || currentCategory) {
    el.classList.add("hidden");
    return;
  }

  const map = {};
  expenses.forEach((e) => {
    map[e.category] = (map[e.category] || 0) + parseFloat(e.amount);
  });

  el.innerHTML = Object.entries(map)
    .sort((a, b) => b[1] - a[1])
    .map(
      ([cat, amt]) =>
        `<div class="breakdown-chip">${escHtml(cat)} <span>${formatAmount(amt)}</span></div>`
    )
    .join("");
  el.classList.remove("hidden");
}

function updateHeaderTotal() {
  const total = expenses.reduce((s, e) => s + parseFloat(e.amount), 0);
  document.getElementById("header-total").textContent =
    expenses.length ? `Total: ${formatAmount(total)}` : "No expenses";
}

function showLoading(on) {
  document.getElementById("loading").classList.toggle("hidden", !on);
  if (on) {
    document.getElementById("table-wrap").classList.add("hidden");
    document.getElementById("empty-state").classList.add("hidden");
  }
}

async function populateCategoryFilter() {
  try {
    const res = await fetch("/categories");
    if (!res.ok) return;
    const cats = await res.json();
    const sel = document.getElementById("filter-category");
    const existing = new Set(
      Array.from(sel.options).map((o) => o.value)
    );
    cats.forEach((c) => {
      if (!existing.has(c)) {
        const opt = document.createElement("option");
        opt.value = c;
        opt.textContent = c;
        sel.appendChild(opt);
      }
    });
    sel.value = currentCategory;
  } catch (_) {}
}

function escHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ─── Form validation ────────────────────────── */
function validateForm(data) {
  clearFieldErrors();
  let valid = true;
  if (!data.amount || isNaN(data.amount) || parseFloat(data.amount) <= 0) {
    setFieldError("amount", "Enter a valid positive amount");
    valid = false;
  }
  if (parseFloat(data.amount) > 10_000_000) {
    setFieldError("amount", "Amount seems too large");
    valid = false;
  }
  if (!data.category) {
    setFieldError("category", "Please select a category");
    valid = false;
  }
  if (!data.description.trim()) {
    setFieldError("description", "Description is required");
    valid = false;
  }
  if (!data.date) {
    setFieldError("date", "Date is required");
    valid = false;
  }
  return valid;
}

/* ─── Setup ──────────────────────────────────── */
function setDefaultDate() {
  const dateInput = document.getElementById("date");
  dateInput.value = new Date().toISOString().split("T")[0];
}

document.addEventListener("DOMContentLoaded", () => {
  setDefaultDate();
  fetchExpenses();

  /* Form submit */
  document.getElementById("expense-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const data = {
      amount: parseFloat(document.getElementById("amount").value),
      category: document.getElementById("category").value,
      description: document.getElementById("description").value.trim(),
      date: document.getElementById("date").value,
    };
    if (validateForm(data)) submitExpense(data);
  });

  /* Category filter */
  document.getElementById("filter-category").addEventListener("change", (e) => {
    currentCategory = e.target.value;
    fetchExpenses();
  });

  /* Sort toggle */
  document.getElementById("sort-btn").addEventListener("click", () => {
    sortDesc = !sortDesc;
    document.getElementById("sort-btn").textContent = sortDesc
      ? "📅 Newest First"
      : "📅 Oldest First";
    fetchExpenses();
  });

  /* Refresh */
  document.getElementById("refresh-btn").addEventListener("click", fetchExpenses);
});
