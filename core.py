"""Business rules and data access for the wallet. No UI imports: every interface
(the Textual TUI today, a web app later) goes through this module."""
import sqlite3
from datetime import date

ACCOUNT_NAMES = {"CC": "Cuenta Corriente", "TCN": "TC Nacional", "TCI": "TC Internacional"}

# --- Periods ---
# Credit-card statement cycle: the card closes on the 24th. A charge dated after the
# 24th belongs to next month's statement; on/before it belongs to this month's.
STATEMENT_CLOSE_DAY = 24

def period_for_date(date_str: str) -> str:
    """Statement-anchored period (YYYY-MM) for a YYYY-MM-DD date."""
    d = date.fromisoformat(date_str)
    if d.day > STATEMENT_CLOSE_DAY:
        y = d.year + (1 if d.month == 12 else 0)
        m = 1 if d.month == 12 else d.month + 1
        return f"{y}-{m:02d}"
    return f"{d.year}-{d.month:02d}"

def period_window(period: str):
    """(first day, last day) of a period's statement window, as ISO dates."""
    y, m = map(int, period.split("-"))
    py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
    return date(py, pm, STATEMENT_CLOSE_DAY + 1).isoformat(), date(y, m, STATEMENT_CLOSE_DAY).isoformat()

def period_range_label(period: str) -> str:
    """Human label for a period's statement window, e.g. '25 May - 24 Jun'."""
    start, end = (date.fromisoformat(d) for d in period_window(period))
    return f"{start.strftime('%d %b')} - {end.strftime('%d %b')}"

def get_current_period():
    """Statement period that today falls in (from the 25th on, that's next month's)."""
    return period_for_date(date.today().isoformat())

def get_periods():
    """6 months back to 12 ahead of the current period, plus any older/later period with data."""
    y, m = map(int, get_current_period().split("-"))
    periods = {f"{y + (m - 1 + i) // 12}-{(m - 1 + i) % 12 + 1:02d}" for i in range(-6, 13)}
    with sqlite3.connect(DB_NAME) as conn:
        periods.update(row[0] for row in conn.execute("SELECT DISTINCT period FROM transactions") if row[0])
    return sorted(periods)

# --- Database ---
DB_NAME = "finances.db"

def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                period TEXT,
                account TEXT,
                type TEXT,
                category TEXT,
                description TEXT,
                amount REAL,
                status TEXT DEFAULT 'Paid',
                note TEXT DEFAULT '',
                date TEXT DEFAULT '',
                installments_left INTEGER DEFAULT 0
            )
        ''')
        # Migrations
        cursor.execute("PRAGMA table_info(transactions)")
        cols = [col[1] for col in cursor.fetchall()]
        if 'period' not in cols:
            cursor.execute(f"ALTER TABLE transactions ADD COLUMN period TEXT DEFAULT '{get_current_period()}'")
        if 'status' not in cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN status TEXT DEFAULT 'Paid'")
        if 'note' not in cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN note TEXT DEFAULT ''")
        if 'checked' not in cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN checked INTEGER DEFAULT 0")
        if 'date' not in cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN date TEXT DEFAULT ''")
            # Backfill a synthetic date inside each row's existing period (the 15th maps
            # back to the same period under the statement rule, so nothing reshuffles).
            cursor.execute("UPDATE transactions SET date = period || '-15' WHERE date IS NULL OR date = ''")
        if 'installments_left' not in cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN installments_left INTEGER DEFAULT 0")
            
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account TEXT,
                type TEXT,
                category TEXT,
                description TEXT,
                is_fixed INTEGER DEFAULT 0
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS budgets (
                period TEXT,
                account TEXT,
                category TEXT,
                amount REAL,
                PRIMARY KEY (period, account, category)
            )
        ''')
        cursor.execute("PRAGMA table_info(categories)")
        if 'is_fixed' not in [col[1] for col in cursor.fetchall()]:
            cursor.execute("ALTER TABLE categories ADD COLUMN is_fixed INTEGER DEFAULT 0")

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        conn.commit()

# Transactions DB Calls
def get_transactions(period):
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute("SELECT id, period, account, type, category, description, amount, status, note, checked, date, installments_left FROM transactions WHERE period = ?", (period,)).fetchall()

def add_transaction(period, account, tx_type, category, description, amount, status="Paid", note="", tx_date="", installments_left=0):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("INSERT INTO transactions (period, account, type, category, description, amount, status, note, date, installments_left) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (period, account, tx_type, category, description, amount, status, note, tx_date, installments_left))

def update_transaction(tx_id, period, account, tx_type, category, description, amount, status, note, tx_date, installments_left):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE transactions SET period=?, account=?, type=?, category=?, description=?, amount=?, status=?, note=?, date=?, installments_left=? WHERE id=?",
                     (period, account, tx_type, category, description, amount, status, note, tx_date, installments_left, tx_id))

def transaction_exists(tx_id):
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute("SELECT 1 FROM transactions WHERE id = ?", (tx_id,)).fetchone() is not None

def delete_transaction(tx_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))

def delete_transactions(tx_ids):
    with sqlite3.connect(DB_NAME) as conn:
        conn.executemany("DELETE FROM transactions WHERE id = ?", [(tx_id,) for tx_id in tx_ids])

def uncheck_transactions(tx_ids):
    """Clear the review tick, to go over these rows again."""
    with sqlite3.connect(DB_NAME) as conn:
        conn.executemany("UPDATE transactions SET checked = 0 WHERE id = ?", [(tx_id,) for tx_id in tx_ids])

def toggle_transaction_status(tx_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE transactions SET status = CASE WHEN status='Paid' THEN 'Unpaid' ELSE 'Paid' END WHERE id=?", (tx_id,))

def toggle_transaction_checked(tx_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE transactions SET checked = CASE WHEN checked=1 THEN 0 ELSE 1 END WHERE id=?", (tx_id,))

def compute_balance_components(period, txs):
    """Shared balance math for a period: (tcn, tci, cc_egresos_unpaid, cc_income_unpaid).
    Used by both the main UI (calculate_balances) and the DashboardScreen, so the two never
    drift apart. tcn/tci are the FULL statement total (paid + unpaid) — REAL EXPECTED treats
    the whole card balance as a draw against current funds, not just what's still unpaid.
    cc_income_unpaid is income still marked Unpaid (e.g. a paycheck not yet received): REAL
    EXPECTED is the projected end-of-period scenario, so pending income counts, same as
    pending expenses do."""
    tcn = sum(tx[6] for tx in txs if tx[2] == 'TCN' and tx[3] == 'Expense')
    tci = sum(tx[6] for tx in txs if tx[2] == 'TCI' and tx[3] == 'Expense')
    cc_egresos_unpaid = sum(tx[6] for tx in txs if tx[2] == 'CC' and tx[3] == 'Expense' and tx[4] == 'Egresos' and tx[7] != 'Paid')
    cc_income_unpaid = sum(tx[6] for tx in txs if tx[2] == 'CC' and tx[3] == 'Income' and tx[7] != 'Paid')
    return tcn, tci, cc_egresos_unpaid, cc_income_unpaid

def compute_current_bcc(txs):
    """Actual settled checking balance: only PAID CC transactions count. Unlike REAL
    EXPECTED, this ignores everything still pending — using REAL EXPECTED for the Saldo Mes
    Anterior handoff would count those items again when they settle next period."""
    cc_paid_incomes = sum(tx[6] for tx in txs if tx[2] == 'CC' and tx[3] == 'Income' and tx[7] == 'Paid')
    cc_paid_expenses = sum(tx[6] for tx in txs if tx[2] == 'CC' and tx[3] == 'Expense' and tx[7] == 'Paid')
    return cc_paid_incomes - cc_paid_expenses

def carry_forward_period(period, exclude_id=None):
    """Start an empty period. Groups begin with nothing in them; only two things come
    from the most recent prior period, as Unpaid:

    - 'Saldo Mes Anterior', set to that period's CURRENT BCC (actual settled checking
      balance, PAID CC transactions only; never REAL EXPECTED, which would count
      pending items twice).
    - Installment purchases, counting down by one. A row with installments_left == 1
      was the final payment and is not generated again.

    No-op if the period already has transactions. exclude_id skips a row that is about
    to be moved into this period."""
    with sqlite3.connect(DB_NAME) as conn:
        if conn.execute("SELECT 1 FROM transactions WHERE period=? LIMIT 1", (period,)).fetchone():
            return
        prev_row = conn.execute("SELECT period FROM transactions WHERE period < ? ORDER BY period DESC LIMIT 1", (period,)).fetchone()
        if not prev_row:
            return
        prev = [tx for tx in get_transactions(prev_row[0]) if tx[0] != exclude_id]
        default_date = f"{period}-15"  # inside the period; user sets the real date on edit

        saldo = next((("CC", "Income", tx[4]) for tx in prev
                      if (tx[2], tx[3], tx[5]) == ("CC", "Income", "Saldo Mes Anterior")), None)
        if not saldo:
            row = conn.execute("SELECT category FROM categories WHERE account='CC' AND type='Income' AND description='Saldo Mes Anterior'").fetchone()
            saldo = row and ("CC", "Income", row[0])

        new_rows = []
        if saldo:
            new_rows.append((period, *saldo, "Saldo Mes Anterior", compute_current_bcc(prev), default_date, 0))
        new_rows += [(period, tx[2], tx[3], tx[4], tx[5], tx[6], default_date, tx[11] - 1)
                     for tx in prev if tx[11] > 1]

        conn.executemany(
            "INSERT INTO transactions (period, account, type, category, description, amount, status, note, checked, date, installments_left) VALUES (?, ?, ?, ?, ?, ?, 'Unpaid', '', 0, ?, ?)",
            new_rows
        )

# --- Expected spending per group, typed by hand ---
def get_budgets(period):
    """Each group keeps its latest amount until another one is typed: the value in
    force for a period is the most recent one at or before it."""
    with sqlite3.connect(DB_NAME) as conn:
        rows = conn.execute("SELECT account, category, amount FROM budgets WHERE period<=? ORDER BY period", (period,)).fetchall()
    latest = {(account, category): amount for account, category, amount in rows}
    return {key: amount for key, amount in latest.items() if amount is not None}

def set_budget(period, account, category, amount):
    """Applies from this period on. amount=None clears it (stored, so that the
    earlier value does not come back)."""
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("INSERT OR REPLACE INTO budgets (period, account, category, amount) VALUES (?, ?, ?, ?)", (period, account, category, amount))

# Categories DB Calls
def get_categories():
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute("SELECT id, account, type, category, description FROM categories ORDER BY category, description").fetchall()

def add_category(account, tx_type, category, description):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("INSERT INTO categories (account, type, category, description) VALUES (?, ?, ?, ?)", (account, tx_type, category, description))

def delete_category(cat_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))

def delete_category_group(account, category):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("DELETE FROM categories WHERE account = ? AND category = ?", (account, category))

def update_category_group_name(account, old_cat, new_cat):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE categories SET category = ? WHERE account = ? AND category = ?", (new_cat, account, old_cat))
        conn.execute("UPDATE transactions SET category = ? WHERE account = ? AND category = ?", (new_cat, account, old_cat))
        conn.execute("UPDATE OR REPLACE budgets SET category = ? WHERE account = ? AND category = ?", (new_cat, account, old_cat))

def update_leaf_name(cat_id, account, category, old_desc, new_desc):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE categories SET description = ? WHERE id = ?", (new_desc, cat_id))
        conn.execute("UPDATE transactions SET description = ? WHERE account = ? AND category = ? AND description = ?", (new_desc, account, category, old_desc))

# --- Balances & summaries ---
def assumed_expenses(period, txs):
    """{(account, category): amount still to add} so that every group with an expected
    amount counts the HIGHER of that amount and its entries. Entries already count on
    their own, so this is only what is missing to reach the expected amount."""
    entered = {}
    for tx in txs:
        entered[(tx[2], tx[4])] = entered.get((tx[2], tx[4]), 0) + tx[6]
    in_tree = {(c[1], c[3]) for c in get_categories() if c[2] == "Expense"}
    return {key: amount - entered.get(key, 0) for key, amount in get_budgets(period).items()
            if key in in_tree and amount > entered.get(key, 0)}

def compute_balances(period, txs=None):
    """Every figure behind REAL EXPECTED for a period, shared by all interfaces."""
    txs = get_transactions(period) if txs is None else txs
    tcn, tci, cc_unpaid, income_unpaid = compute_balance_components(period, txs)
    for (account, _), amount in assumed_expenses(period, txs).items():
        if account == "TCN":
            tcn += amount
        elif account == "TCI":
            tci += amount
        else:
            cc_unpaid += amount
    current_bcc = compute_current_bcc(txs)
    funds = current_bcc + income_unpaid
    return {"current_bcc": current_bcc, "income_unpaid": income_unpaid, "funds": funds,
            "tcn": tcn, "tci": tci, "cc_unpaid": cc_unpaid, "committed": tcn + tci + cc_unpaid,
            "real_expected": funds - tcn - tci - cc_unpaid}

def window_totals(txs, net=False):
    """(actual, expected) for a set of rows: paid only vs everything. With net=True,
    income minus expense (for windows that mix both)."""
    def total(rows):
        if not net:
            return sum(tx[6] for tx in rows)
        return sum(tx[6] if tx[3] == 'Income' else -tx[6] for tx in rows)
    return total([tx for tx in txs if tx[7] == 'Paid']), total(txs)

def save_transaction(data):
    """Insert (data["id"] is None) or update a transaction. The period comes from the date."""
    period = period_for_date(data["date"])
    # Fill the target period first: once it holds any row, carry-forward is a no-op.
    carry_forward_period(period, exclude_id=data["id"])
    fields = (period, data["acc"], data["type"], data["cat"], data["desc"], data["amt"],
              data["status"], data["note"], data["date"], data["installments_left"])
    if data["id"]:
        update_transaction(data["id"], *fields)
    else:
        add_transaction(*fields)
    return period

def compute_bcc_bar_segments(cc_unpaid: float, tcn: float, tci: float, funds: float):
    """Percentage widths for the dashboard's balance bar: the box represents 100% = funds
    (CURRENT BCC + still-unpaid CC income, i.e. everything REAL EXPECTED starts from), and
    cc_unpaid/tcn/tci are drawn as proportional segments inside it — a direct visualization
    of the REAL EXPECTED formula. Under capacity, the unused space is the 'leftover'
    (= REAL EXPECTED) segment. Over capacity (commitments exceed funds), segments are
    rescaled to fill exactly 100% — same never-overflow rule used elsewhere in this app —
    and there's no leftover segment; the caller shows the shortfall as text instead.
    Returns (pcts: list[float] len 3, leftover_pct, overspent)."""
    amounts = [max(0.0, cc_unpaid), max(0.0, tcn), max(0.0, tci)]
    total = sum(amounts)
    overspent = funds <= 0 or total > funds
    baseline = total if overspent else funds
    if baseline <= 0:
        return [0.0, 0.0, 0.0], 0.0, overspent
    pcts = [amt / baseline * 100 for amt in amounts]
    leftover_pct = 0.0 if overspent else max(0.0, 100 - sum(pcts))
    return pcts, leftover_pct, overspent

def get_group_summaries(period):
    """All (account, category) groups for a period, each with its actual (paid) and
    expected (paid+unpaid) totals. Independent of the tree's smart-flatten display —
    every category shows here, promoted-to-a-leaf or not."""
    categories = get_categories()
    txs = get_transactions(period)
    summaries = []
    for acc_key in ["CC", "TCN", "TCI"]:
        acc_categories = [c for c in categories if c[1] == acc_key]
        cat_groups = {}
        for c in acc_categories:
            cat_groups.setdefault(c[3], []).append(c)
        for cat_name in sorted(cat_groups.keys()):
            cat_txs = [tx for tx in txs if tx[2] == acc_key and tx[4] == cat_name]
            summaries.append({
                "account": acc_key,
                "category": cat_name,
                "actual": sum(tx[6] for tx in cat_txs if tx[7] == 'Paid'),
                "expected": sum(tx[6] for tx in cat_txs),
            })
    return summaries

# --- Dashboard aggregations ---
def is_spending(tx):
    """An expense that counts as spending. Card payments ('Pago TC ...') don't: the
    purchases they settle are already counted on the card itself."""
    return tx[3] == 'Expense' and not tx[5].startswith('Pago TC')

def balance_steps(b):
    """The path from CURRENT BCC to REAL EXPECTED as (label, from, to) bars."""
    steps = [{"label": "Saldo actual", "from": 0, "to": b["current_bcc"], "kind": "start"}]
    running = b["current_bcc"]
    for label, delta in (("Ingresos pendientes", b["income_unpaid"]), ("Tarjeta nacional", -b["tcn"]),
                         ("Tarjeta internacional", -b["tci"]), ("Egresos pendientes", -b["cc_unpaid"])):
        steps.append({"label": label, "from": running, "to": running + delta, "kind": "up" if delta >= 0 else "down"})
        running += delta
    steps.append({"label": "Real esperado", "from": 0, "to": b["real_expected"], "kind": "end"})
    return steps

def spending_by_period(last_period, count=8):
    """(period, total) for up to `count` periods with data, ending at last_period."""
    periods = [p for p in get_periods() if p <= last_period]
    totals = [(p, get_transactions(p)) for p in periods]
    return [(p, sum(tx[6] for tx in txs if is_spending(tx))) for p, txs in totals if txs][-count:]

def spending_by_category(txs, top=5):
    """(category, total), largest first; everything past `top` is grouped as 'Otros'."""
    totals = {}
    for tx in txs:
        if is_spending(tx):
            totals[tx[4]] = totals.get(tx[4], 0) + tx[6]
    ranked = sorted(totals.items(), key=lambda item: -item[1])
    rest = sum(amount for _, amount in ranked[top:])
    return ranked[:top] + ([("Otros", rest)] if rest else [])

def pending_installments(txs):
    """Purchases with installments left; `left` includes this period's one."""
    return [{"desc": tx[5], "left": tx[11], "amount": tx[6], "total": tx[6] * tx[11]}
            for tx in txs if tx[11] > 0]

def balance_breakdown(period):
    """The rows behind each balance figure. A group below its expected amount carries
    the difference in "extra", already included in its total."""
    txs = get_transactions(period)
    balances = compute_balances(period, txs)

    def section(key, label, rows):
        groups = {}
        for tx in rows:
            groups.setdefault(tx[4], []).append(
                {"id": tx[0], "desc": tx[5], "amt": tx[6], "date": tx[10], "status": tx[7], "note": tx[8]})
        return {"key": key, "label": label, "total": sum(tx[6] for tx in rows),
                "groups": sorted(({"cat": c, "total": sum(r["amt"] for r in g), "rows": g} for c, g in groups.items()),
                                 key=lambda g: -g["total"])}

    assumed = assumed_expenses(period, txs)

    def add_assumed(data, account):
        for (acc, cat), amount in assumed.items():
            if acc != account:
                continue
            group = next((g for g in data["groups"] if g["cat"] == cat), None)
            if not group:
                group = {"cat": cat, "total": 0, "rows": []}
                data["groups"].append(group)
            group["extra"] = amount
            group["total"] += amount
            data["total"] += amount
        data["groups"].sort(key=lambda g: -g["total"])
        return data

    cc = [tx for tx in txs if tx[2] == "CC"]
    unpaid_expenses = [tx for tx in cc if tx[3] == "Expense" and tx[7] == "Unpaid"]

    return {
        "balances": balances,
        "income_paid": section("income_paid", "Ingresos recibidos", [t for t in cc if t[3] == "Income" and t[7] == "Paid"]),
        "expense_paid": section("expense_paid", "Gastos ya pagados", [t for t in cc if t[3] == "Expense" and t[7] == "Paid"]),
        "income_unpaid": section("income_unpaid", "Ingresos pendientes", [t for t in cc if t[3] == "Income" and t[7] == "Unpaid"]),
        "tcn": add_assumed(section("tcn", ACCOUNT_NAMES["TCN"], [t for t in txs if t[2] == "TCN"]), "TCN"),
        "tci": add_assumed(section("tci", ACCOUNT_NAMES["TCI"], [t for t in txs if t[2] == "TCI"]), "TCI"),
        "cc_unpaid": add_assumed(section("cc_unpaid", "Egresos pendientes", [t for t in unpaid_expenses if t[4] == "Egresos"]), "CC"),
        # Unpaid checking expenses outside "Egresos" are not part of the formula.
        "ignored": section("ignored", "No considerado", [t for t in unpaid_expenses if t[4] != "Egresos"]),
    }

# --- Names the rules depend on ---
def is_protected_group(account, category):
    """CC 'Egresos' feeds EGRESOS CC UNPAID in REAL EXPECTED."""
    return (account, category) == ("CC", "Egresos")

def is_protected_item(description):
    """Carry-forward looks for 'Saldo Mes Anterior'; spending totals skip 'Pago TC ...'."""
    return description == "Saldo Mes Anterior" or description.startswith("Pago TC")
