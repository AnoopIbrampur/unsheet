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

    def test_region_alias_with_continuation_and_formula(self):
        code = procedure(
            'Range("E1").Value = "Total"',
            'Range("E2:E5").FormulaR1C1 = "=ROUND(RC[-3]*RC3,2)"',
            'Dim data As Excel.Range', 'Set data = ActiveSheet.Range("A1").CurrentRegion',
            'With Data', '.RemoveDuplicates Columns:=Array(1, 4), _', '    Header:=xlYes',
            '.AutoFilter Field:=4, Criteria1:="Open"', 'End With',
            'data.Sort Key1:=Range("E2"), Order1:=xlDescending, Header:=xlYes')
        reading = extract(lines(TITLE, *code.splitlines()), COLUMNS)
        self.assertEqual(reading["heading"],"Macro")
        self.assertIn("Fixed fill ranges",reading["subtitle"])
        steps = macro_steps(reading["controls"], COLUMNS, row_count=4)
        self.assertEqual([s["operation"] for s in steps], ["calculate","drop_duplicates","filter","sort"])
        data = {"columns": COLUMNS, "rows": [[1,4,2,"Open"], [1,3,5,"Open"], [2,2,9,"Closed"], [3,3,4,"Open"]]}
        run = execute({"name":"Orders", "inputs":[{"id":"orders"}], "steps":steps},{"orders":data})
        self.assertEqual(run["output"]["rows"], [[3,3,4,"Open",12], [1,4,2,"Open",8]])
        self.assertEqual(COLUMNS,["Order","Units","Amount","Status"])

    def test_append_multiple_columns_and_filldown(self):
        code = procedure('With ActiveSheet', '.Range("E1").Value2 = "Net"',
                         '.Range("E2").Formula = "=B2*C2*(1-10%)"',
                         '.Range("E2:E5").FillDown', 'End With',
                         'Range("F1").Value = "Tier"',
                         'With Range("F2:F5")',
                         '.FormulaR1C1 = "=IF(RC[-1]>10,""High"",""Low"")"',
                         'End With')
        first, second = macro_steps(code, COLUMNS, row_count=4)
        self.assertEqual(first["column"],"Net")
        self.assertEqual(second["source"],"Net")
        self.assertEqual(second["then"],"High")
        self.assertEqual(second["else"],"Low")
        with self.assertRaises(ProviderError):
            macro_steps(code, COLUMNS, row_count=3)

    def test_incomplete_scopes_and_unsafe_expressions(self):
        label = 'Range("E1").Value = "Total"'
        valid = 'Range("E2:E5").Formula = "=B2*C2"'
        region = 'Set orders = Range("A1").CurrentRegion'
        bodies = [
            ('With Range("A1").CurrentRegion', '.AutoFilter Field:=1, Criteria1:="2"'),
            (region, 'With orders', 'With orders', 'End With', 'End With'),
            (region, 'With orders', 'End With', FILTER), ('End With',FILTER),
            (region, region, FILTER), ('Dim orders As Range','With orders',FILTER,'End With'),
            (region, label, valid, 'orders.RemoveDuplicates Columns:=1, Header:=xlYes'),
            (region, 'orders.ClearContents'), (label,valid,'Call AnotherRoutine'),
            (label, valid.replace('B2','B3')), (label,valid.replace('E2:E5','E2:F5')),
            (label, valid.replace('E2:E5','E2')), (label,valid.replace('B2','E2')),
            (label, valid.replace('B2*C2','INDIRECT(""B2"")')),
            (label, valid.replace('Formula','FormulaR1C1')),
            (label, 'Range("E2:E5").FormulaR1C1 = "=R[-1]C[-1]"'),
            (label, 'Range("E2:E5").FormulaR1C1 = "=RC[-6]"'),
            (label.replace("Total","Order"), valid), (FILTER,label,valid),
            (label, valid.replace("E2:E5","E2"), 'Range("E3:E5").FillDown'),
            (label,valid.replace("E2:E5","E2"),'Range("E2:E5").FillDown: Call X'),
            (label,valid.replace('B2','B$2')), (label,valid.replace('B2','B1')),
        ]
        for body in bodies:
            with self.subTest(body=body), self.assertRaises(ProviderError):
                macro_steps(procedure(*body), COLUMNS, row_count=4)

    def test_controls_limit(self):
        code = procedure(*(["'"+'a'*80]*9), FILTER)
        self.assertGreater(len(code),500)
        self.assertEqual(macro_steps(code,COLUMNS)[0]["column"],"Status")
        with self.assertRaises(ProviderError):
            macro_steps(procedure(*(["'"+'x'*80]*40),FILTER),COLUMNS)
