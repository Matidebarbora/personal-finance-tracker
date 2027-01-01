"""API tests. Run with the project venv: .venv/bin/python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from fastapi.testclient import TestClient
    from web import server
except ImportError:  # the TUI-only setup has no web packages
    server = None

import core

TX = {"acc": "TCN", "type": "Expense", "cat": "Cuentas Fijas", "desc": "Enel", "amt": 100,
      "status": "Unpaid", "date": "2026-12-10"}


@unittest.skipIf(server is None, "fastapi not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(core, "DB_NAME", os.path.join(tmp.name, "test.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        core.init_db()
        core.add_category("TCN", "Expense", "Cuentas Fijas", "Enel")
        self.api = TestClient(server.app, base_url="http://127.0.0.1", headers={"X-Wallet": "1"})

    def period(self, p="2026-12"):
        return self.api.get(f"/api/period/{p}").json()

    def test_group_budget(self):
        body = {"acc": "TCN", "cat": "Cuentas Fijas", "amt": 5000}
        self.assertEqual(self.api.put("/api/period/2026-12/budget", json=body).status_code, 200)
        self.assertEqual(self.period()["budgets"], [body])
        self.assertEqual(self.api.put("/api/period/2026-12/budget", json={**body, "cat": "Nada"}).status_code, 404)
        self.assertEqual(self.api.put("/api/period/2026-12/budget", json={**body, "amt": -1}).status_code, 422)

    def test_uncheck_many(self):
        body = {"acc": "CC", "type": "Expense", "cat": "Egresos", "desc": "Luz", "amt": 10,
                "status": "Paid", "date": "2026-03-10"}
        self.api.post("/api/transactions", json=body, headers={"X-Wallet": "1"})
        tx_id = core.get_transactions("2026-03")[-1][0]
        core.toggle_transaction_checked(tx_id)
        res = self.api.post("/api/transactions/uncheck", json={"ids": [tx_id]}, headers={"X-Wallet": "1"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(core.get_transactions("2026-03")[-1][9], 0)

    def test_browser_must_revalidate(self):
        self.assertEqual(self.api.get("/api/meta").headers["cache-control"], "no-cache")

    def test_create_toggle_edit_delete(self):
        self.assertEqual(self.api.post("/api/transactions", json=TX).json(), {"period": "2026-12"})
        tx_id = self.period()["transactions"][0]["id"]
        self.assertEqual(self.period()["balances"]["real_expected"], -100)
        self.api.post(f"/api/transactions/{tx_id}/toggle-paid")
        self.api.post(f"/api/transactions/{tx_id}/toggle-checked")
        data = self.period()
        self.assertEqual((data["transactions"][0]["status"], data["checked"]), ("Paid", 1))
        self.api.put(f"/api/transactions/{tx_id}", json={**TX, "amt": 250})
        self.assertEqual(self.period()["transactions"][0]["amt"], 250)
        self.assertEqual(self.api.delete(f"/api/transactions/{tx_id}").status_code, 200)
        self.assertEqual(self.period()["transactions"], [])

    def test_opening_a_period_brings_only_balance_and_installments(self):
        self.api.post("/api/transactions", json=TX)
        self.assertEqual(self.period("2027-01")["transactions"], [])
        opened = self.api.post("/api/period/2027-01/open").json()
        self.assertEqual([t["desc"] for t in opened["transactions"]], [])

    def items(self):
        return {(i["cat"], i["desc"]): i["id"] for i in self.api.get("/api/meta").json()["items"]}

    def test_edit_tree(self):
        new = {"acc": "TCN", "type": "Expense", "cat": "Cuentas Fijas", "desc": "Agua"}
        self.assertEqual(self.api.post("/api/items", json=new).status_code, 200)
        self.assertEqual(self.api.post("/api/items", json=new).status_code, 409)
        self.assertEqual(self.api.post("/api/items", json={**new, "desc": "  "}).status_code, 422)
        self.api.post("/api/transactions", json=TX)
        enel = self.items()[("Cuentas Fijas", "Enel")]
        self.assertEqual(self.api.patch(f"/api/items/{enel}", json={"name": "Agua"}).status_code, 409)
        self.api.patch(f"/api/items/{enel}", json={"name": "Luz"})
        self.api.post("/api/groups/rename", json={"acc": "TCN", "cat": "Cuentas Fijas", "name": "Casa"})
        tx = self.period()["transactions"][0]
        self.assertEqual((tx["cat"], tx["desc"]), ("Casa", "Luz"))
        self.api.delete(f"/api/items/{enel}")
        self.assertEqual(list(self.items()), [("Casa", "Agua")])
        self.api.post("/api/groups/delete", json={"acc": "TCN", "cat": "Casa"})
        self.assertEqual(self.items(), {})
        self.assertEqual(len(self.period()["transactions"]), 1)  # history is kept

    def test_names_used_by_rules_are_protected(self):
        core.add_category("CC", "Income", "Ingresos", "Saldo Mes Anterior")
        core.add_category("CC", "Expense", "Egresos", "Pago TC Nacional")
        for item_id in (self.items()[("Ingresos", "Saldo Mes Anterior")], self.items()[("Egresos", "Pago TC Nacional")]):
            self.assertEqual(self.api.patch(f"/api/items/{item_id}", json={"name": "X"}).status_code, 409)
        r = self.api.post("/api/groups/rename", json={"acc": "CC", "cat": "Egresos", "name": "X"})
        self.assertEqual(r.status_code, 409)

    def test_bulk_delete(self):
        for _ in range(3):
            self.api.post("/api/transactions", json=TX)
        ids = [t["id"] for t in self.period()["transactions"]]
        self.api.post("/api/transactions/delete", json={"ids": ids[:2]})
        self.assertEqual([t["id"] for t in self.period()["transactions"]], ids[2:])
        self.assertEqual(self.api.post("/api/transactions/delete", json={"ids": []}).status_code, 422)

    def test_dashboard(self):
        self.api.post("/api/transactions", json={**TX, "installments_left": 2})
        d = self.api.get("/api/period/2026-12/dashboard").json()
        self.assertEqual(d["steps"][-1]["to"], -100)
        self.assertEqual(d["categories"], [{"name": "Cuentas Fijas", "total": 100}])
        self.assertEqual(d["months"], [{"period": "2026-12", "total": 100}])
        self.assertEqual(d["installments"][0]["total"], 200)

    def test_rejects_bad_input(self):
        self.assertEqual(self.api.post("/api/transactions", json={**TX, "date": "mañana"}).status_code, 422)
        self.assertEqual(self.api.get("/api/period/2026-13").status_code, 422)
        self.assertEqual(self.api.delete("/api/transactions/999").status_code, 404)

    def test_other_sites_cannot_write_or_read(self):
        bare = TestClient(server.app, base_url="http://127.0.0.1")
        self.assertEqual(bare.post("/api/period/2027-01/open").status_code, 403)
        other = TestClient(server.app, base_url="http://evil.example")
        self.assertEqual(other.get("/api/meta").status_code, 400)


if __name__ == "__main__":
    unittest.main()
