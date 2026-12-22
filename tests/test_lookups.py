"""Spreadsheet lookups should keep the left row count and order."""
import unittest

from unsheet.engine import WorkflowError, execute, validate_workflow
from unsheet.lookups import lookup_key_row, lookup_step
from unsheet.providers import ProviderError
from unsheet.sql import export_sql, SqlExportError


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.columns = ["Order", "Product ID"]
        self.tables = {
            "orders": {"columns": self.columns, "rows": [[1, "a"], [2, "B"], [3, "a"]]},
            "Price_List": {"columns": ["SKU", "Name", "Unit Price"],
                           "rows": [["A", "Book", 11], ["b", "Toy", 9], ["a", "New Book", 12]]},
        }

    def step(self, formula):
        return lookup_step("Price", formula, self.columns, self.tables, "orders")

    def workflow(self, step):
        return {"name": "Price orders", "steps": [step],
                "inputs": [{"id": name, "required_columns": table["columns"]}
                           for name, table in self.tables.items()]}

    def apply(self, formula):
        return execute(self.workflow(self.step(formula)), self.tables)

    def test_equivalent_exact_formulas(self):
        for formula in (
            "=XLOOKUP(B2,Price_List!$A:$A,Price_List!$C:$C)",
            "=XLOOKUP($B3,'Price List'!$A$2:$A$99,'Price List'!$C$2:$C$99,,0,1)",
            "=vlookup(B3; 'Price List'!$A$2:$C$5; 3; FALSE)",
            "=VLOOKUP(B2,Price_List!A:C,3,0)",
            "=INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A,0))",
            "=_xlfn.XLOOKUP([@[Product ID]],Price_List[SKU],Price_List[Unit Price])",
            "=VLOOKUP([@Product ID],Price_List[[SKU]:[Unit Price]],3,FALSE)",
        ):
            with self.subTest(formula=formula):
                run = self.apply(formula)
                self.assertEqual(run["output"]["columns"], self.columns + ["Price"])
                self.assertEqual(run["output"]["rows"], [[1, "a", 11], [2, "B", 9], [3, "a", 11]])
                self.assertIn("repeated keys", " ".join(run["warnings"]))
                self.assertEqual(len(self.tables["orders"]["rows"][0]), 2)

    def test_boundaries_and_missing(self):
        for formula in ("=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,,, -1)",
                        "=VLOOKUP(B2,Price_List!A3:C4,3,FALSE)"):
            self.assertEqual([r[-1] for r in self.apply(formula)["output"]["rows"]], [12, 9, 12])
        self.tables["orders"]["rows"].append([4, "Z"])
        with self.assertRaisesRegex(WorkflowError, "not found"):
            self.apply("=VLOOKUP(B2,Price_List!A:C,3,0)")
        for formula in ('=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,"no, match")',
                        '=IFERROR(VLOOKUP(B2,Price_List!A:C,3,0),"no, match")',
                        '=IFNA(INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A,0)),"no, match")'):
            run = self.apply(formula)
            self.assertEqual(run["output"]["rows"][-1][-1], "no, match")
            self.assertIn("1 unmatched", run["warnings"][-1])

    def test_key_types_and_no_wildcards(self):
        self.tables["orders"]["rows"] = [[1, True], [2, 1.0], [3, "001"], [4, "1"]]
        self.tables["Price_List"]["rows"] = [[True, "A", None], [1, "B", 2], ["001", "C", 3]]
        result = self.apply("=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,-1)")
        self.assertEqual([r[-1] for r in result["output"]["rows"]], [0, 2, 3, -1])
        for value in ("A*", "?", "", None):
            self.tables["orders"]["rows"] = [[1,value]]
            with self.assertRaises(WorkflowError):
                self.apply("=IFNA(VLOOKUP(B2,Price_List!A:C,3,FALSE),0)")

    def test_unsafe_or_ambiguous(self):
        for formula in ("=VLOOKUP(B2,Price_List!A:C,3,)", "=VLOOKUP(B2,Price_List!A:C,3,2)",
                        "=VLOOKUP(B2,Price_List!A:C,4,0)", "=INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A,2))",
                        "=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,,2)", "=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,,0,2)",
                        "=XLOOKUP(B2,Price_List!A2:A3,Price_List!C3:C4)", "=VLOOKUP(B2,Unknown!A:C,2,FALSE)",
                        "=VLOOKUP($B$2,Price_List!A:C,3,0)", "=VLOOKUP(B2,'[Book]Price List'!A:C,3,0)",
                        "=IFERROR(VLOOKUP(B2,Price_List!A:C,3,0),SHELL())",
                        "=XLOOKUP(B2,Price_List!A:A,Price_List!C:C)+1", "=VLOOKUP(B2,Price_List!A:C,3,0)\nCALL()"):
            with self.subTest(formula=formula), self.assertRaises(ProviderError):
                self.step(formula)
        self.assertIsNone(self.step("=B2*C2"))
        self.assertEqual(lookup_key_row("=INDEX(Price_List!C:C,MATCH(B152,Price_List!A:A,0))"), "152")
        self.assertIsNone(lookup_key_row("=VLOOKUP([@SKU],Price_List!A:C,3,0)"))

    def test_range_binding_and_key_ambiguity(self):
        step = self.step("=XLOOKUP(B2,Price_List!A3:A8,Price_List!C3:C8)")
        self.assertEqual((step["start_row"], step["end_row"]), (3, 8))
        self.assertIn("fixed range", execute(self.workflow(step), self.tables)["warnings"][0])
        self.tables["price_list"] = self.tables["Price_List"]
        with self.assertRaises(ProviderError):
            self.step("=VLOOKUP(B2,PRICE_LIST!A:C,3,0)")

    def test_validation_and_sql(self):
        step = self.step("=VLOOKUP(B2,Price_List!A:C,3,FALSE)")
        for change in ({"right":"unbound"}, {"start_row": True}, {"end_row":0},
                       {"start_row": 4, "end_row": 3}, {"search":"unsafe"}, {"fallback":{}}):
            with self.subTest(change=change), self.assertRaises(WorkflowError):
                validate_workflow(self.workflow(step | change))
        with self.assertRaises(SqlExportError):
            export_sql(self.workflow(step), {role: t["columns"] for role,t in self.tables.items()})

    def test_tuple_match_and_aligned_ranges(self):
        self.tables["Price_List"]["rows"] = [["a", 2, 91], ["a", 1, 70], ["b", 2, 5], ["a", 3, 15]]
        for expr in ("=XLOOKUP(1,(Price_List!A:A=B2)*(A2=Price_List!B:B),Price_List!C:C)",
                     "=INDEX(Price_List!C:C,MATCH(1,(B2=Price_List!A:A)*(Price_List!B:B=A2),0))",
                     "=XLOOKUP(1,(Price_List[SKU]=[@[Product ID]])*([@Order]=Price_List[Name]),Price_List[Unit Price])"):
            with self.subTest(expr=expr):
                self.assertEqual([r[-1] for r in self.apply(expr)["output"]["rows"]], [70,5,15])
        for expr in ("=XLOOKUP(1,(Price_List!A:A=B2)*(A3=Price_List!B:B),Price_List!C:C)",
                     "=XLOOKUP(1,(Price_List!A:A=B2)+(A2=Price_List!B:B),Price_List!C:C)",
                     "=XLOOKUP(1,(Price_List!A:A=B2)*(A2=Price_List!B2:B5),Price_List!C:C)"):
            with self.subTest(expr=expr), self.assertRaises(ProviderError):
                self.step(expr)
        broken = self.step("=VLOOKUP(B2,Price_List!A:C,3,0)") | {"extra_keys":["Name"]}
        with self.assertRaises(WorkflowError):
            validate_workflow(self.workflow(broken))

    def thresholds(self):
        self.tables["orders"]["rows"] = list(map(list, enumerate([-5,0,4.99,5,6,10,15])))
        self.tables["Price_List"]["rows"] = [[0,"a",10],[5,"b",20],[5,"c",21],[10,"d",30]]

    def prices(self, expression):
        return [row[-1] for row in self.apply(expression)["output"]["rows"]]

    def test_xlookup_thresholds_unsorted_and_reverse(self):
        self.thresholds()
        rates = self.tables["Price_List"]["rows"]
        rates[0], rates[3] = rates[3], rates[0]
        for direction, tie in ((1,20),(-1,21)):
            base = '=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,"none",'
            self.assertEqual(self.prices(base + f"-1,{direction})"), ["none",10,10,tie,tie,30,30])
            self.assertEqual(self.prices(base + f"1,{direction})"), [10,10,tie,tie,30,30,"none"])
        with self.assertRaisesRegex(WorkflowError, "not found"):
            self.apply("=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,,-1)")
        result = self.apply("=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,0,-1)")
        self.assertIn("next lower threshold for 3 rows", " ".join(result["warnings"]))

    def test_legacy_sort_requirements_and_bounds(self):
        self.thresholds()
        for expression in ("VLOOKUP(B2,Price_List!A:C,3)", "VLOOKUP(B2,Price_List!A:C,3,TRUE)",
                           "VLOOKUP(B2,Price_List!A:C,3,1)", "INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A,1))",
                           "INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A))"):
            self.assertEqual(self.prices(f"=IFNA({expression},-1)"), [-1,10,10,21,21,30,30])
        self.assertEqual(self.prices("=IFNA(VLOOKUP(B2,Price_List!$A$2:$C$3,3,TRUE),-1)"),
                         [-1,10,10,20,20,20,20])
        ceiling = "=IFERROR(INDEX(Price_List!C:C,MATCH(B2,Price_List!A:A,-1)),-1)"
        with self.assertRaisesRegex(WorkflowError, "descending"):
            self.apply(ceiling)
        self.tables["Price_List"]["rows"].reverse()
        self.assertEqual(self.prices(ceiling), [10,10,20,20,30,30,-1])
        with self.assertRaisesRegex(WorkflowError, "ascending"):
            self.apply("=IFNA(VLOOKUP(B2,Price_List!A:C,3,TRUE),0)")

    def test_reject_ambiguous_thresholds(self):
        for role,col in (("Price_List",0),("orders",1)):
            for invalid in ("0",True,None):
                self.thresholds()
                self.tables[role]["rows"][0][col] = invalid
                with self.assertRaises(WorkflowError):
                    self.apply("=XLOOKUP(B2,Price_List!A:A,Price_List!C:C,0,1)")
        with self.assertRaises(ProviderError):
            self.step("=XLOOKUP(1,(Price_List!A:A=B2)*(A2=Price_List!B:B),Price_List!C:C,,1)")
        step = self.step("=VLOOKUP(B2,Price_List!A:C,3,TRUE)")
        for change in ({"match":"random"},{"search":"first"},{"extra_sources":["Order"],"extra_keys":["Name"]}):
            with self.assertRaises(WorkflowError):
                validate_workflow(self.workflow(step | change))
