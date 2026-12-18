import unittest
from unsheet.engine import execute, WorkflowError, validate_workflow


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.definition = {
            "name": "Vendor orders",
            "inputs": [
                {"id": "orders", "required_columns": ["id"], "column_mapping": {"id": "Order ID"}},
                {"id": "vendors", "required_columns": ["id"], "column_mapping": {"id": "ref"}},
            ],
            "steps": [{"operation": "join", "right": "vendors", "left_on": ["id"], "right_on": ["id"]}],
        }
        self.data = {
            "orders": {"columns": ["Order ID"], "rows": [[1]]},
            "vendors": {"columns": ["ref", "vendor"], "rows": [[1, "A"]]},
        }

    def test_both_input_roles_and_original_preserved(self):
        result = execute(self.definition, self.data)
        self.assertEqual(result["output"], {"columns": ["id", "vendor"], "rows": [[1, "A"]]})
        self.assertEqual(self.data["orders"]["columns"], ["Order ID"])

    def test_conflict_and_missing_source(self):
        self.data["orders"] = {"columns": ["id", "Order ID"], "rows": [[1, 2]]}
        with self.assertRaisesRegex(WorkflowError, "conflicting"):
            execute(self.definition, self.data)
        self.data["orders"] = {"columns": ["id"], "rows": [[1]]}
        with self.assertRaisesRegex(WorkflowError, "Order ID"):
            execute(self.definition, self.data)

    def test_duplicate_or_undeclared_bindings_rejected(self):
        for mapping in ({"id": "a", "name": "a"}, {"unknown": "a"}, {"id": "name"}):
            self.definition["inputs"][0].update(required_columns=["id", "name"], column_mapping=mapping)
            with self.assertRaises(WorkflowError):
                validate_workflow(self.definition)
