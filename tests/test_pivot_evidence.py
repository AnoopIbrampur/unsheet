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


class PivotDisplayTests(unittest.TestCase):
    settings = "Rows: Region\nColumns: Quarter\nValues: Sum of Sales\nShow Values As: "
    data = {"columns": COLUMNS, "rows": [
        ["East", "A", "Q1", 2], ["West", "A", "Q2", 4], ["East", "A", "Q1", 6],
        ["East", "B", "Q2", 8], ["West", "A", "Q1", 1], ["West", "A", "Q3", 10],
        ["East", "B", "Q3", 4]
    ]}

    def evaluate(self, display, data=None):
        step = pivot_step(self.settings + display, COLUMNS)
        return execute({"name":"Shares","inputs":[{"id":"orders"}],"steps":[step]},
                       {"orders":data or self.data})

    def test_totals_and_missing_combinations(self):
        self.assertEqual(run(self.settings + "% of Row Total")["rows"], [
            ["East",.5,.5],["West",None,1]])
        self.assertEqual(run(self.settings + "% of Column Total")["rows"], [
            ["East",1,8/12],["West",None,4/12]])
        self.assertEqual(run(self.settings + "% of Grand Total")["rows"], [
            ["East",.4,.4],["West",None,.2]])
        # Recompute total averages from underlying records (2, 6, 8), not (4, 8).
        mean = self.settings.replace("Sum", "Average")
        self.assertEqual(run(mean + "% of Row Total")["rows"][0], ["East",.75,1.5])
        self.assertEqual(run(mean + "% of Grand Total")["rows"][0], ["East",.8,1.6])

    def test_running_and_previous(self):
        for label, expected in (
            ("Running Total In", [[8,16,20],[1,5,15]]),
            ("% Running Total In", [[.4,.8,1],[1/15,5/15,1]]),
            ("Difference From", [[None,0,-4],[None,3,6]]),
            ("% Difference From", [[None,0,-.5],[None,3,1.5]])):
            prompt = label + "\nBase Field: Quarter"
            if "Difference" in label:
                prompt += "\nBase Item: (previous)"
            result = self.evaluate(prompt)
            self.assertEqual([row[1:] for row in result["output"]["rows"]],expected)
            self.assertTrue(result["warnings"])
        result = self.evaluate("% Difference From\nBase Field: Region\nBase Item: Previous")
        self.assertEqual(result["output"]["rows"], [["East",None,None,None],["West",-7/8,-.5,1.5]])

    def test_zero_and_gaps(self):
        from unsheet.engine import WorkflowError
        data = {"columns":COLUMNS,"rows":[["N","A","Q1",2],["N","B","Q2",-2]]}
        result = self.evaluate("% of Grand Total",data)
        self.assertEqual(result["output"]["rows"],[["N",None,None]])
        self.assertIn("Zero denominators",result["warnings"][0])
        with self.assertRaises(WorkflowError):
            self.evaluate("Running Total In\nBase Field: Quarter",DATA)

    def test_pane_and_progressive_selection(self):
        from unsheet.pivot_evidence import building
        layout = pane()
        first = extract(layout,COLUMNS)
        final = extract(layout+[box("Show Values As: % of Grand Total",.72,.85)],COLUMNS)
        self.assertTrue(building(first,[final]))
        self.assertEqual(pivot_step(final["controls"],COLUMNS)["show_as"],"percent_grand")
        labeled = [box(t,.1,i*.1) for i,t in enumerate(
            ["PivotTable Settings","Rows: Region","Columns: Quarter","Values: Sum of Sales",
             "Show Values As:", "Base Field: Quarter"])]
        pair = box("Running Total In",.35,.4)
        step = pivot_step(extract(labeled+[pair],COLUMNS)["controls"],COLUMNS)
        self.assertEqual(step["base_field"],"Quarter")
        self.assertEqual(extract(labeled+[pair,box("Difference From",.65,.4)],COLUMNS)["heading"],"Review PivotTable")
        self.assertEqual(extract(labeled,COLUMNS)["heading"],"Review PivotTable")

    def test_invalid_parameters(self):
        for text in ["% of Parent Row Total", "Difference From\nBase Field: Quarter",
                     "Difference From\nBase Field: Quarter\nBase Item: Next",
                     "Running Total In\nBase Field: Account", "Running Total In",
                     "% of Grand Total\nBase Item: Previous", "Show Values As: % of Row Total"]:
            with self.subTest(text=text), self.assertRaises(ProviderError):
                pivot_step(self.settings+text,COLUMNS)
        with self.assertRaises(ProviderError):
            pivot_step(self.settings.replace("Sum", "Average")+"Running Total In\nBase Field: Quarter", COLUMNS)

    def test_adjacent_value_dialog(self):
        from unsheet.pivot_evidence import linked_layouts, building
        before = extract(pane(),COLUMNS)
        lines = [box("Value Field Settings",.45,.1), box("Custom Name: Sum of Sales",.4,.2),
                 box("Show Values As: % of Row Total",.4,.3)]
        dialog = extract(lines,COLUMNS)
        self.assertEqual(dialog["heading"],"Review PivotTable")
        result = linked_layouts([before,dialog,dialog])
        self.assertTrue(building(before,result[1:]))
        self.assertEqual(result[1],result[2])
        self.assertEqual(pivot_step(result[1]["controls"],COLUMNS)["show_as"],"percent_row")
        for bad in (lines+[box("Difference From",.4,.4)], lines[:1]+lines[2:],
                    lines+[box("Source Name: Account",.4,.4)],
                    [lines[0],box("Custom Name: Count of Sales",.4,.2),lines[2]]):
            rejected = linked_layouts([before,extract(bad,COLUMNS)])
            self.assertEqual(rejected[-1]["heading"],"Review PivotTable")
        self.assertEqual(linked_layouts([before,{},dialog])[-1],dialog)
