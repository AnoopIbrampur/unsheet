import unittest

from unsheet.engine import execute
from unsheet.inference import InferenceError, infer_workflow


class InferenceTests(unittest.TestCase):
    def test_infers_reorder_projection_and_rename(self):
        source = {"columns": ["id", "region", "extra"], "rows": [[1, "West", 100], [2, "East", 200]]}
        expected = {"columns": ["Region Name", "id"], "rows": [["West", 1], ["East", 2]]}
        workflow = infer_workflow("sales", source, expected)
        self.assertEqual([step["operation"] for step in workflow["steps"]], ["select", "rename"])
        self.assertEqual(execute(workflow, {"sales": source})["output"], expected)

    def test_infers_deduplication_in_the_projected_columns(self):
        source = {"columns": ["id", "extra"], "rows": [[1, "A"], [1, "B"], [2, "C"]]}
        expected = {"columns": ["id"], "rows": [[1], [2]]}
        workflow = infer_workflow("input", source, expected)
        self.assertEqual([step["operation"] for step in workflow["steps"]], ["select", "drop_duplicates"])

    def test_rejects_ambiguous_rename(self):
        source = {"columns": ["a", "b"], "rows": [[1, 1], [2, 2]]}
        expected = {"columns": ["c"], "rows": [[1], [2]]}
        with self.assertRaisesRegex(InferenceError, "distinct source"):
            infer_workflow("input", source, expected)

    def test_rejects_unexplained_data_changes(self):
        source = {"columns": ["id"], "rows": [[1], [2], [3]]}
        expected = {"columns": ["id"], "rows": [[1], [3]]}
        with self.assertRaisesRegex(InferenceError, "could not reproduce"):
            infer_workflow("input", source, expected)
