"""Local web API for the wallet. All money rules live in core.py; this only shapes them as JSON.

Run: .venv/bin/python web/server.py   (WALLET_DB=/path/to/other.db to use another database)
"""
import os
import sys
from datetime import date
from typing import Annotated, Literal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fastapi import FastAPI, HTTPException, Path, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, field_validator

import core

core.DB_NAME = os.environ.get("WALLET_DB", os.path.join(ROOT, "finances.db"))

app = FastAPI(title="Wallet")
# Local app with personal data: refuse other host names (DNS rebinding) ...
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def require_app_header(request: Request, call_next):
    # ... and writes without our header, which other websites can't send (no CORS is configured).
    if request.method not in ("GET", "HEAD") and request.headers.get("x-wallet") != "1":
        return JSONResponse({"detail": "Missing X-Wallet header"}, status_code=403)
    response = await call_next(request)
    # Without this the browser may reuse the old page after a rebuild.
    response.headers["Cache-Control"] = "no-cache"
    return response


PERIOD = Path(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class TransactionIn(BaseModel):
    acc: Literal["CC", "TCN", "TCI"]
    type: Literal["Income", "Expense"]
    cat: str = Field(min_length=1)
    desc: str = Field(min_length=1)
    amt: float = Field(allow_inf_nan=False)
    status: Literal["Paid", "Unpaid"]
    date: str
    note: str = ""
    installments_left: int = Field(default=0, ge=0)

    @field_validator("date")
    @classmethod
    def iso_date(cls, value):
        date.fromisoformat(value)
        if len(value) != 10:
            raise ValueError("date must be YYYY-MM-DD")
        return value


def as_dict(tx):
    keys = ("id", "period", "acc", "type", "cat", "desc", "amt", "status", "note", "checked", "date",
            "installments_left")
    return dict(zip(keys, tx))


def node(key, name, level, txs, net=False, **extra):
    actual, expected = core.window_totals(txs, net=net)
    return {"key": key, "name": name, "level": level, "ids": [t[0] for t in txs],
            "actual": actual, "expected": expected,
            "checked": all(t[9] for t in txs), **extra}  # empty = reviewed


def build_tree(txs):
    """Account > category > item. A category with a single item is shown as one row."""
    categories = core.get_categories()
    tree = [node("all", "Todo", 0, txs, net=True)]
    for acc, acc_name in core.ACCOUNT_NAMES.items():
        acc_txs = [t for t in txs if t[2] == acc]
        tree.append(node(acc, acc_name, 0, acc_txs, net=True))
        for cat in sorted({c[3] for c in categories if c[1] == acc}):
            items = sorted((c for c in categories if c[1] == acc and c[3] == cat), key=lambda c: c[4])
            cat_txs = [t for t in acc_txs if t[4] == cat]
            tree.append(node(f"{acc}/{cat}", cat, 1, cat_txs))
            if len(items) > 1:
                for c in items:
                    tree.append(node(f"{acc}/{cat}/{c[0]}", c[4], 2, [t for t in cat_txs if t[5] == c[4]]))
    return tree


def period_payload(period):
    txs = core.get_transactions(period)
    return {
        "period": period,
        "window": core.period_window(period),
        "balances": core.compute_balances(period, txs),
        "checked": sum(1 for t in txs if t[9]),
        "tree": build_tree(txs),
        "budgets": [{"acc": a, "cat": c, "amt": v} for (a, c), v in core.get_budgets(period).items()],
        "transactions": [as_dict(t) for t in sorted(txs, key=lambda t: (t[10] or "", t[0]))],
    }


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ItemIn(BaseModel):
    acc: Literal["CC", "TCN", "TCI"]
    type: Literal["Income", "Expense"]
    cat: Name
    desc: Name


class ItemName(BaseModel):
    name: Name


class GroupRef(BaseModel):
    acc: Literal["CC", "TCN", "TCI"]
    cat: str


class GroupName(GroupRef):
    name: Name


class BudgetIn(GroupRef):
    amt: float | None = Field(ge=0, allow_inf_nan=False)


class Ids(BaseModel):
    ids: list[int] = Field(min_length=1)


def find_item(item_id):
    for c in core.get_categories():
        if c[0] == item_id:
            return dict(zip(("id", "acc", "type", "cat", "desc"), c))
    raise HTTPException(404, "El ítem no existe")


def group_items(acc, cat):
    items = [c for c in core.get_categories() if c[1] == acc and c[3] == cat]
    if not items:
        raise HTTPException(404, "El grupo no existe")
    return items


def refuse_duplicate(acc, cat, desc):
    if any(c[1] == acc and c[3] == cat and c[4] == desc for c in core.get_categories()):
        raise HTTPException(409, "Ya existe un ítem con ese nombre en el grupo")


@app.post("/api/items")
def create_item(item: ItemIn):
    refuse_duplicate(item.acc, item.cat, item.desc)
    core.add_category(item.acc, item.type, item.cat, item.desc)
    return {}


@app.patch("/api/items/{item_id}")
def rename_item(item_id: int, body: ItemName):
    item = find_item(item_id)
    if body.name == item["desc"]:
        return {}
    if core.is_protected_item(item["desc"]):
        raise HTTPException(409, "Las reglas de la app dependen de este nombre; no se puede cambiar")
    refuse_duplicate(item["acc"], item["cat"], body.name)
    core.update_leaf_name(item_id, item["acc"], item["cat"], item["desc"], body.name)
    return {}


@app.delete("/api/items/{item_id}")
def remove_item(item_id: int):
    find_item(item_id)
    core.delete_category(item_id)
    return {}


@app.post("/api/groups/rename")
def rename_group(body: GroupName):
    group_items(body.acc, body.cat)
    if body.name == body.cat:
        return {}
    if core.is_protected_group(body.acc, body.cat):
        raise HTTPException(409, "El cálculo del real esperado depende de este nombre; no se puede cambiar")
    if any(c[1] == body.acc and c[3] == body.name for c in core.get_categories()):
        raise HTTPException(409, "Ya existe un grupo con ese nombre en la cuenta")
    core.update_category_group_name(body.acc, body.cat, body.name)
    return {}


@app.post("/api/groups/delete")
def remove_group(body: GroupRef):
    group_items(body.acc, body.cat)
    core.delete_category_group(body.acc, body.cat)
    return {}


@app.post("/api/transactions/delete")
def remove_transactions(body: Ids):
    core.delete_transactions(body.ids)
    return {}


@app.post("/api/transactions/uncheck")
def uncheck_transactions(body: Ids):
    core.uncheck_transactions(body.ids)
    return {}


def require_transaction(tx_id):
    if not core.transaction_exists(tx_id):
        raise HTTPException(404, "Transaction not found")


@app.get("/api/meta")
def meta():
    return {"periods": core.get_periods(), "current": core.get_current_period(),
            "accounts": core.ACCOUNT_NAMES,
            "items": [dict(zip(("id", "acc", "type", "cat", "desc"), c)) for c in core.get_categories()]}


@app.get("/api/period/{period}")
def read_period(period: str = PERIOD):
    return period_payload(period)


@app.get("/api/period/{period}/dashboard")
def dashboard(period: str = PERIOD):
    txs = core.get_transactions(period)
    return {
        "steps": core.balance_steps(core.compute_balances(period, txs)),
        "months": [{"period": p, "total": total} for p, total in core.spending_by_period(period)],
        "categories": [{"name": n, "total": total} for n, total in core.spending_by_category(txs)],
        "groups": [{**g, "account": core.ACCOUNT_NAMES[g["account"]]}
                   for g in core.get_group_summaries(period) if g["expected"]],
        "installments": core.pending_installments(txs),
    }


@app.get("/api/period/{period}/breakdown")
def breakdown(period: str = PERIOD):
    return core.balance_breakdown(period)


@app.post("/api/period/{period}/open")
def open_period(period: str = PERIOD):
    """Same as landing on a month in the TUI: an empty one is filled from the previous one."""
    core.carry_forward_period(period)
    return period_payload(period)


@app.put("/api/period/{period}/budget")
def set_budget(body: BudgetIn, period: str = PERIOD):
    group_items(body.acc, body.cat)
    core.set_budget(period, body.acc, body.cat, body.amt)
    return {}


@app.post("/api/transactions")
def create_transaction(tx: TransactionIn):
    return {"period": core.save_transaction({"id": None, **tx.model_dump()})}


@app.put("/api/transactions/{tx_id}")
def edit_transaction(tx_id: int, tx: TransactionIn):
    require_transaction(tx_id)
    return {"period": core.save_transaction({"id": tx_id, **tx.model_dump()})}


@app.delete("/api/transactions/{tx_id}")
def remove_transaction(tx_id: int):
    require_transaction(tx_id)
    core.delete_transaction(tx_id)
    return {}


@app.post("/api/transactions/{tx_id}/toggle-paid")
def toggle_paid(tx_id: int):
    require_transaction(tx_id)
    core.toggle_transaction_status(tx_id)
    return {}


@app.post("/api/transactions/{tx_id}/toggle-checked")
def toggle_checked(tx_id: int):
    require_transaction(tx_id)
    core.toggle_transaction_checked(tx_id)
    return {}


DIST = os.path.join(ROOT, "web", "frontend", "dist")
if os.path.isdir(DIST):
    app.mount("/", StaticFiles(directory=DIST, html=True))

if __name__ == "__main__":
    import uvicorn

    core.init_db()
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8765")))
