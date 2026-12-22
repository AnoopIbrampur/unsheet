"""Macro readings never submit VBA to Excel, Python or another interpreter."""

import unittest

from unsheet.engine import execute
from unsheet.macro_evidence import extract, macro_steps
from unsheet.providers import ProviderError


COLUMNS = ["Order", "Units", "Amount", "Status"]
TITLE = "Microsoft Visual Basic for Applications"
REGION = 'Range("A1").CurrentRegion.'
DEDUP = REGION + "RemoveDuplicates Columns:=1, Header:=xlYes"
FILTER = REGION + 'AutoFilter Field:=4, Criteria1:="Open"'
SORT = REGION + 'Sort Key1:=Range("C2"), Order1:=xlDescending, Header:=xlYes'


def procedure(*body):
    return "\n".join(("Sub CleanOrders()", *body, "End Sub"))


def lines(*rows):
    return [dict(text=t, x=.1, y=.01+i*.05, w=.33, h=.025, confidence=1)
            for i,t in enumerate(rows)]


class MacroTests(unittest.TestCase):
    def test_complete_procedure_as_table_steps(self):
        code = procedure("' comment", DEDUP, SORT, FILTER)
        reading = extract(lines(TITLE, *code.splitlines()), COLUMNS)
        self.assertEqual(reading["heading"], "Macro")
        steps = macro_steps(reading["controls"], COLUMNS)
        workflow = {"name": "Recording draft", "steps": steps,
                    "inputs": [{"id": "orders", "required_columns": COLUMNS}]}
        data = {"columns": COLUMNS, "rows": [[1,4,2,"Open"], [1,3,5,"Open"], [2,2,9,"Closed"], [3,1,4,"Open"]]}
        output = execute(workflow, {"orders":data})["output"]
        self.assertEqual(output["rows"], [data["rows"][3], data["rows"][0]])

    def test_explicit_scope_and_numeric_filter(self):
        code = procedure('ActiveSheet.Range("$A$1:$D$5").RemoveDuplicates Columns:=Array(1, 3), _',
                         ' Header:=xlYes', REGION + 'AutoFilter Field:=3, Criteria1:=">=2.5"')
        dedup, condition = macro_steps(code, COLUMNS, row_count=4)
        self.assertEqual(dedup["columns"], ["Order","Amount"])
        self.assertEqual(condition, {"operation":"filter","operator":"greater_than_or_equal",
                                     "column":"Amount","value":2.5})
        with self.assertRaises(ProviderError):
            macro_steps(code, COLUMNS, row_count=24)

    def test_code_in_cells_and_opaque_dialog(self):
        code = procedure(DEDUP).splitlines()
        self.assertIsNone(extract(lines("View", "Macros", *code), COLUMNS))
        grid = lines(TITLE, "Order", *code)
        self.assertIsNone(extract(grid + [dict(grid[1], text="Units", x=.6)], COLUMNS))
        for items in (["Macros", "Macro name:", "Run"], [TITLE, *code[:-1]],
                      [TITLE, *code, *code], [TITLE,"Sub Test()", "OtherMacro", "End Sub"]):
            self.assertEqual(extract(lines(*items), COLUMNS)["heading"], "Review macro")
        partial = lines(TITLE, *code)
        partial[2]["confidence"] = .4
        self.assertEqual(extract(partial, COLUMNS)["heading"], "Review macro")

    def test_ocr_split_tokens(self):
        sample = lines(TITLE, "Sub Test()", 'Range(“A1”).CurrentRegion.AutoFilter', "End Sub")
        sample.append(dict(sample[2], text='Field:=4, Criteria1:="Open"', x=.6))
        reading = extract(sample, COLUMNS)
        self.assertEqual(macro_steps(reading["controls"], COLUMNS)[0]["value"], "Open")

    def test_ocr_quote_repair_needs_independent_region(self):
        damaged = DEDUP.replace('"A1"', "'A1'")
        uncertain = extract(lines(TITLE, *procedure(damaged).splitlines()), COLUMNS)
        self.assertEqual(uncertain["heading"], "Review macro")
        sample = procedure(damaged, FILTER)
        reading = extract(lines(TITLE, *sample.splitlines()), COLUMNS)
        self.assertIn("corrected quotation marks", reading["subtitle"])
        self.assertEqual(reading["controls"], procedure(DEDUP, FILTER))
        with self.assertRaises(ProviderError):
            macro_steps(sample, COLUMNS)

    def test_reject_whole_procedure(self):
        for line in ("Call OtherProcedure", "x = 1", "If x Then", "Exit Sub", "End Sub",
                     FILTER + ": OtherProcedure", FILTER.replace("Open","Op*"),
                     FILTER.replace("4","5"), FILTER.replace("Field:=4","Field:=0"),
                     FILTER.replace(REGION,'Range("B1:D5").'), FILTER.replace(REGION,'Range("A1:B5").'),
                     DEDUP.replace("xlYes","xlNo"), SORT.replace("C2","F2"),
                     REGION + 'AutoFilter Field:=1, Criteria1:="001"', DEDUP + " _"):
            with self.subTest(line=line), self.assertRaises(ProviderError):
                macro_steps(procedure(DEDUP, line), COLUMNS)
        for text in (DEDUP, None, procedure(FILTER, FILTER), procedure(FILTER, DEDUP),
                     procedure(DEDUP) + "\nExtra", procedure("'"+"X"*500, FILTER)):
            with self.assertRaises(ProviderError):
                macro_steps(text, COLUMNS)

    def test_ambiguous_digit_needs_both_a_second_read_and_another_statement(self):
        damaged = DEDUP.replace('"A1"', "'A1l")
        boxes = lines(TITLE, *procedure(damaged, FILTER).splitlines())
        self.assertEqual(extract(boxes,COLUMNS)["heading"],"Review macro")
        boxes[2]["second"] = 'Range("A11").CurrentRegion.RemoveDuplicates'
        self.assertEqual(extract(boxes,COLUMNS)["heading"],"Review macro")
        boxes[2]["second"] = 'Range("A1").CurrentRegion.RemoveDuplicates'
        self.assertEqual(extract(boxes,COLUMNS)["heading"],"Macro")
        self.assertEqual(extract(boxes[:3]+boxes[-1:],COLUMNS)["heading"],"Review macro")
