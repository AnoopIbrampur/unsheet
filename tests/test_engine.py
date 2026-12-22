import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from unsheet.engine import WorkflowError, compare, execute, export_python, validate_workflow
from unsheet.intake import csv_bytes, parse


def table(columns, *rows):
    return {"columns": columns, "rows": [list(row) for row in rows]}


def step(operation, **configuration):
    return {"operation": operation, **configuration}


def workflow(*steps, inputs=None):
    return {"name": "Example automation", "inputs": inputs or [{"id": "main"}], "steps": list(steps)}


def run(source, *steps, inputs=None):
    return execute(workflow(*steps, inputs=inputs), {"main": source})


class EngineTests(unittest.TestCase):
    def test_edit_project_and_export(self):
        source = table(["id", "city", "unused"], (1, "Boston", 42))
        result = run(source,
                     step("select", columns=["city", "id", "unused"]),
                     step("drop", columns=["unused"]),
                     step("rename", mapping={"city": "region"}),
                     step("reorder", columns=["id", "region"]), step("export"))
        self.assertEqual(result["output"], table(["id", "region"], (1, "Boston")))
        self.assertEqual([entry["columns_after"] for entry in result["steps"]], [3, 2, 2, 2, 2])
        self.assertEqual(source["columns"], ["id", "city", "unused"])

    def test_clean_values_with_missing_and_duplicate_rows(self):
        source = table(["code", "name"],
                       (1, " AcME  "), (1, "acme"), (2, "  "), (3, None), (4, "  ex  "))
        result = run(source, step("drop_duplicates", columns=["code"]),
                     step("trim", columns=["name"]), step("title", columns=["name"]),
                     step("fill_missing", column="name", value="Unknown"),
                     step("lower", columns=["name"]),
                     step("replace", column="name", old="unknown", new=None),
                     step("drop_missing", columns=["name"]),
                     step("upper", columns=["name"]),
                     step("sort", columns=["code"], descending=True))
        self.assertEqual(result["output"], table(["code", "name"], (4, "EX"), (1, "ACME")))
        self.assertEqual(result["profile_before"]["missing_values"], 1)
        self.assertEqual(result["profile_after"]["missing_values"], 0)

    def test_all_filter_operators_and_nulls(self):
        source = table(["text", "number"], ("ab", 1), ("bc", 2), (None, None), ("aa", 3))
        cases = [
            ("text", "equals", "ab", 1), ("text", "not_equals", "ab", 3),
            ("text", "contains", "a", 2), ("text", "starts_with", "a", 2),
            ("text", "ends_with", "a", 1), ("text", "is_null", None, 1),
            ("text", "is_not_null", None, 3), ("number", "greater_than", 1, 2),
            ("number", "greater_than_or_equal", 2, 2), ("number", "less_than", 3, 2),
            ("number", "less_than_or_equal", 2, 2), ("number", "in_list", [1, 3], 2),
            ("number", "not_in_list", [1, 3], 2),
        ]
        for column, operator, value, count in cases:
            with self.subTest(operator=operator):
                result = run(source, step("filter", column=column, operator=operator, value=value))
                self.assertEqual(len(result["output"]["rows"]), count)
        with self.assertRaisesRegex(WorkflowError, "comparable"):
            run(source, step("filter", column="number", operator="greater_than", value="2"))

    def test_arithmetic_dates_cast_and_conditional(self):
        source = table(["pay rate", "hours", "date"], ("12.5", 4, "1/2/2026"), ("20", 0, "2026-01-03"))
        result = run(source, step("cast", column="pay rate", dtype="number"),
                     step("parse_date", column="date"), step("calculate", column="pay", expression='col("pay rate") * hours'),
                     step("calculate", column="inverse", expression="1 / hours"),
                     step("conditional", column="paid", source="pay", operator="greater_than", value=0,
                          then=True, **{"else": False}))
        self.assertEqual(result["output"]["rows"],
                         [[12.5, 4, "2026-01-02", 50.0, 0.25, True],
                          [20.0, 0, "2026-01-03", 0.0, None, False]])
        self.assertIn("Division by zero", result["warnings"][0])
        with self.assertRaisesRegex(WorkflowError, "invalid date"):
            run(table(["date"], ("later",)), step("parse_date", column="date"))
        with self.assertRaisesRegex(WorkflowError, "cannot convert"):
            run(table(["amount"], (1.2,)), step("cast", column="amount", dtype="integer"))

    def test_expression_restricts_language_and_resolves_schema(self):
        source = table(["x"], (1,))
        for expression in ("x ** 2", "abs(x)", "x[0]", "x.real", "[x for x in []]",
                           "excel_abs(x, x)", "excel_round(x, x)", "excel_round(x, 13)",
                           "excel_round(x, True)", "excel_min()", "excel_max(x, key=x)",
                           "excel_min(x, open(x))"):
            with self.subTest(expression=expression), self.assertRaisesRegex(WorkflowError, "Expressions support"):
                run(source, step("calculate", column="y", expression=expression))
        with self.assertRaisesRegex(WorkflowError, "Missing required columns"):
            run(table(["x"]), step("calculate", column="y", expression="unknown + 1"))

    def test_all_aggregations_and_empty_input(self):
        source = table(["region", "value"], ("East", 2), ("East", 4), ("East", 4), ("East", None))
        functions = ["sum", "mean", "count", "unique_count", "min", "max", "median"]
        aggregations = [{"column": "value", "function": name, "alias": name} for name in functions]
        aggregations += [{"column": None, "function": "count", "alias": "rows"}]
        grouped = step("group_by", columns=["region"], aggregations=aggregations)
        self.assertEqual(run(source, grouped)["output"]["rows"], [["East", 10, 10 / 3, 3, 2, 2, 4, 4, 4]])
        self.assertEqual(run(table(["region", "value"]), grouped)["output"]["rows"], [])
        grouped["columns"] = []
        self.assertEqual(run(table(["region", "value"]), grouped)["output"]["rows"],
                         [[None, None, 0, 0, None, None, None, 0]])

    def test_joins_handle_unmatched_null_keys_and_suffixes(self):
        left = table(["key", "value"], (1, "A"), (9, "B"), (None, "L"))
        right = table(["key", "value"], (1, "a"), (1, "b"), (2, "c"), (None, "R"))
        definition = workflow(step("join", right="lookup", left_on=["key"], right_on=["key"], how="outer"),
                              inputs=[{"id": "main"}, {"id": "lookup"}])
        result = execute(definition, {"main": left, "lookup": right})
        self.assertEqual(result["output"], table(["key", "value", "value_right"],
                                                (1, "A", "a"), (1, "A", "b"), (9, "B", None),
                                                (None, "L", None), (2, None, "c"), (None, None, "R")))
        self.assertIn("2 unmatched left", result["warnings"][0])
        definition["steps"][0]["how"] = "anti"
        self.assertEqual(execute(definition, {"main": left, "lookup": right})["output"]["rows"],
                         [[9, "B"], [None, "L"]])

    def test_concatenate_aligns_columns(self):
        left = table(["a", "b"], (1, 2))
        right = table(["b", "a"], (3, 4))
        actual = execute(workflow(step("concat", right="next"), inputs=[{"id": "main"}, {"id": "next"}]),
                         {"main": left, "next": right})
        self.assertEqual(actual["output"], table(["a", "b"], (1, 2), (4, 3)))

    def test_pivot_unpivot_and_validation(self):
        source = table(["region", "period", "revenue"], ("East", "Jan", 2), ("East", "Feb", 7),
                       ("East", "Jan", 3), ("West", "Feb", 1))
        result = run(source, step("pivot", columns=["region"], names_from="period", values_from="revenue"),
                     step("unpivot", columns=["Jan", "Feb"], names_to="period", values_to="total"),
                     step("validate", columns=["region"], rule="unique"),
                     step("validate", columns=["total"], rule="non_null"))
        self.assertEqual(result["output"]["rows"],
                         [["East", "Jan", 5], ["East", "Feb", 7], ["West", "Jan", None], ["West", "Feb", 1]])
        self.assertEqual(result["status"], "completed_with_warnings")
        self.assertEqual(len(result["warnings"]), 2)

    def test_bad_definitions_and_required_columns(self):
        source = table(["a"], (1,))
        with self.assertRaisesRegex(WorkflowError, "Input 'main'.*Missing required columns"):
            run(source, step("export"), inputs=[{"id": "main", "required_columns": ["b"]}])
        for bad in (step("unknown"), step("sort"), step("select", columns=[]),
                    step("rename", mapping={}), step("export", options={}),
                    step("filter", column="a", operator="in_list", value=1)):
            with self.subTest(bad=bad), self.assertRaisesRegex(WorkflowError, "Step 1"):
                validate_workflow(workflow(bad))

    def test_comparison_order_tolerance_keys_and_exact_types(self):
        left = table(["id", "value"], (1, 1.005), (2, None))
        right = table(["value", "id"], (None, 2), (1.0, 1))
        self.assertFalse(compare(left, right)["matched"])
        self.assertTrue(compare(left, right, tolerance=0.01, keys=["id"])["matched"])
        self.assertFalse(compare(left, right, ordered=False)["matched"])
        self.assertTrue(compare(left, right, tolerance=0.01, ordered=False)["matched"])
        self.assertFalse(compare(table(["v"], (True,)), table(["v"], (1,)))["matched"])
        self.assertTrue(compare(table(["v"], (0,), (1,)), table(["v"], (0,), (-1,)),
                                ordered=False, tolerance=1)["matched"])

    def test_export_executes_without_package_and_reproduces_output(self):
        raw = b"region,qty,price\nWest,3,2.5\nEast,2,3\nWest,1,2.5\n"
        source = parse(raw, "test.csv")
        definition = workflow(step("calculate", column="revenue", expression="qty * price"),
                              step("group_by", columns=["region"], aggregations=[
                                  {"column": "revenue", "function": "sum", "alias": "total"},
                              ]), step("sort", columns=["total"], descending=True))
        expected = execute(definition, {"main": source})["output"]
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            script, file, destination = (base / name for name in ("pipeline.py", "raw.csv", "result.csv"))
            script.write_text(export_python(definition), encoding="utf-8")
            file.write_bytes(raw)
            command = [sys.executable, "-I", str(script), "--input", str(file), "--output", str(destination)]
            result = subprocess.run(command, cwd=base, check=False, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(destination.read_bytes(), csv_bytes(expected))


if __name__ == "__main__":
    unittest.main()
