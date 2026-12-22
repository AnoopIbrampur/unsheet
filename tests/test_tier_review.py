"""Exercise a recorded threshold, VBA and pivot sequence without a local model."""
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import patch

from test_advanced_review import reading
from test_excel_evidence import box, formula, frames
from unsheet import engine, intake, local_vision, mac_vision
from unsheet.providers import ProviderError

ROOT = Path(__file__).resolve().parents[1] / "examples"
LOOKUP = "=XLOOKUP(C2,Rates!$A$2:$A$4,Rates!$B$2:$B$4,,-1)"
MACRO = '''Sub Billing()
Range("F1").Value = "Adjusted"
Range("F2:F8").Formula = "=C2*2"
Dim data As Range
Set data = Range("A1").CurrentRegion
With data
.AutoFilter Field:=4, Criteria1:="Open"
End With
End Sub'''
META = {"duration": 10}


def load(path):
    return intake.parse((ROOT / path).read_bytes(), path.split("/")[-1])


class TierTests(unittest.TestCase):
    def setUp(self):
        self.tables = {"input": load("datasets/tiers.csv"), "Rates": load("datasets/thresholds.csv")}
        self.names = self.tables["input"]["columns"] + ["Band"]
        self.sequence = [
            reading(1, "Calculated column", "New column: Band\nFormula: " + LOOKUP),
            reading(2, "Macro", MACRO),
            reading(3, "PivotTable", "Rows: Band\nColumns: Month\nValues: Sum of Adjusted"),
            reading(4, "Review PivotTable", "Values: Sum of Adjusted\nShow Values As: % of Row Total"),
        ]

    def scan(self, normal, enlarged):
        def read(_, enlarge=False):
            return enlarged if enlarge else normal
        with patch.object(mac_vision, "reader", return_value=nullcontext(read)):
            return local_vision.review(META, self.tables, frames(1), mac_vision.MODEL)

    def test_missing_commas_and_conflicting_modes(self):
        clean = formula(self.names, LOOKUP)
        fixed = self.scan(formula(self.names, LOOKUP.replace(",,", "")), clean)
        self.assertEqual(fixed["workflow"]["steps"][0]["match"], "floor")
        for other in [LOOKUP.replace(",,", ","), LOOKUP.replace("-1", "1")]:
            self.assertIsNone(self.scan(formula(self.names, other), clean)["workflow"])

    def test_visible_labels_are_checks_only(self):
        rows = formula(self.names, LOOKUP)
        for i, label in enumerate(["Low", "Mid"]):
            y = .25 + i * .05
            rows.extend([box(str(i+2), .001, y), box(str(802+i), .06, y), box(label, .45, y)])
        result = self.scan(rows, [])
        self.assertIn("Matched 2", result["readings"][0]["subtitle"])
        rows[-1]["text"] = "High"
        self.assertIsNone(self.scan(rows, [])["workflow"])
        rows[-2]["text"] = "999"
        self.assertIsNotNone(self.scan(rows, [])["workflow"])

    def test_reuse_with_changed_rows(self):
        self.sequence[1]["controls"] = MACRO.replace("Dim data", ("' explanation\n" * 40) + "Dim data")
        result = local_vision.propose(META, self.tables, self.sequence)
        flow = result["workflow"]
        self.assertEqual(result["readings"][-1]["heading"], "Review PivotTable")
        self.assertEqual(flow["steps"][-1]["show_as"], "percent_row")
        self.assertEqual(engine.execute(flow, self.tables)["output"]["rows"],
                         load("expected_outputs/tiers.csv")["rows"])
        self.tables["input"]["rows"][0][2] = 66
        self.assertAlmostEqual(engine.execute(flow, self.tables)["output"]["rows"][0][1], 2/3)

    def test_partial_macro_and_unrelated_dialog_block(self):
        for index, text in [(1, MACRO.replace("End Sub", "Call Other\nEnd Sub")),
                            (1, MACRO.replace("F8", "F7")),
                            (3, "Values: Sum of Spend\nShow Values As: % of Row Total")]:
            sequence = self.sequence.copy()
            sequence[index] = dict(sequence[index], controls=text)
            self.assertIsNone(local_vision.propose(META, self.tables, sequence)["workflow"])
        with self.assertRaises(ProviderError):
            local_vision.propose(META, self.tables, [reading(1, "Macro", MACRO + " " * 3000)])
