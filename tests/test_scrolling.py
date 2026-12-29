"""Check recovery from scrolling VBA, cropped formula bars and filter titles."""
import unittest

from test_advanced_review import reading
from test_macro_evidence import TITLE, lines
from unsheet import engine, local_vision, macro_evidence

META = {"duration": 40}
TABLE = {"columns": ["Code", "Units", "Target"], "rows": [["P", 5, 2], ["Q", 3, 6]]}
CODE = '''Sub CheckStock()
Dim r As Long
Range("D1").Value = "Need"
For r = 2 To 3
Cells(r, 4).Value = Cells(r, 3).Value - Cells(r, 2).Value
Next r
Dim stock As Range
Set stock = Range("A1").CurrentRegion
With stock
.AutoFilter Field:=4, Criteria1:=">0"
End With
End Sub'''.splitlines()


def fragment(t, code):
    return dict(macro_evidence.extract(lines(TITLE, *code), TABLE["columns"]), time=t)


def propose(*items, table=TABLE):
    return local_vision.propose(META, {"input": table}, list(items))


class ScrollTests(unittest.TestCase):
    def test_multiple_overlaps_and_repeat(self):
        items = [fragment(1, CODE[:6]), fragment(3, CODE[3:9]),
                 fragment(4, CODE[3:9]), fragment(6, CODE[7:])]
        review = propose(*items)
        self.assertEqual(review["readings"], items)
        self.assertEqual(review["observations"][0]["timestamp_start"], 1)
        self.assertEqual(review["observations"][0]["timestamp_end"], 6)
        output = engine.execute(review["workflow"], {"input": TABLE})["output"]
        self.assertEqual(output["rows"], [["Q", 3, 6, 3]])

    def test_unsafe_joins(self):
        head = fragment(1, CODE[:7])
        for tail in [fragment(3, CODE[6:]), fragment(3, CODE[7:]), fragment(14, CODE[4:]),
                     fragment(3, [CODE[4].replace("-", "+"), *CODE[5:]]),
                     fragment(3, [*CODE[4:-1], "Call Missing", "End Sub"])]:
            self.assertIsNone(propose(head, tail)["workflow"])
        self.assertIsNone(propose(head, reading(2, "", ""), fragment(4, CODE[4:]))["workflow"])
        self.assertIsNone(macro_evidence._join(["a=1", "b=2"]*2, ["a=1","b=2","c=3"]))

    def test_reject_unsafe_or_incomplete_loops(self):
        for old, new in [("To 3", "To 2"), ("To 3", "To 999999"), ("Next r", "Next j"),
                         ("Next r", 'Set hidden = Range("A1")\nNext r'),
                         ("r, 3", "r, 4"), ("r, 3", "r-1, 3"), ("r, 3", "j, 3"),
                         ("Next r", "Exit For\nNext r"), ("2 To", "1 To"),
                         ("- Cells", "+ Shell"), ("Dim r As Long", "")]:
            with self.subTest(new=new):
                code = "\n".join(CODE).replace(old, new)
                self.assertIsNone(propose(reading(2, "Macro", code))["workflow"])

    def test_conditional_and_last_row(self):
        code = '''Sub Classify()
Dim lastRow As Long
Dim idx As Long
lastRow = Cells(Rows.Count, 1).End(xlUp).Row
Range("D1").Value = "Level"
For idx = 2 To lastRow
If Cells(idx, 2).Value >= 5 Then
Cells(idx, 4).Value = "Enough"
Else
Cells(idx, 4).Value = "Low"
End If
Next idx
End Sub'''
        item = reading(1, "Macro", code)
        flow = propose(item)["workflow"]
        output = engine.execute(flow, {"input": TABLE})["output"]
        self.assertEqual([r[-1] for r in output["rows"]], ["Enough", "Low"])
        for old, new in [("Else", "ElseIf"), ("End If", ""), ("idx, 2", "idx, 4"),
                         ('4).Value = "Low"', '3).Value = "Low"')]:
            self.assertIsNone(propose(dict(item, controls=code.replace(old, new)))["workflow"])
        self.assertIsNone(propose(item, table=dict(TABLE, rows=[[None, 4, 6]]))["workflow"])

    def test_title_missing_between_identical_filters(self):
        condition = "Operator: Greater Than\nValue: 3"
        first = reading(1, "Filter rows", "Column: Units\n"+condition)
        partial = reading(2, "Check filter column", condition)
        last = dict(first, time=3)
        self.assertEqual(len(propose(first, partial, last)["workflow"]["steps"]), 1)
        self.assertIsNone(propose(first, partial)["workflow"])
        self.assertIsNone(propose(first, partial, dict(last, controls="Column: Target\n"+condition))["workflow"])

    def test_same_address_and_formula(self):
        partial = dict(reading(1, "Check formula bar", "Formula: =C2-B2"), subtitle="Cell D2 · Verify")
        full = dict(reading(3, "Calculated column", "New column: Need\nFormula: =C2-B2"),
                    subtitle="Excel D2 · Verify")
        self.assertEqual(len(propose(partial, full)["workflow"]["steps"]), 1)
        for other in [dict(full, time=10), dict(full, subtitle="Excel D3 · Verify"),
                      dict(full, controls=full["controls"].replace("-", "+"))]:
            self.assertIsNone(propose(partial, other)["workflow"])

    def test_headers_scroll_away_from_a_recorded_formula(self):
        full = dict(reading(1, "Calculated column", "New column: Need\nFormula: =C2-B2"), subtitle="Excel D2 · Verify")
        later = [dict(reading(t, "Check formula bar", "Formula: =C2-B2"), subtitle="Cell D2 · Verify") for t in (9, 10, 20)]
        self.assertEqual(len(propose(full, *later)["workflow"]["steps"]), 1)
        # Another cell, another formula or a gap in the evidence still needs review.
        other = dict(later[1], subtitle="Cell D3 · Verify")
        edited = dict(later[1], controls="Formula: =C2+B2")
        for views in ([other], [edited], [later[0], other], [later[0], edited, later[2]]):
            self.assertIsNone(propose(full, *views)["workflow"])

    def test_dynamic_formula_range_and_header(self):
        code = '''Sub Replenish()
Dim last As Long
last = Cells(Rows.Count, "A").End(xlUp).Row
Cells(1, 4).Value2 = "Delta"
Range("D2:D" & last).FormulaR1C1 = "=RC[-1]-RC[-2]"
End Sub'''
        item = reading(1, "Macro", code)
        flow = propose(item)["workflow"]
        self.assertEqual([r[-1] for r in engine.execute(flow, {"input":TABLE})["output"]["rows"]], [-3, 3])
        for old, new in [('D2:D','D2:E'), ('& last','& other'), ('"A"', '"D"'),
                         ('1, 4','1, 3'), ('& last','& last - 1')]:
            self.assertIsNone(propose(dict(item, controls=code.replace(old,new)))["workflow"])

    def test_binding_requires_an_intact_range(self):
        damaged = CODE[7].replace('"A1"', """'A1" """)
        first = fragment(1, CODE[:7] + [damaged, CODE[8]])
        self.assertIsNotNone(propose(first,fragment(3,CODE[7:]))["workflow"])
        for bad in [damaged, CODE[7].replace("A1","A2")]:
            self.assertIsNone(propose(first,fragment(3,[bad,*CODE[8:]]))["workflow"])
