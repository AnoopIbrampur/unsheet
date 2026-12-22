"""Verify the recorded Excel subset using Unsheet's actual execution engine."""

import unittest

from unsheet.engine import execute
from unsheet.formulas import arithmetic, formula_step
from unsheet.providers import ProviderError


class ExcelFormulaTests(unittest.TestCase):
    columns = ["Region", "Unit Price", "Units", "Discount", "Open"]
    table = {"columns": columns, "rows": [["West", 40, 10, 0.25, True], ["North", 20, 4, 0.1, False]]}

    def calculated(self, raw):
        step = formula_step("Result", raw, self.columns, self.table)
        draft = {"name": "Excel", "inputs": [{"id": "sheet", "required_columns": self.columns}],
                 "steps": [step]}
        output = execute(draft, {"sheet": self.table})["output"]
        return [row[-1] for row in output["rows"]]

    def test_relative_ranges_and_named_fields(self):
        for formula in ("=SUM(B2:C2)", "=SUM($B7,$C7)", "=sum([@[Unit Price]];[@Units])",
                        "=SUM([@[Unit Price]:[Units]])", "=SUM(unit_price, Units)", "=B2+C2"):
            with self.subTest(formula=formula):
                self.assertEqual(self.calculated(formula), [50, 24])
        self.assertEqual(self.calculated("=AVERAGE(B2:C2)"), [25, 12])
        self.assertEqual(self.calculated("=AVERAGE(B2:C2,SUM(B2:C2),0)"), [25, 12])
        self.assertEqual(self.calculated("=B2*C2*(1-D2)"), [300, 72])
        self.assertEqual(arithmetic("=B2*C2", self.columns), 'col("Unit Price") * col("Units")')

    def test_percentage_precedence(self):
        self.assertEqual(self.calculated("=B2/50%"), [80, 40])
        self.assertEqual(self.calculated("=B2*C2*(1-12.5%)"), [350, 70])
        self.assertEqual(self.calculated("=-(B2+C2)%"), [-0.5, -0.24])
        self.assertEqual(self.calculated("=SUM(B2:C2)*25%"), [12.5, 6])

    def test_simple_if(self):
        self.assertEqual(self.calculated('=IF(D2>=25%,"Full","Partial")'), ["Full", "Partial"])
        self.assertEqual(self.calculated('=IF([@Region]<>"West";0;-1)'), [-1, 0])
        self.assertEqual(self.calculated("=IF(E2=TRUE,25%,0)"), [0.25, 0])
        self.assertEqual(self.calculated('=IF(B2>20,"a, ""quote""","×")'), ['a, "quote"', "×"])

    def test_invalid_evidence(self):
        for expr in ("=SUM(A2:B4)", "=SUM(B2,$C$2)", "=AVERAGE(B2:Z2)", "=B2%2", "=B2%%",
                     "=SUM(B2:C2,)", "=SUM()", "=SUM(B2,,C2)", "=sum(C3:B3)", "=IF(B2<>1,2,C2)",
                     "=IF(B2>5,1;2)", '=IF(A2="WEST",1,0)', '=IF(B2="40",1,0)', "=SUM(1,2)",
                     "=IF(E2>TRUE,1,0)", '=IF(A2="","Missing","")', '=IF(A2>"West",1,0)',
                     "=SUM(B2:C2)+C3", "=B2//2", "=B2**2", "=B2#",
                     "=HYPERLINK(B2)", "=B2+open(C2)", "=B2+__import__('os')", "=B2!C2",
                     "=SUM([Units])", "=B2*2foo", "=B2+(", "=", None, "("*130+"C2"+")"*130):
            with self.subTest(expr=expr), self.assertRaises(ProviderError):
                formula_step("Result", expr, self.columns, self.table)

    def test_ambiguous_or_incomplete_inputs(self):
        with self.assertRaises(ProviderError):
            arithmetic("=b2", ["a", "B2"])
        for value in (None, "10", True):
            with self.subTest(value=value), self.assertRaises(ProviderError):
                formula_step("Total", "=SUM(A2:B2)", ["a", "b"],
                             {"columns": ["a", "b"], "rows": [[value, 1]]})

    def test_wide_worksheet_bounds(self):
        columns = [f"Field {i}" for i in range(30)]
        self.assertEqual(arithmetic("=AA2+AB2", columns), 'col("Field 26") + col("Field 27")')
        with self.assertRaises(ProviderError):
            arithmetic("=SUM(A2:AB2)", columns)

    def test_numeric_functions_and_decimal_ties(self):
        self.assertEqual(self.calculated("=ROUND(B2*0.0625,1)"), [2.5, 1.3])
        self.assertEqual(self.calculated("=ROUND(-B2*0.0625;1)"), [-2.5, -1.3])
        self.assertEqual(self.calculated("=ROUND(B2+C2,-1)"), [50, 20])
        self.assertEqual(self.calculated("=ABS(MIN(B2:C2)-MAX(B2,C2))"), [30, 16])
        self.assertEqual(self.calculated("=ROUND(MAX(0,B2*(1-D2)),2)"), [30, 18])
        for expression in ("=ROUND(B2)", "=ROUND(B2,20)", "=ROUND(B2,1.5)", "=ROUND(B2,C2)",
                           "=ABS(B2,C2)", "=MIN(B2:C3)", "=MAX()", "=MAX(B2,open(C2))"):
            with self.subTest(expression=expression), self.assertRaises(ProviderError):
                self.calculated(expression)
        for expression in ("=B2+1", "=IF(B2>0,1,0)"):
            with self.assertRaisesRegex(ProviderError, "own destination"):
                formula_step("Unit Price", expression, self.columns, self.table)
