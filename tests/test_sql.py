"""Compiler checks and optional real DuckDB parity tests."""

import unittest

from unsheet.demos import load_demo
from unsheet.engine import compare, execute
from unsheet.sql import SqlExportError, export_sql

try:
    import duckdb
except ImportError:
    duckdb = None


def workflow(*steps, inputs=None):
    return {
        "name": "SQL example",
        "inputs": inputs or [{"id": "example", "required_columns": ["a"]}],
        "steps": [{"operation": name, **options} for name, options in steps],
    }


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


class SqlCompilerTests(unittest.TestCase):
    def test_definition_only_can_export_proven_output_schema(self):
        query = export_sql(workflow(("select", {"columns": ["a"]})))
        self.assertIn('FROM "example"', query)
        with self.assertRaisesRegex(SqlExportError, "full input schema"):
            export_sql(workflow(("sort", {"columns": ["a"]})))

    def test_rejects_mismatched_types_and_unsupported_steps(self):
        for name, options, error in [
            ("parse_date", {"column": "a"}, "no equivalent"),
            ("calculate", {"column": "b", "expression": "a % 2"}, "remainder rules"),
            ("calculate", {"column": "b", "expression": "excel_round(a, 2)"}, "Python export"),
            ("validate", {"columns": ["a"], "rule": "unique"}, "no equivalent"),
            ("conditional", {"column": "b", "source": "a", "operator": "is_null",
                             "then": True, "else": 3}, "mixed-type"),
        ]:
            with self.subTest(operation=name), self.assertRaisesRegex(SqlExportError, error):
                export_sql(workflow((name, options)), {"example": ["a"]})

    def test_refuses_ambiguous_duckdb_columns(self):
        with self.assertRaisesRegex(SqlExportError, "capitalization"):
            export_sql(workflow(("export", {})), {"example": ["a", "A"]})


def _load(connection, inputs):
    sql_types = {int: "BIGINT", str: "VARCHAR", float: "DOUBLE", bool: "BOOLEAN"}
    for role, table in inputs.items():
        # Infer only homogeneous spreadsheet types. This matches the SQL export
        # contract and preserves identifiers such as zero-padded text.
        types = []
        for index, column in enumerate(table["columns"]):
            present = {type(row[index]) for row in table["rows"] if row[index] is not None}
            if present == {int, float}:
                data_type = "DOUBLE"
            else:
                data_type = sql_types[next(iter(present))] if present else "VARCHAR"
                assert len(present) <= 1, f"Mixed types in SQL fixture column {column}"
            types.append(f"{identifier(column)} {data_type}")
        table_name = identifier(role)
        connection.execute(f"CREATE TABLE {table_name} ({', '.join(types)})")
        if table["rows"]:
            params = ", ".join(["?"] * len(types))
            connection.executemany(f"INSERT INTO {table_name} VALUES ({params})", table["rows"])


@unittest.skipIf(duckdb is None, "Optional DuckDB parity tests require duckdb==2.0.1")
class DuckDbParityTests(unittest.TestCase):
    def assert_equivalent(self, definition, inputs, expected=None, *, supply_schema=True):
        schema = {role: table["columns"] for role, table in inputs.items()} if supply_schema else None
        query = export_sql(definition, schema)
        with duckdb.connect() as db:
            _load(db, inputs)
            rows = [list(row) for row in db.execute(query).fetchall()]
            columns = [column[0] for column in db.description]
        actual = {"columns": columns, "rows": rows}
        engine_output = execute(definition, inputs)["output"]
        comparison = compare(actual, engine_output, tolerance=1e-8)
        self.assertTrue(comparison["matched"], comparison)
        if expected:
            reference = compare(actual, expected, tolerance=1e-8)
            self.assertTrue(reference["matched"], reference)

    def test_all_demos_agree_with_engine_and_independent_expected_results(self):
        for name in ("sales", "reconciliation", "invoices", "basketball"):
            with self.subTest(demo=name):
                demo = load_demo(name)
                self.assert_equivalent(demo["workflow"], demo["inputs"], demo["expected"])

    def test_sales_definition_only(self):
        demo = load_demo("sales")
        self.assert_equivalent(demo["workflow"], demo["inputs"], demo["expected"], supply_schema=False)

    def test_mapping_quoted_literals_nulls_and_stable_sort(self):
        key = 'a" key'
        output = 'x" value'
        tricky = "it's okay"
        definition = workflow(
            ("sort", {"columns": ["number"], "descending": True}),
            ("drop_duplicates", {"columns": [key]}),
            ("filter", {"column": output, "operator": "not_equals", "value": tricky}),
            ("calculate", {"column": "inverse", "expression": "1 / number"}),
            ("reorder", {"columns": [key, "number", output, "inverse"]}),
            inputs=[{"id": "raw-input", "required_columns": [key, output, "number"],
                     "column_mapping": {key: "key source"}}],
        )
        inputs = {"raw-input": {"columns": ["key source", output, "number"],
                                "rows": [[1, tricky, 2], [2, None, 0], [1, "unique", 2], [3, "none", None]]}}
        self.assert_equivalent(definition, inputs)

    def test_literal_operator_parity(self):
        cases = [
            ("equals", True), ("equals", "2"), ("equals", 1.5), ("not_equals", 1),
            ("less_than", 2.0), ("greater_than_or_equal", 2), ("in_list", [1.5, None]),
            ("not_in_list", [2, None]),
        ]
        inputs = {"example": {"columns": ["a"], "rows": [[1.5], [2.0], [None]]}}
        for operator, value in cases:
            with self.subTest(operator=operator, value=value):
                self.assert_equivalent(workflow(("filter", {"column": "a", "operator": operator,
                                                           "value": value})), inputs)

    def test_empty_aggregate(self):
        definition = workflow(("group_by", {"columns": [], "aggregations": [
            {"column": "a", "function": "minimum", "alias": "min"},
            {"column": None, "function": "count", "alias": "rows"},
        ]}))
        self.assert_equivalent(definition, {"example": {"columns": ["a"], "rows": []}})

    def test_title_and_trim_preserve_python_word_boundaries(self):
        definition = workflow(("trim", {"columns": ["a"]}), ("title", {"columns": ["a"]}))
        self.assert_equivalent(definition, {"example": {"columns": ["a"],
                                                        "rows": [["\xa0a GOOD't-day 2X\t"], ["\tu\r\n"], [" "]]}})

    def test_concat_and_outer_join_keep_stable_input_order(self):
        left = {"columns": ["a", "side"], "rows": [[1, "one"], [None, "null-a"], [1, "one again"]]}
        right = {"columns": ["side", "a"], "rows": [["one-b", 1], ["missing", 2], ["null-b", None]]}
        roles = [{"id": "example", "required_columns": ["a"]}, {"id": "right", "required_columns": ["a"]}]
        inputs = {"example": left, "right": right}
        concat = workflow(("concat", {"right": "right"}), inputs=roles)
        self.assert_equivalent(concat, inputs)
        for how in ("inner", "left", "right", "outer", "anti"):
            with self.subTest(how=how):
                join = workflow(("join", {"right": "right", "left_on": ["a"], "right_on": ["a"], "how": how}),
                                inputs=roles)
                self.assert_equivalent(join, inputs)


if __name__ == "__main__":
    unittest.main()
