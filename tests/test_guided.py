import unittest

from unsheet.engine import execute
from unsheet.guided import CUSTOMERS, RECIPES
from unsheet.providers import LocalDemoWorkflowProvider


def table(columns, *rows):
    return {"columns": columns, "rows": [list(row) for row in rows]}


class GuidedWorkflowTests(unittest.TestCase):
    def run_recipe(self, prompt, inputs):
        proposal = LocalDemoWorkflowProvider().generate_workflow(prompt, inputs)
        result = execute(proposal, inputs)
        self.assertEqual(proposal["expected_output_schema"], result["output"]["columns"])
        return result

    def test_sales_excludes_cancelled_and_duplicate_transactions(self):
        prompt = next(key for key in RECIPES if key.startswith("remove duplicate transactions"))
        data = table(
            ["Transaction ID", "status", "region", "revenue"],
            ["T1", "Completed", None, 10], ["T1", "Completed", None, 10],
            ["T2", "Cancelled", "East", 12], ["T3", "Completed", "East", 15],
        )
        result = self.run_recipe(prompt, {"input": data})
        self.assertEqual(result["output"]["rows"], [["Unknown", 10], ["East", 15]])

    def test_customer_revenue_is_not_duplicated_by_duplicate_customer_keys(self):
        transactions = table(
            ["customer_id", "status", "revenue"],
            ["C1", "Completed", 10], ["C1", "Completed", 25], ["C2", "Cancelled", 9], ["C3", "Completed", 1],
        )
        customers = table(["Customer ID"], ["C1"], ["C1"], ["C2"])
        result = self.run_recipe(CUSTOMERS, {"b": customers, "a": transactions})
        self.assertEqual(result["output"]["rows"], [["C1", 35]])

    def test_months_collapse_different_dates(self):
        prompt = next(key for key in RECIPES if key.startswith("convert the order dates"))
        data = table(["order_date", "revenue"], ["2/16/2026", 3], ["2026-01-04", 10], ["1/30/2026", 50])
        result = self.run_recipe(prompt, {"input": data})
        self.assertEqual(result["output"]["rows"], [["2026-01", 60], ["2026-02", 3]])

    def test_department_names_and_employee_ids(self):
        prompt = next(key for key in RECIPES if key.startswith("clean the employee dataset"))
        data = table(["employee_id", "department", "salary"], ["E1", " Engineering ", 90],
                     ["E2", "ENGINEERING", 110], [None, "Engineering", 1000])
        result = self.run_recipe(prompt, {"input": data})
        self.assertEqual(result["output"]["rows"], [["Engineering", 100.0]])

    def test_invoice_duplicates_reported_with_missing_dates(self):
        prompt = next(key for key in RECIPES if key.startswith("identify duplicate invoices"))
        data = table(["invoice_id", "payment_date"], ["I1", None], ["I1", None], ["I2", "2026-02-03"])
        result = self.run_recipe(prompt, {"input": data})
        self.assertEqual(result["output"]["rows"], [["I1", None], ["I1", None]])
        self.assertIn("1 violations", result["warnings"][0])
