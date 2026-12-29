"""Compile a validated subset of the workflow registry to a DuckDB SELECT."""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from typing import Any

from .engine import AGGREGATION_ALIASES, REGISTRY, WorkflowError, _expression, validate_workflow


class SqlExportError(WorkflowError):
    """The workflow cannot be exported without changing its behavior."""


def _quoted(value: str, quote: str) -> str:
    if "\0" in value:
        raise SqlExportError("SQL cannot represent names or literals containing a NUL character.")
    return quote + value.replace(quote, quote * 2) + quote


def _id(value: str) -> str:
    return _quoted(value, '"')


def _literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return _quoted(value, "'")
    if isinstance(value, float):
        token = repr(value)
        return token if "e" in token else token + "e0"
    if abs(value) >= 2**127:
        raise SqlExportError("An integer literal exceeds DuckDB's supported range.")
    return str(value)


def _names(columns: list[str]) -> str:
    return ", ".join(map(_id, columns))


def _check_schema(columns: list[str]) -> None:
    if not columns:
        raise SqlExportError("SQL output needs at least one data column.")
    if any(not isinstance(column, str) or not column.strip() for column in columns):
        raise SqlExportError("SQL column names must be nonempty strings.")
    # DuckDB resolves quoted identifiers case-insensitively.
    if len({name.lower() for name in columns}) != len(columns):
        raise SqlExportError("DuckDB requires column names that are distinct even without capitalization.")
    for column in columns:
        _id(column)


def _require(columns: list[str], names: Sequence[str]) -> None:
    missing = [name for name in names if name not in columns]
    if missing:
        raise SqlExportError(f"SQL export needs the columns {', '.join(missing)} in the source schema.")


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _text(column: str) -> str:
    return (
        f"CASE WHEN {column} IS NULL OR typeof({column}) = 'VARCHAR' "
        f"THEN CAST({column} AS VARCHAR) ELSE error('This operation requires a text column') END"
    )


def _number_type(column: str) -> str:
    types = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT",
             "UINTEGER", "UBIGINT", "UHUGEINT", "BIGNUM", "FLOAT", "DOUBLE")
    names = ", ".join(map(_literal, types))
    return f"(typeof({column}) IN ({names}) OR starts_with(typeof({column}), 'DECIMAL('))"


def _typed(column: str, value) -> tuple[str, str]:
    if isinstance(value, str):
        return f"typeof({column}) = 'VARCHAR'", f"TRY_CAST({column} AS VARCHAR)"
    if isinstance(value, bool):
        return f"typeof({column}) = 'BOOLEAN'", f"TRY_CAST({column} AS BOOLEAN)"
    # Comparisons against a float use binary64, matching spreadsheet engine arithmetic.
    if isinstance(value, int):
        # Compare integral literals against fractional columns without rounding them.
        integral = (
            f"typeof({column}) NOT IN ('FLOAT', 'DOUBLE') "
            f"AND NOT starts_with(typeof({column}), 'DECIMAL(')"
        )
        numeric_cast = (
            f"CASE WHEN {integral} THEN TRY_CAST({column} AS HUGEINT) = {_literal(value)} "
            f"ELSE TRY_CAST({column} AS DOUBLE) = {_literal(float(value))} END"
        )
        return _number_type(column), numeric_cast
    return _number_type(column), f"TRY_CAST({column} AS DOUBLE)"


def _equal(column: str, value) -> str:
    if value is None:
        return f"{column} IS NULL"
    same_type, converted = _typed(column, value)
    comparison = converted if type(value) is int else f"{converted} = {_literal(value)}"
    return f"COALESCE(({same_type}) AND ({comparison}), FALSE)"


_COMPARISONS = {
    "greater_than": ">", "greater_than_or_equal": ">=", "less_than": "<", "less_than_or_equal": "<=",
}
_PYTHON_SPACE = "".join(chr(code) for code in range(0x3001) if chr(code).isspace())


def _predicate(column: str, operator: str, value) -> str:
    if operator in {"is_null", "is_not_null"}:
        return f"{column} IS {'NOT ' if operator == 'is_not_null' else ''}NULL"
    if operator in {"equals", "not_equals"}:
        comparison = _equal(column, value)
        return f"NOT ({comparison})" if operator == "not_equals" else comparison
    if operator in {"in_list", "not_in_list"}:
        disjunction = " OR ".join(f"({_equal(column, item)})" for item in value) or "FALSE"
        return f"NOT ({disjunction})" if operator == "not_in_list" else f"({disjunction})"
    if operator in {"contains", "starts_with", "ends_with"}:
        return f"COALESCE({operator}({_text(column)}, {_literal(value)}), FALSE)"
    sign = _COMPARISONS[operator]
    literal = _literal(value)
    if isinstance(value, str):
        comparison = f"{_text(column)} {sign} {literal}"
    else:
        # CASE returns boolean in each branch and avoids promotion of a precise integer comparison.
        fractional = f"typeof({column}) IN ('FLOAT', 'DOUBLE') OR starts_with(typeof({column}), 'DECIMAL(')"
        as_float = f"TRY_CAST({column} AS DOUBLE) {sign} {_literal(float(value))}"
        if isinstance(value, float):
            numeric = as_float
        else:
            as_int = f"TRY_CAST({column} AS HUGEINT) {sign} {literal}"
            numeric = f"CASE WHEN {fractional} THEN {as_float} ELSE {as_int} END"
        comparison = (
            f"CASE WHEN {column} IS NULL THEN FALSE WHEN {_number_type(column)} THEN {numeric} "
            f"ELSE error('This operation requires a numeric column') END"
        )
    return f"COALESCE(({comparison}), FALSE)"


def _arithmetic(node: ast.AST, columns: list[str]) -> str:
    if isinstance(node, ast.Constant):
        return _literal(node.value)
    if isinstance(node, ast.Call) and node.func.id != "col":
        raise SqlExportError("Use Python export to preserve Excel rounding and blank handling for numeric functions.")
    if isinstance(node, (ast.Name, ast.Call)):
        name = node.id if isinstance(node, ast.Name) else node.args[0].value
        _require(columns, [name])
        return _id(name)
    if isinstance(node, ast.UnaryOp):
        sign = "+" if isinstance(node.op, ast.UAdd) else "-"
        return f"({sign}{_arithmetic(node.operand, columns)})"
    left, right = _arithmetic(node.left, columns), _arithmetic(node.right, columns)
    if isinstance(node.op, ast.Div):
        return f"({left} / NULLIF({right}, 0))"
    signs = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
    sign = signs.get(type(node.op))
    if sign is None:
        raise SqlExportError("Modulo expressions are unavailable because DuckDB and Python use different remainder rules.")
    return f"({left} {sign} {right})"


def _case(column: str, function: str) -> str:
    text = _text(column)
    if function == "title":
        transformed = (
            f"array_to_string(list_transform(regexp_extract_all({text}, '[A-Za-z]+|[^A-Za-z]+'), "
            "lambda token: upper(left(token, 1)) || lower(substring(token, 2))), '')"
        )
    else:
        transformed = f"{function}({text})"
    return (
        f"CASE WHEN {column} IS NULL THEN NULL WHEN regexp_full_match({text}, '[\\x00-\\x7F]*') "
        f"THEN {transformed} ELSE error('Use Python export for Unicode case conversion') END"
    )



def _assignment(column: str, value) -> str:
    literal = _literal(value)
    if value is None:
        return literal
    same_type, _converted = _typed(column, value)
    return (
        f"CASE WHEN ({same_type}) OR typeof({column}) = '\"NULL\"' THEN {literal} "
        f"ELSE error('SQL export requires replacement values with the same type as the column') END"
    )


def _check_conditional_values(first, second) -> None:
    types = {type(value) for value in (first, second) if value is not None}
    if len(types) > 1 and types != {int, float}:
        raise SqlExportError("Conditional values would produce a mixed-type column. Use Python export.")

def _replace_column(columns: list[str], name: str, expression: str, *, create=False) -> tuple[list[str], str]:
    selection = [_id(column) if column != name else f"({expression}) AS {_id(name)}" for column in columns]
    if name not in columns:
        if not create:
            _require(columns, [name])
        columns = columns + [name]
        selection.append(f"({expression}) AS {_id(name)}")
    return columns, ", ".join(selection)


def _join(columns, right_columns, step, previous, right, order):
    _require(columns, step["left_on"])
    _require(right_columns, step["right_on"])
    pairs = list(zip(step["left_on"], step["right_on"]))
    keys = {r: l for l, r in pairs if l == r}
    how = step.get("how", "inner")
    joins = " AND ".join(f"l.{_id(l)} = r.{_id(r)}" for l, r in pairs)
    if how == "anti":
        return columns, f"SELECT l.* FROM {previous} l ANTI JOIN {right} r ON {joins}"
    names = columns.copy()
    coalesce = how in {"right", "outer"}
    selection = [
        f"COALESCE(l.{_id(name)}, r.{_id(name)}) AS {_id(name)}"
        if coalesce and name in keys else f"l.{_id(name)}" for name in columns
    ]
    for name in right_columns:
        if name in keys:
            continue
        alias = name
        suffix = 1
        while alias in names:
            alias = f"{name}_right" if suffix == 1 else f"{name}_right_{suffix}"
            suffix += 1
        names.append(alias)
        selection.append(f"r.{_id(name)} AS {_id(alias)}")
    position = f"row_number() OVER (ORDER BY l.{order} NULLS LAST, r.{order} NULLS LAST) AS {order}"
    projection = ", ".join(selection + [position])
    join = {"inner": "INNER", "left": "LEFT", "right": "RIGHT", "outer": "FULL OUTER"}[how]
    return names, f"SELECT {projection} FROM {previous} l {join} JOIN {right} r ON {joins}"


def _step(step, columns, complete, previous, inputs, order):
    operation = step["operation"]
    listed = step.get("columns", [])
    _require(columns, listed)
    if operation in {"select", "drop", "reorder", "rename"}:
        if operation in {"reorder", "rename"} and not complete:
            raise SqlExportError(f"{operation} requires the complete input schema.")
        names = columns
        if operation == "select":
            names = listed
            complete = True
        elif operation == "drop":
            names = [column for column in columns if column not in listed]
        elif operation == "reorder":
            if set(listed) != set(columns):
                raise SqlExportError("Reordering must list every existing column exactly once.")
            names = listed
        if operation == "rename":
            mapping = step["mapping"]
            _require(columns, list(mapping))
            names = [mapping.get(column, column) for column in columns]
            selection = ", ".join(f"{_id(before)} AS {_id(after)}" for before, after in zip(columns, names))
        else:
            selection = _names(names)
        return names, complete, f"SELECT {selection}, {order} FROM {previous}"
    if operation in {"drop_missing", "filter"}:
        if operation == "drop_missing":
            predicate = " AND ".join(f"{_id(name)} IS NOT NULL" for name in listed)
        else:
            _require(columns, [step["column"]])
            predicate = _predicate(_id(step["column"]), step["operator"], step.get("value"))
        return columns, complete, f"SELECT * FROM {previous} WHERE {predicate}"
    if operation == "drop_duplicates":
        if not listed and not complete:
            raise SqlExportError("Deduplication across all columns requires the complete input schema.")
        partition = _names(listed or columns)
        query = (
            f"SELECT * FROM {previous} QUALIFY "
            f"row_number() OVER (PARTITION BY {partition} ORDER BY {order}) = 1"
        )
        return columns, complete, query
    if operation == "sort":
        direction = "DESC" if step.get("descending") else "ASC"
        criteria = ", ".join(f"{_id(name)} {direction} NULLS LAST" for name in listed)
        return columns, complete, (
            f"SELECT {_names(columns)}, row_number() OVER (ORDER BY {criteria}, {order}) AS {order} "
            f"FROM {previous}"
        )
    if operation in {"trim", "title", "lower", "upper"}:
        replacements = []
        for name in listed:
            column = _id(name)
            value = (f"NULLIF(trim({_text(column)}, {_literal(_PYTHON_SPACE)}), '')"
                     if operation == "trim" else _case(column, operation))
            replacements.append(f"({value}) AS {column}")
        return columns, complete, f"SELECT * REPLACE ({', '.join(replacements)}) FROM {previous}"
    if operation in {"fill_missing", "replace", "calculate", "conditional"}:
        name = step["column"]
        create = operation in {"calculate", "conditional"}
        if not create:
            _require(columns, [name])
        column = _id(name)
        if operation == "fill_missing":
            expression = f"COALESCE({column}, {_assignment(column, step['value'])})"
        elif operation == "replace":
            expression = f"CASE WHEN {_equal(column, step['old'])} THEN {_assignment(column, step['new'])} ELSE {column} END"
        elif operation == "calculate":
            expression = _arithmetic(_expression(step["expression"]), columns)
        else:
            _require(columns, [step["source"]])
            condition = _predicate(_id(step["source"]), step["operator"], step.get("value"))
            _check_conditional_values(step["then"], step["else"])
            expression = f"CASE WHEN {condition} THEN {_literal(step['then'])} ELSE {_literal(step['else'])} END"
        names, selection = _replace_column(columns, name, expression, create=create)
        return names, complete, f"SELECT {selection}, {order} FROM {previous}"
    if operation == "group_by":
        functions = {"sum": "sum", "mean": "avg", "min": "min", "max": "max", "median": "median", "count": "count"}
        fields = list(map(_id, listed))
        names = listed.copy()
        for aggregate in step["aggregations"]:
            function = AGGREGATION_ALIASES.get(aggregate["function"], aggregate["function"])
            column = aggregate["column"]
            if column is not None:
                _require(columns, [column])
            argument = "*" if column is None else _id(column)
            expression = (f"COUNT(DISTINCT {argument})" if function == "unique_count"
                          else f"{functions[function]}({argument})")
            fields.append(f"{expression} AS {_id(aggregate['alias'])}")
            names.append(aggregate["alias"])
        fields.append(f"MIN({order}) AS {order}")
        group = f" GROUP BY {_names(listed)}" if listed else ""
        return names, True, f"SELECT {', '.join(fields)} FROM {previous}{group}"
    if operation in {"join", "concat"}:
        right, right_columns, right_complete = inputs[step["right"]]
        if not complete or not right_complete:
            raise SqlExportError(f"{operation} requires the complete schemas of both inputs.")
        if operation == "join":
            names, query = _join(columns, right_columns, step, previous, right, order)
        else:
            if set(columns) != set(right_columns):
                raise SqlExportError("Concatenation requires matching column names.")
            names = columns
            side = _id(order.strip('"') + "_side")
            query = (
                f"SELECT {_names(columns)}, row_number() OVER (ORDER BY {side}, {order}) AS {order} FROM ("
                f"SELECT {_names(columns)}, {order}, 1 AS {side} FROM {previous} UNION ALL "
                f"SELECT {_names(columns)}, {order}, 2 AS {side} FROM {right})"
            )
        return names, True, query
    if operation == "export":
        return columns, complete, f"SELECT * FROM {previous}"
    raise SqlExportError(f"{REGISTRY[operation].description} has no equivalent in SQL export. Use Python export.")


def export_sql(workflow: dict, input_columns: Mapping[str, Sequence[str]] | None = None) -> str:
    """Return a read-only DuckDB query for sources named by workflow input role.

    An optional role-to-column-list mapping supplies the exact input schema and
    order. A definition-only export is allowed if its output schema is certain.
    """
    definition = validate_workflow(workflow)
    input_columns = input_columns or {}
    roles = [entry["id"] for entry in definition["inputs"]]
    if len({role.lower() for role in roles}) != len(roles):
        raise SqlExportError("DuckDB requires input roles that are distinct even without capitalization.")
    for role in roles:
        if role in input_columns:
            schema = input_columns[role]
            if not isinstance(schema, (list, tuple)):
                raise SqlExportError(f"Input {role!r} needs a list of column names for SQL export.")
            _check_schema(list(schema))
    used = {word.lower() for word in _strings(definition)}
    used.update(word.lower() for role in roles if role in input_columns for word in input_columns[role])
    prefix = "__unsheet_"
    while any(word.startswith(prefix) for word in used):
        prefix += "_"
    order = _id(prefix + "order")
    ctes = []
    inputs = {}
    for number, entry in enumerate(definition["inputs"], 1):
        role = entry["id"]
        complete = role in input_columns
        mapping = entry.get("column_mapping", {})
        required = [mapping.get(name, name) for name in entry["required_columns"]]
        source = list(input_columns[role]) if complete else required
        _check_schema(source)
        _require(source, required)
        reverse = {value: key for key, value in mapping.items()}
        columns = [reverse.get(name, name) for name in source]
        _check_schema(columns)
        selection = ", ".join(f"{_id(before)} AS {_id(after)}" for before, after in zip(source, columns))
        table = _id(prefix + f"input_{number}")
        ctes.append(f"{table} AS (\n  SELECT {selection}, row_number() OVER () AS {order} FROM {_id(role)}\n)")
        inputs[role] = table, columns, complete

    starting_input = definition["steps"][0].get("input", definition["inputs"][0]["id"])
    previous, columns, complete = inputs[starting_input]
    for number, step in enumerate(definition["steps"], 1):
        try:
            if step.get("semantics") == "excel":
                raise SqlExportError("Excel's handling of case and blank cells has no equivalent in SQL export. Use Python export.")
            columns, complete, sql = _step(step, columns, complete, previous, inputs, order)
            _check_schema(columns)
        except SqlExportError as exc:
            raise SqlExportError(f"Step {number}: {exc}") from exc
        previous = _id(prefix + f"step_{number}")
        ctes.append(f"{previous} AS (\n  {sql}\n)")
    if not complete:
        raise SqlExportError("The result retains input columns. Run the workflow to export SQL with its full input schema.")
    return (
        "-- DuckDB query generated by Unsheet. Load each input table under its workflow role.\n"
        "-- Preserve source row order and use consistent column types. See docs/SQL.md.\n"
        + "WITH " + ",\n".join(ctes)
        + f"\nSELECT {_names(columns)} FROM {previous} ORDER BY {order};\n"
    )
