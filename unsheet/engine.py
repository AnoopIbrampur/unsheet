"""Validated, deterministic table transformations and portable Python export."""

from __future__ import annotations

import ast
import datetime as dt
import json
import math
import operator
import re
import statistics
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any, Literal, TypeAlias, TypedDict


Cell: TypeAlias = str | int | float | bool | None
ENGINE_MAX_ROWS = 100_000
ENGINE_MAX_COLUMNS = 250
ENGINE_MAX_CELLS = 2_000_000
MAX_STEPS = 100


class WorkflowError(ValueError):
    """An actionable definition, schema, or execution error."""


class Table(TypedDict):
    columns: list[str]
    rows: list[list[Cell]]


class InputDefinition(TypedDict):
    id: str
    required_columns: list[str]


class Workflow(TypedDict):
    name: str
    summary: str
    inputs: list[InputDefinition]
    steps: list[dict[str, Any]]
    assumptions: list[str]
    warnings: list[str]


@dataclass
class Context:
    inputs: dict[str, Table]
    warnings: list[str]


Apply: TypeAlias = Callable[[Table, dict[str, Any], Context], Table]
Check: TypeAlias = Callable[[Any], bool]


@dataclass(frozen=True)
class Field:
    check: Check
    label: str
    required: bool = True


@dataclass(frozen=True)
class Operation:
    description: str
    fields: dict[str, Field]
    apply: Apply


REGISTRY: dict[str, Operation] = {}


def operation(name: str, description: str, **fields: Field):
    def register(apply: Apply) -> Apply:
        REGISTRY[name] = Operation(description, fields, apply)
        return apply

    return register


def _string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 512


def _strings(value: Any) -> bool:
    return (isinstance(value, list) and len(value) <= ENGINE_MAX_COLUMNS
            and all(_string(item) for item in value)
            and len(value) == len(set(value)))


def _cell(value: Any) -> bool:
    return (value is None or type(value) is bool or (type(value) is int and value.bit_length() <= 1024)
            or (isinstance(value, float) and math.isfinite(value))
            or (isinstance(value, str) and len(value) <= 32_768))


def _size(width: int, height: int) -> None:
    if width > ENGINE_MAX_COLUMNS or height > ENGINE_MAX_ROWS or width * height > ENGINE_MAX_CELLS:
        raise WorkflowError(
            f"Table exceeds {ENGINE_MAX_ROWS:,} rows, {ENGINE_MAX_COLUMNS} columns, or {ENGINE_MAX_CELLS:,} cells."
        )


COLUMN = Field(_string, "a column name")
COLUMNS = Field(lambda value: _strings(value) and bool(value), "a nonempty list of distinct columns")
OPTIONAL_COLUMNS = Field(COLUMNS.check, COLUMNS.label, False)
VALUE = Field(_cell, "a finite scalar or null")
MATCH_VALUE = Field(lambda x: _cell(x) or (
    isinstance(x, list) and len(x) <= 1000 and all(_cell(v) for v in x)
), "a finite scalar, null, or a list of scalars", False)


def _choice(*choices: str, required: bool = True) -> Field:
    return Field(lambda v: isinstance(v, str) and v in choices, ", ".join(choices), required)


def _table(columns: list[str], rows: list[list[Cell]]) -> Table:
    _size(len(columns), len(rows))
    if not _strings(columns) or not columns:
        raise WorkflowError("Output must contain at least one column with a unique name.")
    return {"columns": columns, "rows": rows}


def _checked_table(value: Any) -> Table:
    if not isinstance(value, dict) or not isinstance(value.get("rows"), list):
        raise WorkflowError("A dataset must have columns and rows.")
    columns, rows = value.get("columns"), value["rows"]
    if not _strings(columns) or not columns:
        raise WorkflowError("A dataset must have nonempty, unique column names.")
    _size(len(columns), len(rows))
    if any(not isinstance(row, list) or len(row) != len(columns)
           or not all(_cell(cell) for cell in row) for row in rows):
        raise WorkflowError("Every row must match the columns and contain finite scalar values.")
    return _table(columns, rows)


def _indices(table: Table, names: list[str]) -> list[int]:
    index = {name: pos for pos, name in enumerate(table["columns"])}
    missing = [name for name in names if name not in index]
    if missing:
        raise WorkflowError(f"Missing required columns: {', '.join(missing)}.")
    return [index[name] for name in names]


def _project(table: Table, columns: list[str]) -> Table:
    positions = _indices(table, columns)
    return _table(columns, [[row[i] for i in positions] for row in table["rows"]])


@operation("select", "Select columns", columns=COLUMNS)
def _select(table, step, _context):
    return _project(table, step["columns"])


@operation("drop", "Drop columns", columns=COLUMNS)
def _drop(table, step, _context):
    _indices(table, step["columns"])
    dropped = set(step["columns"])
    return _project(table, [name for name in table["columns"] if name not in dropped])


@operation("reorder", "Reorder columns", columns=COLUMNS)
def _reorder(table, step, _context):
    if set(step["columns"]) != set(table["columns"]):
        raise WorkflowError("Reordering must list every existing column exactly once.")
    return _project(table, step["columns"])


@operation("rename", "Rename columns", mapping=Field(
    lambda m: isinstance(m, dict) and bool(m) and len(m) <= ENGINE_MAX_COLUMNS
    and all(_string(k) and _string(v) for k, v in m.items()), "a mapping of old to new column names",
))
def _rename(table, step, _context):
    mapping = step["mapping"]
    _indices(table, list(mapping))
    return _table([mapping.get(name, name) for name in table["columns"]], table["rows"])


RELATIONS = {
    "greater_than": operator.gt, "greater_than_or_equal": operator.ge,
    "less_than": operator.lt, "less_than_or_equal": operator.le,
}
TEXT_MATCHERS = {"contains": lambda a, b: b in a, "starts_with": str.startswith, "ends_with": str.endswith}
OPERATOR = _choice("equals", "not_equals", "is_null", "is_not_null", "in_list", "not_in_list",
                   *RELATIONS, *TEXT_MATCHERS)


def _is_number(value: Cell) -> bool:
    return type(value) in (int, float)


def _same(left: Cell, right: Cell) -> bool:
    if type(left) is not type(right) and not (_is_number(left) and _is_number(right)):
        return False
    return left == right


def _check_match(step: dict[str, Any]) -> None:
    op, value = step["operator"], step.get("value")
    if op in ("is_null", "is_not_null"):
        if value is not None:
            raise WorkflowError(f"{op} does not accept a comparison value.")
        return
    if op in ("in_list", "not_in_list"):
        if not isinstance(value, list):
            raise WorkflowError(f"{op} requires a list of comparison values.")
        return
    if "value" not in step or isinstance(value, list):
        raise WorkflowError(f"{op} requires a scalar comparison value.")
    if op in TEXT_MATCHERS and not isinstance(value, str):
        raise WorkflowError(f"{op} requires a text comparison value.")
    if op in RELATIONS and (value is None or isinstance(value, bool)):
        raise WorkflowError(f"{op} requires a number or text comparison value.")


SEMANTICS = _choice("exact", "excel", required=False)


def _excel_order(cell: Cell) -> tuple:
    """Numbers, then text without regard to case, then booleans. Blanks are separate."""
    if type(cell) is bool:
        return 2, cell
    return (0, cell) if _is_number(cell) else (1, cell.casefold())


def _excel_matches(cell: Cell, op: str, value: Any) -> bool:
    """AutoFilter ignores case and hides cells of another type instead of failing."""
    if isinstance(value, list):
        value = [item.casefold() if isinstance(item, str) else item for item in value]
    elif isinstance(value, str):
        value = value.casefold()
    if isinstance(cell, str):
        cell = cell.casefold()
    if op in RELATIONS and not (_is_number(cell) and _is_number(value)
                                or isinstance(cell, str) and isinstance(value, str)):
        return False
    if op in TEXT_MATCHERS and not isinstance(cell, str):
        return False
    return _matches(cell, op, value)


def _matches(cell: Cell, op: str, value: Any) -> bool:
    if op == "is_null":
        return cell is None
    if op == "is_not_null":
        return cell is not None
    if op == "equals":
        return _same(cell, value)
    if op == "not_equals":
        return not _same(cell, value)
    if op in ("in_list", "not_in_list"):
        present = any(_same(cell, item) for item in value)
        return present if op == "in_list" else not present
    if cell is None:
        return False
    if op in TEXT_MATCHERS:
        if not isinstance(cell, str):
            raise WorkflowError(f"{op} can only compare text columns.")
        return TEXT_MATCHERS[op](cell, value)
    if not ((_is_number(cell) and _is_number(value)) or isinstance(cell, str) and isinstance(value, str)):
        raise WorkflowError(f"{op} requires values of comparable types. Convert the column first.")
    return RELATIONS[op](cell, value)


@operation("filter", "Filter rows", column=COLUMN, operator=OPERATOR, value=MATCH_VALUE, semantics=SEMANTICS)
def _filter(table, step, _context):
    index = _indices(table, [step["column"]])[0]
    match = _excel_matches if step.get("semantics") == "excel" else _matches
    return _table(table["columns"], [
        row for row in table["rows"] if match(row[index], step["operator"], step.get("value"))
    ])


@operation("sort", "Sort rows", columns=COLUMNS,
           descending=Field(lambda x: type(x) is bool, "true or false", False), semantics=SEMANTICS)
def _sort(table, step, _context):
    rows = table["rows"].copy()
    rank = _excel_order if step.get("semantics") == "excel" else lambda cell: cell
    for index in reversed(_indices(table, step["columns"])):
        present = [row for row in rows if row[index] is not None]
        absent = [row for row in rows if row[index] is None]
        try:
            rows = sorted(present, key=lambda row: rank(row[index]), reverse=step.get("descending", False)) + absent
        except TypeError as exc:
            raise WorkflowError("Cannot sort mixed text and numeric values. Convert the column first.") from exc
    return _table(table["columns"], rows)


def _key(row: list[Cell] | tuple[Cell, ...]) -> tuple:
    return tuple(("bool", cell) if type(cell) is bool else ("value", cell) for cell in row)


@operation("drop_duplicates", "Remove duplicate rows", columns=OPTIONAL_COLUMNS, semantics=SEMANTICS)
def _drop_duplicates(table, step, _context):
    positions = _indices(table, step.get("columns", table["columns"]))
    seen = set()
    kept = []
    for row in table["rows"]:
        cells = [row[index] for index in positions]
        if step.get("semantics") == "excel":
            cells = [cell.casefold() if isinstance(cell, str) else cell for cell in cells]
        key = _key(cells)
        if key not in seen:
            seen.add(key)
            kept.append(row)
    return _table(table["columns"], kept)


@operation("drop_missing", "Drop rows with missing values", columns=COLUMNS)
def _drop_missing(table, step, _context):
    positions = _indices(table, step["columns"])
    return _table(table["columns"], [
        row for row in table["rows"] if all(row[index] is not None for index in positions)
    ])


def _map(table: Table, columns: list[str], transform: Callable[[Cell], Cell]) -> Table:
    positions = set(_indices(table, columns))
    return _table(table["columns"], [
        [transform(value) if index in positions else value for index, value in enumerate(row)]
        for row in table["rows"]
    ])


@operation("fill_missing", "Fill missing values", column=COLUMN, value=VALUE)
def _fill_missing(table, step, _context):
    return _map(table, [step["column"]], lambda cell: step["value"] if cell is None else cell)


def _transform_text(table: Table, step: dict, function: Callable[[str], Cell]) -> Table:
    return _map(table, step["columns"], lambda cell: function(cell) if isinstance(cell, str) else cell)


@operation("trim", "Trim whitespace", columns=COLUMNS)
def _trim(table, step, _context):
    # Normalize cells containing only whitespace to missing.
    return _transform_text(table, step, lambda cell: cell.strip() or None)


@operation("lower", "Convert text to lowercase", columns=COLUMNS)
def _lower(table, step, _context):
    return _transform_text(table, step, str.lower)


@operation("upper", "Convert text to uppercase", columns=COLUMNS)
def _upper(table, step, _context):
    return _transform_text(table, step, str.upper)


@operation("title", "Convert text to title case", columns=COLUMNS)
def _title(table, step, _context):
    return _transform_text(table, step, str.title)


@operation("replace", "Replace values", column=COLUMN, old=VALUE, new=VALUE)
def _replace(table, step, _context):
    return _map(table, [step["column"]], lambda cell: step["new"] if _same(cell, step["old"]) else cell)


@operation("cast", "Convert a data type", column=COLUMN,
           dtype=_choice("string", "integer", "number", "boolean"))
def _cast(table, step, _context):
    dtype = step["dtype"]

    def convert(cell):
        if cell is None:
            return None
        try:
            if dtype == "string":
                return str(cell)
            if dtype == "integer":
                return int(cell) if not isinstance(cell, float) or cell.is_integer() else _failed_cast()
            if dtype == "number":
                converted = float(cell)
                return converted if math.isfinite(converted) else _failed_cast()
            if str(cell).strip().lower() in {"true", "1", "yes"}:
                return True
            if str(cell).strip().lower() in {"false", "0", "no"}:
                return False
        except (ValueError, OverflowError):
            pass
        raise WorkflowError(f"Column {step['column']!r} contains a value that cannot convert to {dtype}.")

    return _map(table, [step["column"]], convert)


def _failed_cast():
    raise ValueError("Lossy or non-finite conversion")


@operation("parse_date", "Parse dates", column=COLUMN,
           formats=Field(lambda v: _strings(v) and bool(v) and len(v) <= 12, "one to twelve formats", False),
           granularity=_choice("day", "month", required=False))
def _parse_date(table, step, _context):
    formats = step.get("formats", ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"])

    def convert(cell):
        if cell is None:
            return None
        if isinstance(cell, str):
            for date_format in formats:
                try:
                    parsed = dt.datetime.strptime(cell.strip(), date_format).date()
                    return parsed.isoformat()[:7] if step.get("granularity") == "month" else parsed.isoformat()
                except (ValueError, re.error):
                    continue
        raise WorkflowError(
            f"Column {step['column']!r} contains an invalid date for the supplied formats."
        )

    return _map(table, [step["column"]], convert)


ARITHMETIC = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.Mod: operator.mod}
SIGNS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _expression(expression: str) -> ast.AST:
    try:
        body = ast.parse(expression, mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise WorkflowError("Enter a valid arithmetic expression.") from exc

    def check(node):
        if isinstance(node, ast.Constant) and _is_number(node.value) and _cell(node.value):
            return
        if isinstance(node, ast.Name):
            return
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "col" and not node.keywords and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant) and _string(node.args[0].value)):
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            name, args = node.func.id, node.args
            if name == "excel_round" and len(args) == 2:
                digits = args[1]
                if isinstance(digits, ast.UnaryOp) and isinstance(digits.op, ast.USub):
                    digits = digits.operand
                if isinstance(digits, ast.Constant) and type(digits.value) is int and 0 <= digits.value <= 12:
                    check(args[0])
                    return
            if ((name == "excel_abs" and len(args) == 1)
                    or (name in {"excel_min", "excel_max"} and 1 <= len(args) <= 32)):
                for child in args:
                    check(child)
                return
        if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
            check(node.left)
            check(node.right)
            return
        if isinstance(node, ast.UnaryOp) and type(node.op) in SIGNS:
            check(node.operand)
            return
        raise WorkflowError("Expressions support column names, finite numbers, and +, -, *, /, or %.")

    check(body)
    return body


def _compile_expression(node: ast.AST, table: Table, blank: Cell = None) -> Callable[[list[Cell]], Cell]:
    if isinstance(node, ast.Constant):
        return lambda _row: node.value
    if isinstance(node, ast.Call) and node.func.id != "col":
        name = node.func.id
        if name == "excel_round":
            operand = _compile_expression(node.args[0], table, blank)
            precision = node.args[1]
            places = -precision.operand.value if isinstance(precision, ast.UnaryOp) else precision.value
            unit = Decimal(1).scaleb(-places)

            def rounded(row):
                value = operand(row)
                if value is None:
                    return None
                # Excel rounds midpoint ties away from zero. Preserve the decimal
                # spelling of inputs rather than rounding binary approximations.
                with localcontext() as ctx:
                    ctx.prec = 330
                    number = Decimal(str(value)).quantize(unit, rounding=ROUND_HALF_UP)
                result = int(number) if places <= 0 else float(number)
                if not _cell(result):
                    raise WorkflowError("Rounded value exceeds the numeric range.")
                return result

            return rounded
        children = [_compile_expression(child, table, blank) for child in node.args]
        fn = {"excel_min": min, "excel_max": max, "excel_abs": lambda args: abs(args[0])}[name]

        def numeric(row):
            values = [child(row) for child in children]
            return None if None in values else fn(values)

        return numeric
    if isinstance(node, (ast.Name, ast.Call)):
        name = node.id if isinstance(node, ast.Name) else node.args[0].value
        index = _indices(table, [name])[0]

        def read(row):
            cell = row[index]
            if cell is not None and not _is_number(cell):
                raise WorkflowError(f"Calculated column requires numeric values in {name!r}.")
            return blank if cell is None else cell

        return read
    if isinstance(node, ast.UnaryOp):
        operand = _compile_expression(node.operand, table, blank)
        sign = SIGNS[type(node.op)]

        def signed(row):
            value = operand(row)
            return None if value is None else sign(value)

        return signed

    left = _compile_expression(node.left, table, blank)
    right = _compile_expression(node.right, table, blank)
    apply = ARITHMETIC[type(node.op)]

    def arithmetic(row):
        a, b = left(row), right(row)
        if a is None or b is None:
            return None
        result = apply(a, b)
        if not _cell(result):
            raise WorkflowError("Calculation produced a non-finite or oversized number.")
        return result

    return arithmetic


def _derive(table: Table, name: str, calculate: Callable[[list[Cell]], Cell]) -> Table:
    columns = table["columns"]
    if name in columns:
        position = columns.index(name)
        return _table(columns, [
            row[:position] + [calculate(row)] + row[position + 1:] for row in table["rows"]
        ])
    _size(len(columns) + 1, len(table["rows"]))
    return _table(columns + [name], [row + [calculate(row)] for row in table["rows"]])


@operation("calculate", "Create a calculated column", column=COLUMN, expression=Field(
    lambda v: _string(v) and len(v) <= 256, "an arithmetic expression up to 256 characters",
), semantics=SEMANTICS)
def _calculate(table, step, context):
    # A formula reads an empty cell as zero. Other sources keep missing values missing.
    arithmetic = _compile_expression(_expression(step["expression"]), table,
                                     0 if step.get("semantics") == "excel" else None)
    zeros = 0

    def calculate(row):
        nonlocal zeros
        try:
            return arithmetic(row)
        except ZeroDivisionError:
            zeros += 1
            return None
        except OverflowError as exc:
            raise WorkflowError("Calculation exceeded the numeric range.") from exc

    result = _derive(table, step["column"], calculate)
    if zeros:
        context.warnings.append(f"Division by zero produced missing values on {zeros:,} rows.")
    return result


AGGREGATION_ALIASES = {"minimum": "min", "maximum": "max", "average": "mean",
                       "unique count": "unique_count"}
AGGREGATIONS = {"sum", "mean", "count", "unique_count", "min", "max", "median"}


def _aggregation_config(config: Any) -> bool:
    return (isinstance(config, dict) and set(config) == {"column", "function", "alias"}
            and _string(config["alias"]) and isinstance(config["function"], str)
            and AGGREGATION_ALIASES.get(config["function"], config["function"]) in AGGREGATIONS
            and (_string(config["column"]) or config["column"] is None and config["function"] == "count"))


def _aggregate(name: str, values: list[Cell]) -> Cell:
    present = [value for value in values if value is not None]
    if name == "count":
        return len(present)
    if name == "unique_count":
        return len(set(_key(present)))
    if not present:
        return None
    if name in {"min", "max"} and all(isinstance(value, str) for value in present):
        return min(present) if name == "min" else max(present)
    if not all(_is_number(value) for value in present):
        raise WorkflowError(f"Aggregation {name!r} requires a compatible column type.")
    functions = {"sum": sum, "mean": statistics.mean, "min": min, "max": max, "median": statistics.median}
    result = functions[name](present)
    if not _cell(result):
        raise WorkflowError(f"Aggregation {name!r} exceeded the supported numeric range.")
    return result


@operation("group_by", "Group rows and aggregate", columns=Field(_strings, "distinct grouping columns"),
           aggregations=Field(lambda v: isinstance(v, list) and 0 < len(v) <= ENGINE_MAX_COLUMNS
                              and all(_aggregation_config(a) for a in v), "valid aggregations"))
def _group_by(table, step, _context):
    columns = step["columns"]
    positions = _indices(table, columns)
    aggregations = step["aggregations"]
    columns = columns + [aggregation["alias"] for aggregation in aggregations]
    plans = [
        (AGGREGATION_ALIASES.get(agg["function"], agg["function"]),
         None if agg["column"] is None else _indices(table, [agg["column"]])[0])
        for agg in aggregations
    ]
    groups = {}
    if not positions:
        groups[()] = ([], [])
    for row in table["rows"]:
        values = [row[index] for index in positions]
        groups.setdefault(_key(values), (values, []))[1].append(row)
    _size(len(columns), len(groups))
    results = []
    for values, rows in groups.values():
        totals = [len(rows) if index is None else _aggregate(function, [row[index] for row in rows])
                  for function, index in plans]
        results.append(values + totals)
    return _table(columns, results)


EXCEL_ROW = Field(lambda n: type(n) is int and 1 <= n <= 1048576, "an Excel row number", False)


@operation("lookup", "Look up a key", right=Field(_string, "an input identifier"),
           source=COLUMN, key=COLUMN, result=COLUMN, column=COLUMN, start_row=EXCEL_ROW, end_row=EXCEL_ROW,
           extra_sources=OPTIONAL_COLUMNS, extra_keys=OPTIONAL_COLUMNS,
           fallback=Field(_cell, "a scalar fallback", False), search=_choice("first", "last", required=False),
           match=_choice("exact", "floor", "ceiling", required=False),
           syntax=_choice("exact", "legacy", required=False))
def _lookup(table, step, context):
    from bisect import bisect_left, bisect_right

    right = context.inputs[step["right"]]
    sources = _indices(table, [step["source"], *step.get("extra_sources", [])])
    matches = _indices(right, [step["key"], *step.get("extra_keys", [])])
    result = _indices(right, [step["result"]])[0]
    start, end = step.get("start_row", 2), step.get("end_row", 1048576)
    mode = step.get("match", "exact")
    approximate = mode != "exact"
    ordered = approximate and step.get("syntax") == "legacy"
    reverse = ordered or step.get("search") == "last"
    if start > 2 or end < 1048576:
        context.warnings.append(f"Lookup uses a fixed range on rows {start}–{end}. "
                                "Confirm a single header, contiguous data and no sliding ranges.")

    def key(values):
        # Keep text, booleans and numbers separate, including text IDs with leading zeroes.
        return _key([value.casefold() if isinstance(value, str) else value for value in values])

    index = {}
    duplicates = 0
    previous = None
    # Numeric thresholds use the data rows only. Do not compare a text
    # header or silently treat an empty threshold as zero.
    if start == 1 and not approximate:
        index[key([right["columns"][i] for i in matches])] = right["columns"][result]
    for row in right["rows"][max(0, start - 2):end - 1]:
        if approximate:
            code = row[matches[0]]
            if not _is_number(code):
                raise WorkflowError("Approximate lookups require numeric thresholds without blanks.")
            if ordered and previous is not None:
                if mode == "floor" and code < previous:
                    raise WorkflowError("Check the threshold table. This lookup requires ascending keys.")
                if mode == "ceiling" and code > previous:
                    raise WorkflowError("Check the threshold table. This lookup requires descending keys.")
            previous = code
        else:
            if any(row[i] is None for i in matches):
                continue
            code = key([row[i] for i in matches])
        if code in index:
            duplicates += 1
            if not reverse:
                continue
        index[code] = row[result]
    if duplicates:
        context.warnings.append(f"Lookup found {duplicates:,} repeated keys. "
                                f"Used the {'last' if reverse else 'first'} matching row.")
    thresholds = sorted(index) if approximate else []
    if approximate and not thresholds:
        raise WorkflowError("No numeric thresholds in the selected lookup range.")
    missing = blanks = neighbors = 0

    def resolve(row):
        nonlocal missing, blanks, neighbors
        values = [row[i] for i in sources]
        if any(value is None or value == "" for value in values):
            raise WorkflowError("Check blank lookup keys before matching.")
        if step.get("syntax") == "legacy" and any(
                isinstance(value, str) and any(ch in value for ch in "*?~") for value in values):
            raise WorkflowError("Wildcard VLOOKUP and MATCH keys require manual review.")
        if approximate:
            code = values[0]
            if not _is_number(code):
                raise WorkflowError("Approximate lookups require a numeric source column.")
            if code not in index:
                pos = (bisect_right(thresholds, code) - 1 if mode == "floor"
                       else bisect_left(thresholds, code))
                if 0 <= pos < len(thresholds):
                    code = thresholds[pos]
                    neighbors += 1
        else:
            code = key(values)
        if code not in index:
            if "fallback" not in step:
                raise WorkflowError("Lookup key not found. Check the range or specify a missing-key fallback.")
            missing += 1
            return step["fallback"]
        if index[code] is None:
            blanks += 1
            return 0
        return index[code]

    output = _derive(table, step["column"], resolve)
    if approximate:
        direction = "lower" if mode == "floor" else "higher"
        context.warnings.append(f"Check approximate matching. Used the next {direction} threshold "
                                f"for {neighbors:,} rows. Confirm the intended direction.")
    if missing:
        context.warnings.append(f"Lookup used the fallback for {missing:,} unmatched rows.")
    if blanks:
        context.warnings.append(f"Lookup returned zero for {blanks:,} blank result cells.")
    return output


@operation("join", "Join datasets", right=Field(_string, "an input identifier"),
           left_on=COLUMNS, right_on=COLUMNS, how=_choice("inner", "left", "right", "outer", "anti", "semi", required=False))
def _join(table, step, context):
    right = context.inputs[step["right"]]
    left_keys = _indices(table, step["left_on"])
    right_keys = _indices(right, step["right_on"])
    skip = {r for l, r in zip(left_keys, right_keys) if table["columns"][l] == right["columns"][r]}
    how = step.get("how", "inner")
    right_positions = [i for i in range(len(right["columns"])) if i not in skip] if how not in {"anti", "semi"} else []
    columns = table["columns"].copy()
    for index in right_positions:
        base = name = right["columns"][index]
        suffix = 1
        while name in columns:
            name = f"{base}_right" if suffix == 1 else f"{base}_right_{suffix}"
            suffix += 1
        columns.append(name)
    _size(len(columns), 0)

    def key(row, positions):
        values = [row[index] for index in positions]
        return None if None in values else _key(values)

    matches = defaultdict(list)
    for index, row in enumerate(right["rows"]):
        row_key = key(row, right_keys)
        if row_key is not None:
            matches[row_key].append(index)
    matched = set()
    output = []
    unmatched_left = 0

    def add(left_row, right_row):
        _size(len(columns), len(output) + 1)
        output.append(left_row + [right_row[i] for i in right_positions])

    for row in table["rows"]:
        hits = matches.get(key(row, left_keys), ())
        if hits:
            matched.update(hits)
            if how == "semi":
                add(row, [])
            elif how != "anti":
                for index in hits:
                    add(row, right["rows"][index])
        else:
            unmatched_left += 1
            if how in ("left", "outer", "anti"):
                add(row, [None] * len(right["columns"]))
    unmatched_right = len(right["rows"]) - len(matched)
    if how in ("right", "outer"):
        for index, row in enumerate(right["rows"]):
            if index not in matched:
                empty = [None] * len(table["columns"])
                for l, r in zip(left_keys, right_keys):
                    if r in skip:
                        empty[l] = row[r]
                add(empty, row)
    if unmatched_left or unmatched_right:
        context.warnings.append(f"Join found {unmatched_left:,} unmatched left rows and {unmatched_right:,} unmatched right rows.")
    return _table(columns, output)


@operation("concat", "Concatenate datasets", right=Field(_string, "an input identifier"))
def _concat(table, step, context):
    right = context.inputs[step["right"]]
    if set(right["columns"]) != set(table["columns"]):
        raise WorkflowError("Concatenation requires the same column names in both datasets.")
    _size(len(table["columns"]), len(table["rows"]) + len(right["rows"]))
    return _table(table["columns"], table["rows"] + _project(right, table["columns"])["rows"])


@operation("unpivot", "Unpivot columns into rows", columns=COLUMNS,
           names_to=Field(_string, "a destination column", False),
           values_to=Field(_string, "a destination column", False))
def _unpivot(table, step, _context):
    positions = _indices(table, step["columns"])
    fixed = [index for index in range(len(table["columns"])) if index not in positions]
    columns = [table["columns"][index] for index in fixed]
    columns += [step.get("names_to", "variable"), step.get("values_to", "value")]
    _size(len(columns), len(table["rows"]) * len(positions))
    return _table(columns, [
        [row[index] for index in fixed] + [table["columns"][index], row[index]]
        for row in table["rows"] for index in positions
    ])


PIVOT_SHARES = ("percent_row", "percent_column", "percent_grand")
PIVOT_RUNNING = ("running_total", "percent_running")
PIVOT_CHANGES = ("difference", "percent_difference")


def _check_pivot(step):
    mode, base = step.get("show_as"), step.get("base_field")
    if mode in PIVOT_RUNNING + PIVOT_CHANGES:
        if base != step["names_from"] and step["columns"] != [base]:
            raise WorkflowError("Use the column field or a single row field as the pivot base.")
        if mode in PIVOT_RUNNING and step.get("function", "sum") not in ("sum", "count"):
            raise WorkflowError("Use sum or count for running totals.")
    elif base is not None:
        raise WorkflowError("Only running totals or changes can specify a base field.")


def _pivot_display(step, grouped, labels, matrix, context):
    """Transform aggregated cells. Derive denominators from the underlying records."""
    mode = step["show_as"]
    function = step.get("function", "sum")
    if any(v is not None and not _is_number(v) for row in matrix for v in row):
        raise WorkflowError("Show Values As requires numeric aggregates.")
    zeros = 0

    def ratio(value, total):
        nonlocal zeros
        if value is None or total is None:
            return None
        if total == 0:
            zeros += 1
            return None
        return value / total

    if mode == "percent_grand":
        total = _aggregate(function, [v for _, cells in grouped.values() for values in cells.values() for v in values])
        for row in matrix:
            row[:] = [ratio(v, total) for v in row]
    elif mode == "percent_row":
        for row, (_, cells) in zip(matrix, grouped.values()):
            total = _aggregate(function, [v for values in cells.values() for v in values])
            row[:] = [ratio(v, total) for v in row]
    elif mode == "percent_column":
        for i, label in enumerate(labels):
            total = _aggregate(function, [v for _, cells in grouped.values() for v in cells.get(label, ())])
            for row in matrix:
                row[i] = ratio(row[i], total)
    else:
        context.warnings.append("Pivot comparisons follow first-seen order. Confirm the order of the base field.")
        across = step["base_field"] == step["names_from"]
        for i in range(len(matrix) if across else len(labels)):
            series = matrix[i].copy() if across else [row[i] for row in matrix]
            if any(v is None for v in series):
                raise WorkflowError("Check missing pivot cells before applying ordered calculations.")
            total = sum(series) if mode == "percent_running" else None
            cumulative = 0
            for j, value in enumerate(series):
                if mode in PIVOT_RUNNING:
                    cumulative += value
                    result = cumulative if total is None else ratio(cumulative, total)
                elif not j:
                    result = None
                else:
                    previous = series[j-1]
                    change = value - previous
                    result = change if mode == "difference" else ratio(change, previous)
                if across:
                    matrix[i][j] = result
                else:
                    matrix[j][i] = result
    if any(not _cell(value) for row in matrix for value in row):
        raise WorkflowError("Pivot calculation exceeded the numeric range.")
    if zeros:
        context.warnings.append(f"Zero denominators left {zeros:,} pivot cells blank.")


@operation("pivot", "Pivot values into columns", columns=Field(_strings, "distinct grouping columns"),
           names_from=COLUMN, values_from=COLUMN, function=_choice("sum", "mean", "count", "unique_count",
                                                                  "min", "max", "median", required=False),
           show_as=_choice(*PIVOT_SHARES, *PIVOT_RUNNING, *PIVOT_CHANGES, required=False),
           base_field=Field(_string, "a column name", False))
def _pivot(table, step, context):
    fixed = _indices(table, step["columns"])
    names, values = _indices(table, [step["names_from"], step["values_from"]])
    labels = {}
    grouped = {}
    for row in table["rows"]:
        key = [row[i] for i in fixed]
        code = _key([row[names]])
        if code not in labels:
            label = str(row[names]) if row[names] is not None else "(missing)"
            if label in labels.values() or label in step["columns"]:
                raise WorkflowError("Pivot would generate duplicate column names.")
            labels[code] = label
            _size(len(fixed) + len(labels), len(grouped))
        cells = grouped.setdefault(_key(key), (key, defaultdict(list)))[1]
        cells[code].append(row[values])
    _size(len(fixed) + len(labels), len(grouped))
    function = step.get("function", "sum")
    matrix = [[_aggregate(function, cells[label]) if label in cells else None for label in labels]
              for _, cells in grouped.values()]
    if step.get("show_as"):
        _pivot_display(step, grouped, labels, matrix, context)
    return _table(step["columns"] + list(labels.values()),
                  [key + row for (key, _), row in zip(grouped.values(), matrix)])


@operation("conditional", "Create a conditional column", column=COLUMN, source=COLUMN,
           operator=OPERATOR, value=MATCH_VALUE, then=VALUE, **{"else": VALUE})
def _conditional(table, step, _context):
    index = _indices(table, [step["source"]])[0]
    return _derive(table, step["column"], lambda row:
                   step["then"] if _matches(row[index], step["operator"], step.get("value")) else step["else"])


@operation("validate", "Check data quality", columns=COLUMNS, rule=_choice("non_null", "unique"))
def _validate(table, step, context):
    positions = _indices(table, step["columns"])
    cells = [[row[index] for index in positions] for row in table["rows"]]
    if step["rule"] == "non_null":
        violations = sum(None in row for row in cells)
    else:
        violations = len(cells) - len({_key(row) for row in cells})
    if violations:
        context.warnings.append(f"Validation {step['rule']} found {violations:,} violations.")
    return table


@operation("export", "Mark result for export")
def _export(table, _step, _context):
    return table


ALIASES = {
    "select_columns": "select", "drop_columns": "drop", "rename_columns": "rename",
    "reorder_columns": "reorder", "sort_rows": "sort", "filter_rows": "filter",
    "remove_duplicates": "drop_duplicates", "fill_missing_values": "fill_missing",
    "drop_missing_values": "drop_missing", "convert_dtype": "cast", "trim_whitespace": "trim",
    "parse_dates": "parse_date", "calculated_column": "calculate",
    "concatenate": "concat", "conditional_column": "conditional",
}


def _notes(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or len(value) > 40 or not all(_string(item) for item in value):
        raise WorkflowError(f"Workflow {field} must be a list of up to 40 short text entries.")
    return value.copy()


def validate_workflow(definition: Any) -> Workflow:
    """Normalize a JSON definition and reject all unsupported configuration."""
    if not isinstance(definition, dict) or not _string(definition.get("name")):
        raise WorkflowError("Give the workflow a name.")
    summary = definition.get("summary", "")
    if not isinstance(summary, str) or len(summary) > 4_000:
        raise WorkflowError("Workflow summary must be text up to 4,000 characters.")
    inputs, steps = definition.get("inputs"), definition.get("steps")
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 12:
        raise WorkflowError("Declare between one and twelve workflow inputs.")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise WorkflowError(f"Specify between one and {MAX_STEPS} transformation steps.")

    normalized_inputs = []
    ids = set()
    for item in inputs:
        if not isinstance(item, dict):
            raise WorkflowError("Each workflow input must contain an identifier and required columns.")
        id_, columns = item.get("id"), item.get("required_columns", [])
        if not isinstance(id_, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}", id_):
            raise WorkflowError("Input identifiers must be 1–64 letters, digits, underscores, or hyphens.")
        if id_ in ids or not _strings(columns):
            raise WorkflowError(f"Input {id_!r} must have a unique identifier and distinct required columns.")
        ids.add(id_)
        normalized = {"id": id_, "required_columns": columns.copy()}
        mapping = item.get("column_mapping", {})
        if not isinstance(mapping, dict) or not set(mapping).issubset(columns):
            raise WorkflowError(f"Input {id_!r} can only map declared required columns.")
        resolved = [mapping.get(name, name) for name in columns]
        if not _strings(resolved) or any(source in columns and source != name for name, source in mapping.items()):
            raise WorkflowError(f"Input {id_!r} needs a distinct source for each required column.")
        if mapping:
            normalized["column_mapping"] = mapping.copy()
        normalized_inputs.append(normalized)

    normalized_steps = []
    for position, original in enumerate(steps, start=1):
        try:
            normalized_steps.append(_validate_step(original, position, ids))
        except WorkflowError as exc:
            raise WorkflowError(f"Step {position}: {exc}") from exc
    result: Workflow = {
        "name": definition["name"].strip(), "summary": summary.strip(),
        "inputs": normalized_inputs, "steps": normalized_steps,
        "assumptions": _notes(definition.get("assumptions", []), "assumptions"),
        "warnings": _notes(definition.get("warnings", []), "warnings"),
    }
    if "validation_recommendations" in definition:
        result["validation_recommendations"] = _notes(definition["validation_recommendations"], "validation recommendations")
    if "expected_output_schema" in definition:
        expected_columns = definition["expected_output_schema"]
        if not _strings(expected_columns):
            raise WorkflowError("Expected output columns must be distinct column names.")
        result["expected_output_schema"] = expected_columns.copy()
    return result


def _validate_step(original: Any, position: int, ids: set[str]) -> dict[str, Any]:
    if not isinstance(original, dict) or not _string(original.get("operation")):
        raise WorkflowError("Choose an operation.")
    step = original.copy()
    name = step["operation"] = ALIASES.get(step["operation"], step["operation"])
    entry = REGISTRY.get(name)
    if entry is None:
        raise WorkflowError(f"Unsupported operation {name!r}.")
    metadata = {"id", "operation", "description", "input"}
    unknown = step.keys() - entry.fields.keys() - metadata
    if unknown:
        raise WorkflowError(f"Unexpected options for {name}: {', '.join(sorted(unknown))}.")
    for key, field in entry.fields.items():
        if key not in step:
            if field.required:
                raise WorkflowError(f"{name} needs {key!r} ({field.label}).")
        elif not field.check(step[key]):
            raise WorkflowError(f"{key!r} must be {field.label}.")
    for key in ("id", "description"):
        if key in step and not _string(step[key]):
            raise WorkflowError(f"{key!r} must be short text.")
    if "input" in step and (position != 1 or not _string(step["input"]) or step["input"] not in ids):
        raise WorkflowError("Only the first step can select a declared starting input.")
    if name == "pivot":
        _check_pivot(step)
    if name in {"filter", "conditional"}:
        _check_match(step)
    if name == "calculate":
        _expression(step["expression"])
    if name == "lookup":
        sources = [step["source"], *step.get("extra_sources", [])]
        if step.get("match", "exact") != "exact":
            if len(sources) != 1:
                raise WorkflowError("Threshold matching requires one numeric key.")
            if step.get("syntax") == "legacy" and step.get("search") == "first":
                raise WorkflowError("Legacy threshold matching uses the last duplicate.")
        keys = [step["key"], *step.get("extra_keys", [])]
        if (len(sources) != len(keys) or len(keys) > 6 or len(set(keys)) != len(keys)
                or len(set(sources)) != len(sources)):
            raise WorkflowError("Specify one to six distinct, paired lookup columns.")
    if name == "lookup" and step.get("start_row", 2) > step.get("end_row", 1048576):
        raise WorkflowError("Lookup range must start before it ends.")
    if name in {"join", "concat", "lookup"} and step["right"] not in ids:
        raise WorkflowError(f"Right input {step['right']!r} is not declared.")
    if name == "join" and len(step["left_on"]) != len(step["right_on"]):
        raise WorkflowError("A join needs the same number of left and right key columns.")
    return step


def table_profile(table: Table) -> dict[str, Any]:
    """Summarize null counts, duplicate rows, and finite numeric ranges."""
    columns, rows = table["columns"], table["rows"]
    nulls = dict.fromkeys(columns, 0)
    sums = dict.fromkeys(columns, 0)
    numeric = set()
    for row in rows:
        for column, cell in zip(columns, row):
            if cell is None:
                nulls[column] += 1
            elif _is_number(cell):
                numeric.add(column)
                sums[column] += cell
    return {
        "rows": len(rows), "columns": len(columns), "nulls": nulls,
        "missing_values": sum(nulls.values()),
        "duplicate_rows": len(rows) - len({_key(row) for row in rows}),
        "numeric_totals": {column: sums[column] for column in columns
                           if column in numeric and _cell(sums[column])},
    }


def execute(definition: Any, inputs: dict[str, Table]) -> dict[str, Any]:
    workflow = validate_workflow(definition)
    data = {}
    warnings = workflow["warnings"].copy()
    for entry in workflow["inputs"]:
        id_ = entry["id"]
        if id_ not in inputs:
            raise WorkflowError(f"Upload the required input {id_!r}.")
        table = _checked_table(inputs[id_])
        mapping = entry.get("column_mapping", {})
        if mapping:
            rename = {source: name for name, source in mapping.items()}
            _indices(table, list(rename))
            names = [rename.get(name, name) for name in table["columns"]]
            if len(set(names)) != len(names):
                raise WorkflowError(f"Input {id_!r} has conflicting mapped columns. Review the source names.")
            table = _table(names, table["rows"])
        try:
            _indices(table, entry["required_columns"])
        except WorkflowError as exc:
            raise WorkflowError(f"Input {id_!r}: {exc}") from exc
        unexpected = [name for name in table["columns"] if name not in entry["required_columns"]]
        if entry["required_columns"] and unexpected:
            warnings.append(f"Input {id_!r} includes additional columns: {', '.join(unexpected)}.")
        data[id_] = table

    current = data[workflow["steps"][0].get("input", workflow["inputs"][0]["id"])]
    start_profile = current_profile = table_profile(current)
    steps = []
    for count, step in enumerate(workflow["steps"], start=1):
        entry = REGISTRY[step["operation"]]
        before = current
        context = Context(data, [])
        started = time.perf_counter()
        try:
            current = entry.apply(current, step, context)
        except (ArithmeticError, WorkflowError) as exc:
            message = str(exc) if isinstance(exc, WorkflowError) else "Numeric operation exceeded its supported range."
            raise WorkflowError(f"Step {count} ({entry.description}): {message}") from exc
        duration = round((time.perf_counter() - started) * 1000, 2)
        after_profile = table_profile(current)
        rows_before, rows_after = current_profile["rows"], after_profile["rows"]
        if rows_before and not rows_after:
            context.warnings.append("This step produced zero rows.")
        nulls_before, nulls_after = current_profile["missing_values"], after_profile["missing_values"]
        steps.append({
            "id": step.get("id", f"step_{count}"), "index": count,
            "operation": step["operation"], "description": step.get("description", entry.description),
            "rows_before": rows_before, "rows_after": rows_after,
            "columns_before": len(before["columns"]), "columns_after": len(current["columns"]),
            "nulls_before": nulls_before, "nulls_after": nulls_after,
            "null_changes": {name: after_profile["nulls"].get(name, 0) - current_profile["nulls"].get(name, 0)
                             for name in dict.fromkeys(before["columns"] + current["columns"])},
            "duration_ms": duration, "warnings": context.warnings, "errors": [],
        })
        warnings.extend(context.warnings)
        current_profile = after_profile
    expected_columns = workflow.get("expected_output_schema")
    if expected_columns and current["columns"] != expected_columns:
        warnings.append("Output columns differ from the proposed output schema. Review column names and order.")
    return {
        "output": current, "steps": steps, "warnings": warnings,
        "status": "completed_with_warnings" if warnings else "executed",
        "profile_before": start_profile, "profile_after": current_profile,
    }


def _close(left: Cell, right: Cell, tolerance: float) -> bool:
    if _is_number(left) and _is_number(right):
        return left == right or abs(left - right) <= tolerance
    return _same(left, right)


def _row_matches(left: list[Cell], right: list[Cell], tolerance: float) -> bool:
    return all(_close(a, b, tolerance) for a, b in zip(left, right))


def _signature(row: list[Cell]) -> tuple:
    # Non-numeric parts partition comparisons without losing tolerance matches.
    return tuple(("number",) if _is_number(value) else _key([value])[0] for value in row)


def _maximum_matches(left: list[list[Cell]], right: list[list[Cell]], tolerance: float) -> int:
    if len(left) * len(right) > 1_000_000:
        raise WorkflowError("Unordered tolerance comparison is too large. Compare ordered rows or choose key columns.")
    neighbors = [[index for index, other in enumerate(right) if _row_matches(row, other, tolerance)]
                 for row in left]
    paired = {}
    for start in range(len(left)):
        pending = [start]
        origin = {}
        visited = {start}
        while pending:
            row = pending.pop()
            open_slot = None
            for index in neighbors[row]:
                if index in origin:
                    continue
                origin[index] = row
                if index not in paired:
                    open_slot = index
                    break
                previous = paired[index]
                if previous not in visited:
                    pending.append(previous)
                    visited.add(previous)
            if open_slot is not None:
                slot = open_slot
                reverse = {value: key for key, value in paired.items()}
                while slot is not None:
                    row = origin[slot]
                    paired[slot] = row
                    slot = reverse.get(row)
                break
    return len(paired)


def _difference_unordered(left, right, tolerance):
    a, b = Counter(_key(row) for row in left), Counter(_key(row) for row in right)
    if tolerance == 0:
        return sum((a - b).values()), sum((b - a).values())
    a_groups, b_groups = defaultdict(list), defaultdict(list)
    # Keep exact rows in each matching group. Removing exact pairs first can
    # eliminate a valid complete pairing when numeric tolerance is nonzero.
    if a == b:
        return 0, 0
    for row in left:
        a_groups[_signature(row)].append(row)
    for row in right:
        b_groups[_signature(row)].append(row)
    matched = 0
    for key, rows in a_groups.items():
        others = b_groups.get(key, [])
        if not others:
            continue
        if Counter(_key(row) for row in rows) == Counter(_key(row) for row in others):
            matched += len(rows)
        else:
            matched += _maximum_matches(rows, others, tolerance)
    return len(left) - matched, len(right) - matched


def compare(output: Table, expected: Table, tolerance: float = 0.0, ordered: bool = True,
            keys: list[str] | None = None) -> dict[str, Any]:
    """Align columns, then compare ordered, unordered, or key-matched rows."""
    if not _is_number(tolerance) or not _cell(tolerance) or tolerance < 0:
        raise WorkflowError("Numeric tolerance must be finite and at least zero.")
    if type(ordered) is not bool:
        raise WorkflowError("Ordered comparison must be true or false.")
    if keys is not None and not _strings(keys):
        raise WorkflowError("Comparison keys must be distinct column names.")
    output, expected = _checked_table(output), _checked_table(expected)
    left_cols, right_cols = output["columns"], expected["columns"]
    extra_columns = [column for column in left_cols if column not in right_cols]
    missing_columns = [column for column in right_cols if column not in left_cols]
    left, right = output["rows"], expected["rows"]
    report = {
        "matched": False, "ordered": ordered, "tolerance": tolerance, "keys": keys or [],
        "output_rows": len(left), "expected_rows": len(right),
        "extra_columns": extra_columns, "missing_columns": missing_columns,
        "extra_rows": 0, "missing_rows": 0, "mismatched_rows": 0, "examples": [],
    }
    if extra_columns or missing_columns:
        return report
    right = _project(expected, left_cols)["rows"]
    if keys:
        positions = _indices(output, keys)

        def keyed(rows):
            result = {}
            for row in rows:
                key = _key([row[i] for i in positions])
                if key in result or any(row[i] is None for i in positions):
                    raise WorkflowError("Key comparison requires unique, non-null keys on both sides.")
                result[key] = row
            return result

        a, b = keyed(left), keyed(right)
        report["extra_rows"], report["missing_rows"] = len(a.keys() - b.keys()), len(b.keys() - a.keys())
        pairs = (([a[key][i] for i in positions], a[key], b[key]) for key in a if key in b)
    elif ordered:
        report["extra_rows"] = max(0, len(left) - len(right))
        report["missing_rows"] = max(0, len(right) - len(left))
        pairs = ((i, a, b) for i, (a, b) in enumerate(zip(left, right), start=1))
    else:
        report["extra_rows"], report["missing_rows"] = _difference_unordered(left, right, tolerance)
        pairs = iter(())
    for location, a, b in pairs:
        if not _row_matches(a, b, tolerance):
            report["mismatched_rows"] += 1
            if len(report["examples"]) < 10:
                report["examples"].append({
                    "location": location, "differences": [
                        {"column": name, "output": x, "expected": y}
                        for name, x, y in zip(left_cols, a, b) if not _close(x, y, tolerance)
                    ],
                })
    report["matched"] = not any(report[f"{kind}_rows"] for kind in ("extra", "missing", "mismatched"))
    return report


def export_python(definition: Any) -> str:
    """Bundle the complete parser, registry, and selected workflow in one script."""
    definition = validate_workflow(definition)
    directory = Path(__file__).resolve().parent
    engine = Path(__file__).read_text(encoding="utf-8").split("\ndef export_python(", 1)[0]
    intake = (directory / "intake.py").read_text(encoding="utf-8")
    intake = intake.replace("from __future__ import annotations\n", "")
    serialized = json.dumps(definition, ensure_ascii=True, allow_nan=False)
    steps = "\n".join(f"# {i}. {REGISTRY[step['operation']].description}" for i, step in enumerate(definition["steps"], 1))
    return (
        "#!/usr/bin/env python3\n"
        + engine + "\n\n# Spreadsheet reader and CSV writer\n" + intake
        + f"\n\n# Workflow steps\n{steps}\nWORKFLOW = json.loads({serialized!r})\n"
        + "\n\n" + (directory / "cli_runtime.py").read_text(encoding="utf-8").split("# Standalone entry point\n", 1)[1]
        + '\nif __name__ == "__main__":\n    run_cli(WORKFLOW)\n'
    )
