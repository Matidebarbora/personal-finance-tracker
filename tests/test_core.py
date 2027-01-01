"""Tests for the business rules. Run with: python3 -m unittest discover -s tests"""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core


class DBTest(unittest.TestCase):
    """Each test gets its own empty database, never the real finances.db."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(core, "DB_NAME", os.path.join(tmp.name, "test.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        core.init_db()

    def add(self, desc, amount=100, period="2026-12", acc="TCN", kind="Expense",
            cat="Cuentas Fijas", status="Unpaid", installments=0):
        core.add_transaction(period, acc, kind, cat, desc, amount, status, "", period + "-10", installments)

    def rows(self, period):
        return {tx[5]: tx for tx in core.get_transactions(period)}

    def data(self, desc, day, tx_id=None):
        return dict(id=tx_id, acc="TCN", type="Expense", cat="Varios", desc=desc, amt=5,
                    status="Paid", note="", date=day, installments_left=0)


class PeriodTests(unittest.TestCase):
    def test_statement_closes_on_the_24th(self):
        self.assertEqual(core.period_for_date("2026-06-24"), "2026-06")
        self.assertEqual(core.period_for_date("2026-06-25"), "2026-07")
        self.assertEqual(core.period_for_date("2026-12-30"), "2027-01")

    def test_range_label_crosses_the_year(self):
        self.assertEqual(core.period_range_label("2027-01"), "25 Dec - 24 Jan")

    def test_current_period_follows_the_statement(self):
        with mock.patch.object(core, "date", wraps=date) as fake:
            fake.today.return_value = date(2026, 12, 30)
            self.assertEqual(core.get_current_period(), "2027-01")


class PeriodListTests(DBTest):
    def test_old_periods_with_data_stay_listed(self):
        self.add("Vieja", period="2020-01")
        periods = core.get_periods()
        self.assertEqual(periods[0], "2020-01")
        self.assertIn(core.get_current_period(), periods)


class BalanceTests(DBTest):
    def setUp(self):
        super().setUp()
        cc = dict(acc="CC", cat="Egresos")
        self.add("Sueldo", 1000, acc="CC", kind="Income", cat="Ingresos", status="Paid")
        self.add("Bono", 200, acc="CC", kind="Income", cat="Ingresos")
        self.add("Arriendo", 300, status="Paid", **cc)
        self.add("Gastos comunes", 50, **cc)
        self.add("Enel", 100, status="Paid")
        self.add("Netflix", 60)
        self.add("Compra", 20, acc="TCI")

    def test_real_expected(self):
        b = core.compute_balances("2026-12")
        self.assertEqual(b["current_bcc"], 700)
        self.assertEqual(b["income_unpaid"], 200)
        self.assertEqual((b["tcn"], b["tci"], b["cc_unpaid"]), (160, 20, 50))
        self.assertEqual(b["real_expected"], 670)

    def test_window_totals(self):
        txs = core.get_transactions("2026-12")
        self.assertEqual(core.window_totals([t for t in txs if t[2] == "TCN"]), (100, 160))
        self.assertEqual(core.window_totals([t for t in txs if t[2] == "CC"], net=True), (700, 850))

    def test_group_summaries(self):
        core.add_category("TCN", "Expense", "Cuentas Fijas", "Enel")
        [group] = core.get_group_summaries("2026-12")
        self.assertEqual((group["actual"], group["expected"]), (100, 160))


class BarTests(unittest.TestCase):
    def test_leftover_fills_the_bar(self):
        pcts, leftover, over = core.compute_bcc_bar_segments(10, 20, 30, 100)
        self.assertEqual((pcts, leftover, over), ([10, 20, 30], 40, False))

    def test_overspent_never_overflows(self):
        pcts, leftover, over = core.compute_bcc_bar_segments(100, 200, 100, 200)
        self.assertEqual((sum(pcts), leftover, over), (100, 0, True))


class CarryForwardTests(DBTest):
    def test_only_the_balance_comes_over(self):
        self.add("Sueldo", 1000, acc="CC", kind="Income", status="Paid")
        self.add("Arriendo", 300, acc="CC", status="Paid")
        self.add("Saldo Mes Anterior", 9999, acc="CC", kind="Income")
        core.carry_forward_period("2027-01")
        rows = self.rows("2027-01")
        self.assertEqual(set(rows), {"Saldo Mes Anterior"})
        self.assertEqual((rows["Saldo Mes Anterior"][6], rows["Saldo Mes Anterior"][7]), (700, "Unpaid"))

    def test_balance_is_created_from_the_tree_if_the_row_is_missing(self):
        core.add_category("CC", "Income", "Ingresos", "Saldo Mes Anterior")
        self.add("Sueldo", 500, acc="CC", kind="Income", status="Paid")
        core.carry_forward_period("2027-01")
        self.assertEqual(self.rows("2027-01")["Saldo Mes Anterior"][6], 500)

    def test_does_not_touch_a_period_with_rows(self):
        self.add("Iphone", installments=3)
        self.add("Manual", period="2027-01")
        core.carry_forward_period("2027-01")
        self.assertEqual(set(self.rows("2027-01")), {"Manual"})

    def test_installments_count_down_and_stop(self):
        self.add("Iphone", installments=2)
        core.carry_forward_period("2027-01")
        self.assertEqual(self.rows("2027-01")["Iphone"][11], 1)
        core.carry_forward_period("2027-02")
        self.assertNotIn("Iphone", self.rows("2027-02"))


class SaveTests(DBTest):
    def test_new_row_in_unopened_period_keeps_installments(self):
        self.add("Iphone", installments=3)
        self.assertEqual(core.save_transaction(self.data("Nueva", "2026-12-28")), "2027-01")
        self.assertEqual(set(self.rows("2027-01")), {"Iphone", "Nueva"})

    def test_moving_a_row_does_not_duplicate_it(self):
        self.add("Enel")
        self.add("Compra", installments=3)
        tx_id = self.rows("2026-12")["Compra"][0]
        core.save_transaction(self.data("Compra", "2026-12-28", tx_id))
        self.assertEqual(set(self.rows("2026-12")), {"Enel"})
        self.assertEqual([t[5] for t in core.get_transactions("2027-01")], ["Compra"])


class BudgetTests(DBTest):
    def test_amount_carries_to_later_periods_until_changed(self):
        key = ("TCN", "Super")
        core.set_budget("2026-12", *key, 100)
        self.assertEqual(core.get_budgets("2027-03"), {key: 100})
        core.set_budget("2027-02", *key, 80)
        self.assertEqual([core.get_budgets(p)[key] for p in ("2026-12", "2027-01", "2027-03")], [100, 100, 80])
        core.set_budget("2027-03", *key, None)
        self.assertEqual(core.get_budgets("2027-04"), {})
        self.assertEqual(core.get_budgets("2027-02"), {key: 80})

    def test_set_change_clear_and_rename(self):
        core.set_budget("2027-01", "TCN", "Super", 100)
        core.set_budget("2027-01", "TCN", "Super", 250)
        core.update_category_group_name("TCN", "Super", "Comida")
        self.assertEqual(core.get_budgets("2027-01"), {("TCN", "Comida"): 250})
        self.assertEqual(core.get_budgets("2026-12"), {})
        core.set_budget("2027-01", "TCN", "Comida", None)
        self.assertEqual(core.get_budgets("2027-01"), {})


class BreakdownTests(DBTest):
    def test_sections_add_up_and_show_what_is_still_to_come(self):
        self.add("Sueldo", 1000, acc="CC", kind="Income", cat="Ingresos", status="Paid")
        self.add("Arriendo", 300, acc="CC", cat="Egresos")
        self.add("Otro", 40, acc="CC", cat="Varios")
        self.add("Enel", 100)
        core.add_category("TCN", "Expense", "Cuentas Fijas", "Enel")
        core.set_budget("2026-12", "TCN", "Cuentas Fijas", 250)
        d = core.balance_breakdown("2026-12")
        b = d["balances"]
        self.assertEqual(d["income_paid"]["total"] - d["expense_paid"]["total"], b["current_bcc"])
        self.assertEqual(d["tcn"]["total"] + d["tci"]["total"] + d["cc_unpaid"]["total"], b["committed"])
        self.assertEqual(d["ignored"]["total"], 40)
        [group] = d["tcn"]["groups"]
        self.assertEqual((group["total"], group["extra"]), (250, 150))


class AssumedExpenseTests(DBTest):
    def test_group_without_entries_counts_its_expected_amount(self):
        for acc, cat in (("TCN", "Super"), ("TCI", "Web"), ("CC", "Egresos")):
            core.add_category(acc, "Expense", cat, "x")
            core.set_budget("2026-12", acc, cat, 100)
        core.set_budget("2026-12", "TCN", "Quitado", 999)  # no longer in the tree
        b = core.compute_balances("2026-12")
        self.assertEqual((b["tcn"], b["tci"], b["cc_unpaid"], b["real_expected"]), (100, 100, 100, -300))
        d = core.balance_breakdown("2026-12")
        self.assertEqual(d["tcn"]["total"] + d["tci"]["total"] + d["cc_unpaid"]["total"], b["committed"])

    def test_the_higher_of_expected_and_entered_counts(self):
        core.add_category("TCN", "Expense", "Super", "x")
        core.set_budget("2026-12", "TCN", "Super", 100)
        self.add("x", 30, cat="Super")
        self.assertEqual(core.compute_balances("2026-12")["committed"], 100)
        self.add("x", 90, cat="Super")
        self.assertEqual(core.compute_balances("2026-12")["committed"], 120)

    def test_a_paid_checking_expense_is_not_counted_twice(self):
        core.add_category("CC", "Expense", "Egresos", "x")
        core.set_budget("2026-12", "CC", "Egresos", 100)
        self.add("x", 30, acc="CC", cat="Egresos", status="Paid")
        b = core.compute_balances("2026-12")
        self.assertEqual((b["current_bcc"], b["cc_unpaid"], b["real_expected"]), (-30, 70, -100))


class DashboardTests(DBTest):
    def test_card_payments_are_not_spending(self):
        self.add("Compra", 60)
        self.add("Pago TC Nacional", 500, acc="CC", cat="Egresos")
        txs = core.get_transactions("2026-12")
        self.assertEqual(core.spending_by_category(txs), [("Cuentas Fijas", 60)])
        self.assertEqual(core.spending_by_period("2026-12"), [("2026-12", 60)])
        self.assertEqual(core.spending_by_period("2026-11"), [])

    def test_small_categories_are_grouped(self):
        for n in range(1, 5):
            self.add(f"c{n}", n, cat=f"C{n}")
        txs = core.get_transactions("2026-12")
        self.assertEqual(core.spending_by_category(txs, top=2), [("C4", 4), ("C3", 3), ("Otros", 3)])

    def test_steps_end_at_real_expected(self):
        self.add("Sueldo", 1000, acc="CC", kind="Income", status="Paid")
        self.add("Bono", 200, acc="CC", kind="Income")
        self.add("Compra", 1500)
        b = core.compute_balances("2026-12")
        steps = core.balance_steps(b)
        self.assertEqual(steps[-2]["to"], b["real_expected"])
        self.assertEqual((steps[-1]["to"], b["real_expected"]), (-300, -300))

    def test_installments(self):
        self.add("Iphone", 50, installments=3)
        [item] = core.pending_installments(core.get_transactions("2026-12"))
        self.assertEqual((item["left"], item["total"]), (3, 150))


class CategoryTests(DBTest):
    def test_renaming_a_group_renames_its_history(self):
        core.add_category("TCN", "Expense", "Cuentas Fijas", "Enel")
        self.add("Enel")
        core.update_category_group_name("TCN", "Cuentas Fijas", "Servicios")
        self.assertEqual(self.rows("2026-12")["Enel"][4], "Servicios")
        self.assertEqual(core.get_categories()[0][3], "Servicios")


if __name__ == "__main__":
    unittest.main()
