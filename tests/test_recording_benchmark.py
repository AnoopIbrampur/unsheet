"""Cross-platform regression tests. The video path runs separately on macOS."""
import unittest

from benchmarks.cases import cases
from benchmarks.evaluate import score
from test_excel_evidence import box
from unsheet import excel_evidence, local_vision


class RecordingBenchmark(unittest.TestCase):
    def test_independent_answers_and_plan_coverage(self):
        tasks = [*cases(), *cases(True)]
        self.assertEqual(len(tasks), 150)
        self.assertEqual(len({case["plan"] for case in tasks}), 150)
        for task in tasks:
            with self.subTest(task=task["id"]):
                self.assertTrue(score(task)["matched"])

    def test_side_panel_gutter_and_labels(self):
        title = box("Fill missing", .55, .24, h=.04)
        fields = [box("Column: Revenue", .55, .33), box("Value: 0", .55, .38)]
        grid = [box("West", .1, .24), box("380", .24, .24)]
        def read(lines):
            return excel_evidence.extract(lines, ["Region","Revenue"])["heading"]
        self.assertEqual(read(grid+[title]+fields), "Fill missing")
        self.assertFalse(read(grid+[title]))
        self.assertFalse(read(grid+[title]+fields+[box("Other", .48, .24)]))
        self.assertFalse(read(grid+[title]+fields+[box("Note", .55, .44)]))

    def test_local_column_suggestions(self):
        def review(names, controls="Column: Reveneu\nOrder: Descending", reference=None):
            return local_vision.propose({"duration":2},
                {"input":{"columns":names,"rows":[[2]*len(names), [5]*len(names)]}},
                [dict(heading="Sort range", controls=controls, subtitle="", time=1)], reference=reference)
        result = review(["Revenue"])
        self.assertIsNone(result["workflow"])
        self.assertEqual(result["column_suggestions"], {"0":"Column: Revenue\nOrder: Descending"})
        self.assertNotIn("column_suggestions", review(["Revenue","Reveneu"]))
        self.assertNotIn("column_suggestions", review(["Revenue","Revenex"]))
        self.assertNotIn("column_suggestions", review(["Revenue"],"Column: Reveneu\nOrder: Other"))
        self.assertNotIn("column_suggestions", review(["Revenue"],reference={
            "expected":{"columns":["Revenue"],"rows":[[2],[5]]}, "ordered":True}))

    def test_workbook_title_and_embedded_panel(self):
        case = next(cases(True))
        frames = [dict(s, heading="Accounting workbook", controls=s["heading"]+"\n"+s["controls"])
                  for s in case["screens"]]
        result = local_vision.propose({"duration":6},{"input":case["source"]},frames)
        self.assertEqual([s["operation"] for s in result["workflow"]["steps"]],
                         ["sort","drop_duplicates","calculate"])
        self.assertEqual(result["readings"], frames)
        for wrong in ["Filter rows", "Review macro", "Sort by unknown"]:
            review = local_vision.propose({"duration":6},{"input":case["source"]},
                                          [dict(frames[0],heading=wrong)])
            self.assertIsNone(review["workflow"])
