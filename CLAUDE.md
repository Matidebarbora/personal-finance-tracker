# CLAUDE.md

Personal finance tracker backed by SQLite. Tracks monthly income/expenses across three accounts (a checking account and two credit cards). Two interfaces share the same rules in `core.py`: a **web app** (the main one; new features go here) and the original **Textual TUI**.

## Run

```bash
.venv/bin/python web/server.py     # web app, then open http://127.0.0.1:8765
python3 app.py                     # TUI
```

- Python 3.12. Setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (TUI only: `pip install textual rich`).
- `finances.db` is created/migrated on launch (`init_db()`). It is personal data and gitignored; the GitHub repo is **public**.
- Tests: `.venv/bin/python -m unittest discover -s tests` (core and API; without the web packages the API tests are skipped). They use temporary databases, never the real one.
- `WALLET_DB=/path/copy.db` points the server at another database. **Always try changes on a copy**, and back up `finances.db` before editing real data.
- TUI changes can be checked headless with Textual's pilot (`FinanceTrackerApp().run_test(size=(120, 40))`).

## Web app

FastAPI (`web/server.py`) + React/Vite (`web/frontend/`), local only. Writes require the `X-Wallet` header and only localhost host names are accepted.

```bash
(cd web/frontend && npm install && npm run build)   # after changing the frontend
```

- A frontend change only needs a page reload after building; a change to `server.py` or `core.py` needs the server restarted (quit and reopen `Wallet.app`). New tables appear only after that restart.
- `scripts/make_app.sh` builds `~/Applications/Wallet.app` (stay-open AppleScript applet: starts the server, opens the browser, quitting stops it; logs in `~/Library/Logs/Wallet.log`). It opens the page with the build time in the URL, and the server sends `Cache-Control: no-cache`, so the browser never shows an outdated build. Rebuild the app if the project folder moves.
- **Layout**: collapsible account/group tree (state in localStorage), light and dark themes, month balances in a fixed footer. On wide windows only the table rows scroll.
- **Table header** (for the selected tree node): search by amount or text, "Destildar revisados" (clears ticks on the visible rows), "Borrar entradas" (deletes the node's rows in that period), the node's paid/entered totals, and for expense groups the hand-typed "Gasto esperado" with a progress bar (entered / expected, paid or not; red when exceeded).
- **Adding a row**: the date defaults to inside the period on screen, the dialog warns when the date belongs to another period, and saving never switches period by itself (that looked like data loss).
- **Footer → breakdown** (`#resumen`): the fixed footer shows only labels and figures and is one button; it opens `Breakdown.jsx`, fed by `core.balance_breakdown()`: the rows behind each figure, unpaid CC expenses outside `Egresos` (not counted), and, in groups below their expected amount, what is still missing.
- **Dashboard** (`#dashboard`): how CURRENT BCC becomes REAL EXPECTED, spending by period and category, group paid/entered, pending installments. Aggregations live in `core.py`; "spending" excludes `Pago TC ...` rows so card purchases are not counted twice.
- Renaming `Saldo Mes Anterior`, `Pago TC ...` and CC `Egresos` is refused, because the rules match them by name.

## Architecture

- **`core.py`** — business rules and data access, no UI imports (budgets included): periods, SQLite functions (each opens its own connection), carry-forward, `save_transaction`, `compute_balances`, `window_totals`, group summaries. Any new interface goes through this module; don't compute money figures in UI code.
- **`app.py`** — the Textual TUI: theme and palette, modals, `DashboardScreen`, `FinanceTrackerApp`.
- **`web/server.py`** — JSON API over `core.py`; only validates and shapes data.
- **`web/frontend/src/`** — `App.jsx` (layout, tree, table, footer), `Dashboard.jsx`, `Dialogs.jsx`, `Chart.jsx`, `api.js`, `styles.css`.
- **`tests/test_core.py`**, **`tests/test_web.py`**.

### Accounts (hardcoded)
`ACCOUNT_NAMES = {"CC": "Cuenta Corriente", "TCN": "TC Nacional", "TCI": "TC Internacional"}` and `acc_order = ["CC", "TCN", "TCI"]` in `build_tree_structure`. These three are fixed — the root accounts can't be deleted. CC is the checking account; TCN/TCI are credit cards.

## Data model

Tables, all created/migrated in `init_db()` (migrations are inline `ALTER TABLE` guarded by `PRAGMA table_info`):

- **transactions**: `id, period, account, type, category, description, amount, status, note, checked, date, installments_left`
  - `period` = `"YYYY-MM"` (a **statement** month, not a calendar month — see below); `type` ∈ {`Income`, `Expense`}; `status` ∈ {`Paid`, `Unpaid`}; `checked` = 0/1 (month-end reconciliation tick); `date` = `"YYYY-MM-DD"` (the real transaction date); `installments_left` = 0 for normal/recurring rows, or a positive int for an installment purchase (see below).
  - When reading via `get_transactions()`, tuple indices matter throughout the code: `tx[2]=account, tx[3]=type, tx[4]=category, tx[5]=description, tx[6]=amount, tx[7]=status, tx[8]=note, tx[9]=checked, tx[10]=date, tx[11]=installments_left`. **Append-only**: new columns go at the end of the SELECT so these indices never shift.
- **categories**: `id, account, type, category, description, is_fixed`
  - Defines the tree structure (the catalog of line items). `is_fixed` is **dead** — the pinning feature was removed; the column is kept only so existing DBs still load.
- **budgets**: `period, account, category, amount` — the hand-typed "Gasto esperado" per group (web only). An amount applies from its period onwards until another is typed (`get_budgets` reads the latest at or before the period; a NULL amount records a cleared one). Each expense group counts the **higher** of its amount and its entries (`assumed_expenses` adds what is missing, applied in `compute_balances`, so footer, breakdown, dashboard and TUI agree). For checking-account groups, paid entries are already out of the balance, so nothing counts twice.
- **settings**: `key, value` — **unused**. The table is still created in `init_db()` so existing DBs load, but there are no getter/setter helpers and nothing reads it (old DBs may hold a stale `arriendo_proximo_mes` row from the removed rent reserve — ignore it).

## Key behaviors (non-obvious)

Rules apply to both interfaces; widget names (modals, `Ctrl+…` keys, tree building) refer to the TUI.

- **Tree = Account → Category → Leaf**, built in `build_tree_structure()`. A **two-pass** build aligns the green ✓ ticks to a shared column (`tick_col` derived from the widest node + `tree.guide_depth`).
- **Smart-flatten**: a category with exactly **one** item is *promoted* — rendered directly at the account level using the **category name** (not the item name), with `data["is_promoted"]=True` and no expand arrow. Multi-item categories stay as groups. Promoted nodes behave as leaves for filtering/add, but rename/delete/subtotal use the **category** name. Adding a 2nd item auto-re-nests on next rebuild.
- **New periods start empty** (`carry_forward_period`): when you land on a period with **no** transactions, only two things are created from the most recent prior period, as Unpaid: `Saldo Mes Anterior` and pending installments. Recurring line items are **not** copied (the user's choice). No-op if the period already has any rows. Triggered in `on_mount`, `on_period_changed`, and in `save_transaction` for the target period *before* writing (`exclude_id` avoids duplicating a row being moved).
- **Cross-period traceability**: the new period's `Saldo Mes Anterior` row (account `CC`, type `Income`) is set to the **prior period's CURRENT BCC** (`compute_current_bcc()`, PAID CC transactions only), so each period's starting balance is the real settled result of the previous one, not a stale manual number. This must be CURRENT BCC and *not* REAL EXPECTED: REAL EXPECTED is a projection that already subtracts this period's pending card statements and unpaid Egresos (and adds unpaid income) — carrying that forward would count those same items again once they settle as real transactions next period. Not clamped at 0: a negative CURRENT BCC carries forward as a negative "income" row (honestly showing the next period starts in the hole), which is why the table colors income red instead of green when `amount < 0`. `compute_balance_components()` is the single shared formula used by both the UI (`calculate_balances`) and this handoff path — don't reimplement the BCC/TCN/TCI/unpaid math a third time.
- **Installment purchases** (`installments_left`): set on a transaction via the "Cuotas restantes" field in `TransactionModal` (0/blank = normal recurring row, unaffected). On each carry-forward, a row with `installments_left > 0` is copied with the count **decremented by 1**; a row already at `1` is treated as the final installment and is **not** carried forward again, so the item silently stops appearing in future periods once paid off. Rows without installments are never carried. The underlying `categories` entry (e.g. "Iphone") isn't touched — the leaf still exists in the tree for manual re-use, it just has no transactions once installments run out.
- **Ticks (`✓`)**: per-transaction `checked` flag (toggle with `Ctrl+T`). A tree node shows a green ✓ when **all** of its transactions are checked (propagates leaf → group → account); a node with no transactions in the period counts as checked. The top bar shows `Checked X of Y`.
- **Statement-anchored periods**: the credit card closes on `STATEMENT_CLOSE_DAY` (the 24th). A transaction's `period` is **derived from its `date`** by `period_for_date()`: day ≤ 24 → that month's statement; day ≥ 25 → next month's. So a charge on 26 Jun files into `2026-07`. The `TransactionModal` collects a date (defaults to today) and shows a live "→ period YYYY-MM" hint; `period` is recomputed on every save. The top bar shows the period's real window via `period_range_label()` (e.g. `25 May - 24 Jun`). Backfill on migration set existing rows to `period + "-15"` (the 15th maps back to the same period, so nothing reshuffles). Mental model: the 5th-of-month paycheck inside a period funds that period's statement, due the 8th of the *next* month.
- **Balances** (`calculate_balances`, shared via `compute_balance_components()`): `CURRENT BCC = CC income − CC expense, PAID only` (`compute_current_bcc()`). `TCN`/`TCI` are each the **full statement total** (paid + unpaid) — treated as a full draw against current funds, not just what's still unpaid. `EGRESOS CC UNPAID` is CC's own `Egresos`-category expenses (e.g. Gastos Comunes) still marked Unpaid this period. `INGRESOS CC UNPAID` is CC income still marked Unpaid (e.g. a paycheck not yet received). `REAL EXPECTED = CURRENT BCC + INGRESOS CC UNPAID − TCN − TCI − EGRESOS CC UNPAID` — the projected end-of-period scenario, so *every* pending (not paid) value counts: pending income adds, pending expenses subtract. A dim breakdown line sits above it. The rent reserve (ARRIENDO PRÓX.) is no longer part of this formula. When `REAL EXPECTED < 0` it turns **red with a `⚠ LIFEGUARD` flag** — the user's rule is to fund the statement from current money, so negative means they'd have to dip into next month's pay (emergency only). There is no separate "BCC EXPECTED" (paid+unpaid) metric anymore — it was removed as confusing/unused; only CURRENT BCC (settled) feeds REAL EXPECTED and the Saldo Mes Anterior handoff.
- **Rent reserve (removed)**: REAL EXPECTED used to also subtract an `ARRIENDO PRÓX.` reserve for next month's rent (rent debits on the 3rd, before the 5th paycheck). That deduction, its sidebar label and its click-to-edit manual fallback are gone; rent now only counts as the period's own `Arriendo` CC expense like any other line item. Its helpers (`get_line_item_amount()`, `next_period()`, `get_setting()`/`set_setting()`, `ARRIENDO_COLOR`) were deleted too.

## TUI dashboard (`Ctrl+D`)

`DashboardScreen` is a separate full-screen `Screen` (pushed via `action_show_dashboard`, not a modal), snapshotting the period selected on the main screen at open time — it doesn't live-update if you switch periods (there's no period selector on the dashboard itself yet).

- **Color scheme**: deliberately muted ("less cyberpunk") — the title (`#dash-title`) and section titles (`.dash-section-title`) and each group's header are all `DIM_WHITE`/`DIM_WHITE_LOW`, not the accent colors. There's no CURRENT BCC / REAL EXPECTED summary line anymore (removed as redundant with the bar); `real_expected` is still computed because the bar's Disponible/Faltante figure needs it.
- **Per-group rows** (`get_group_summaries()`): every `(account, category)` group — including single-item categories that the tree promotes/flattens — gets a dim-white header plus a bar row built the **same way as the balance bar**: a `.grp-box` (rounded dim-cyan border, fixed `width: 42`) containing one `.grp-fill` `Static` whose `styles.width` is `actual/expected` as a `%` (capped at 100 — never overflows), colored by `group_style()`. The `$actual / $expected` numbers sit to the right of the box (`$actual` turns red when it exceeds `$expected`).
- **"BALANCE GENERAL DEL MES" CURRENT BCC bar**: a single rounded-border box (`#dash-bcc-bar`, dim cyan) spanning the full width — a direct visualization of the REAL EXPECTED formula, not a spending-by-category breakdown. The box's width = 100% = funds = CURRENT BCC + INGRESOS CC UNPAID (so `Disponible` = REAL EXPECTED holds exactly). `compute_bcc_bar_segments()` sizes three fixed inner segments proportionally within it — `Unpaid Cta. Corriente` (gold, = EGRESOS CC UNPAID), `TCN` (purple), `TCI` (teal) — each an actual Textual widget (`Static` with `styles.width` set to a `%` string) rather than a hand-drawn block-character bar, so it's genuinely full-width responsive instead of guessing a fixed character count. The unused remainder is a green "Disponible" segment equal to REAL EXPECTED. If the three commitments exceed funds, they're rescaled to fill exactly 100% (never-overflow rule), there's no leftover segment, and the legend shows a red "⚠ Faltante" figure (= REAL EXPECTED, negative) instead. The four legend entries below (three segments + Disponible/Faltante) sit in one `#dash-legend-row` (`Horizontal`, each `.legend-item` `1fr`), each two lines (name / amount), in the same left-to-right order as the bar segments.

## Conventions

- The owner works in Spanish, reviews each step and approves every commit/push.
- Money figures come from `core.py`; interfaces only format them.
- Opening an empty period writes rows (`Saldo Mes Anterior`, installments), also when just browsing ahead. The balance is fixed at that moment and is not recalculated later.

- DB functions take primitives and open/close their own connection. Keep that pattern; don't introduce a shared global connection.
- Tree node `data` dicts carry the routing flags: `is_account` / `is_category` / `is_leaf` (+ `is_promoted`). Actions branch on these.
- Colors come from the Option-B palette constants and `WALLET_THEME` (registered/applied in `on_mount`). Use the named constants, not raw hex, when adding tree/table styling. Subtle borders are `#222235`.
- Table actions guard on `table.row_count` before reading the cursor (don't wrap in broad `except`). Destructive tree/table deletes go through `ConfirmModal`.
