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

    def test_opening_a_period_carries_forward(self):
        self.api.post("/api/transactions", json=TX)
        self.assertEqual(self.period("2027-01")["transactions"], [])
        opened = self.api.post("/api/period/2027-01/open").json()
        self.assertEqual([t["desc"] for t in opened["transactions"]], ["Enel"])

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
