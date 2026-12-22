"""Pivot settings should imply a verifiable summary or a manual review."""

import unittest

from unsheet.engine import execute
from unsheet.pivot_evidence import extract, pivot_step
from unsheet.providers import ProviderError


COLUMNS = ["Region", "Account", "Quarter", "Sales"]
DATA = {"columns": COLUMNS, "rows": [
    ["East", "A", "Q1", 2], ["West", "A", "Q2", 4], ["East", "A", "Q1", 6], ["East", "B", "Q2", 8]
]}


def box(text, x, y, confidence=1):
    return dict(text=text, x=x, y=y, h=.02, w=.09, confidence=confidence)


def pane():
    return [box("PivotTable Fields", .72, .03), box("Sales", .72, .12), box("Account", .72, .16),
            box("Drag fields between areas below:", .72, .30),
            box("Filters", .72, .37), box("Columns", .85, .37), box("Quarter", .85, .42),
            box("Rows", .72, .60), box("Σ Values", .85, .601), box("Region", .72, .65),
            box("Sum of Sales ▼", .85, .65), box("Account", .72, .70)]


def run(controls):
    step = pivot_step(controls, COLUMNS)
    return execute({"name": "Summary", "inputs": [{"id": "orders"}], "steps": [step]},
                   {"orders": DATA})["output"]


class PivotTests(unittest.TestCase):
    def test_two_row_fields(self):
        result = extract(pane(), COLUMNS)
        self.assertEqual(result["heading"], "PivotTable")
        self.assertEqual(run(result["controls"]), {
            "columns": ["Region", "Account", "Q1", "Q2"],
            "rows": [["East", "A", 8, None], ["West", "A", None, 4], ["East", "B", None, 8]]})

    def test_explicit_fields_and_row_summary(self):
        lines = [box(t,.1,i*.1) for i,t in enumerate(
            ["Pivot Table", "Rows: Region", "Values: Average of Sales, Count of Account"])]
        self.assertEqual(run(extract(lines, COLUMNS)["controls"]), {
            "columns": ["Region", "Average of Sales", "Count of Account"],
            "rows": [["East", 16/3, 3], ["West", 4, 1]]})
        for text in ["Show Values As: % of row total", "Filters: Account"]:
            self.assertEqual(extract(lines + [box(text, .1, .4)], COLUMNS)["heading"], "Review PivotTable")
        step = pivot_step("Rows: Region\nColumns: Quarter\nValues: Sales\nFunction: Max", COLUMNS)
        self.assertEqual(step["function"], "max")

    def test_ambiguities(self):
        for extra in (box("Account",.72,.48), box("Channel",.85,.52), box("Quarter",.85,.5,.2),
                      box("Count of Sales",.85,.76), box("Sum of Sal…",.85,.74)):
            reading = extract(sorted(pane()+[extra],key=lambda r:r["y"]), COLUMNS)
            self.assertEqual(reading["heading"], "Review PivotTable")
        self.assertEqual(extract(pane()[:-2], COLUMNS)["heading"], "Review PivotTable")
        self.assertIsNone(extract([box("PivotTable",.2,.1),box("Sum of Sales",.1,.2)], COLUMNS))
        self.assertIsNone(extract(pane()[1:3], COLUMNS))

    def test_no_inferred_function_or_silent_filter(self):
        for bad in ("Values: Sales", "Values: Sum of Sales\nFilters: Region", "Values: Sum of Cost",
                    "Values: Sum of Sales\nRows: Region", "Values: Median of Sales",
                    "Values: Sum of Sales\nShow Values As: % of total"):
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                pivot_step("Rows: Region\n"+bad,COLUMNS)

    def test_pasted_labels_in_sheet_body_are_data(self):
        lines = [box("Region",.1,.1),box("Account",.3,.1),box("PivotTable",.1,.2),
                 box("Rows: Region",.1,.3),box("Values: Sum of Sales",.1,.4)]
        self.assertIsNone(extract(lines,COLUMNS))
