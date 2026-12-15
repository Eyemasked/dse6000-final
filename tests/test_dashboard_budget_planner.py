"""Headless Budget Planner regression tests using the dashboard's local CSVs."""
import unittest

from dashboard import budget_planner as planner


class BudgetPlannerTests(unittest.TestCase):
    def setUp(self):
        self.layout = planner.layout()
        self.rows = self.layout["budget-input"].data

    def test_history_excludes_gasoline(self):
        rows, columns, hidden, _ = planner.expense_visibility("history", self.rows, None)
        self.assertFalse(hidden)
        self.assertEqual(self.layout["gasoline-note"].children,
                         "Historical gasoline CPI is unavailable so excluded from historical comparison.")
        self.assertEqual([row["expense"] for row in rows],
                         ["Shelter", "Food (broad CPI)", "Electricity", "Motor vehicle insurance"])
        self.assertEqual(columns, ["rate"])
        result = planner.budget(rows, "history", "2015-12-01", "2025-12-01", 4500)
        self.assertIn("$2,425.00", str(result.children[0]))
        for panel in result.children[1:3]:
            self.assertNotIn("Gasoline", panel.children[0].figure.data[0].x)

    def test_future_keeps_edited_gasoline_after_history(self):
        gas = next(row for row in self.rows if row["expense"] == "Gasoline")
        gas.update(amount=300, rate=10)
        history, _, _, saved = planner.expense_visibility("history", self.rows, None)
        history[-1]["amount"] = 195
        rows, columns, hidden, _ = planner.expense_visibility("future", history, saved)
        self.assertTrue(hidden)
        self.assertEqual(columns, [])
        self.assertEqual(rows[-1]["amount"], 195)
        self.assertEqual(rows[3], gas)
        result = planner.budget(rows, "future", None, None, 4500)
        waterfall = result.children[2].children[0].figure.data[0]
        self.assertAlmostEqual(dict(zip(waterfall.x, waterfall.y))["Gasoline"], 30)
