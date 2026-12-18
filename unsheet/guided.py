"""Schema-bound recipes for common requests that span multiple operations."""


def _step(operation, **parameters):
    return {"operation": operation, **parameters}


def _group(column, key, function, alias):
    return _step("group_by", columns=[key], aggregations=[{
        "column": column, "function": function, "alias": alias,
    }])


def _sales(find):
    transaction, status, region, revenue = map(find, ("transaction id", "status", "region", "revenue"))
    return "Revenue by region", [transaction, status, region, revenue], [
        _step("drop_duplicates", columns=[transaction]),
        _step("filter", column=status, operator="not_equals", value="Cancelled"),
        _step("fill_missing", column=region, value="Unknown"),
        _group(revenue, region, "sum", "total_revenue"),
    ], [region, "total_revenue"], ["Keeps the first occurrence of each transaction ID.", "Matches Cancelled exactly."]


def _employees(find):
    employee, department, salary = map(find, ("employee id", "department", "salary"))
    return "Average salary by department", [employee, department, salary], [
        _step("trim", columns=[department]),
        _step("title", columns=[department]),
        _step("drop_missing", columns=[employee]),
        _group(salary, department, "mean", "average_salary"),
    ], [department, "average_salary"], ["Standardizes department names by trimming spaces and applying title case."]


def _monthly(find):
    date, revenue = find("order date"), find("revenue")
    return "Monthly revenue", [date, revenue], [
        _step("parse_date", column=date, granularity="month"),
        _group(revenue, date, "sum", "total_revenue"),
        _step("sort", columns=[date]),
    ], [date, "total_revenue"], ["Groups calendar months using the source order date. Invalid dates require review."]


def _invoices(find):
    invoice, payment = find("invoice id"), find("payment date")
    return "Invoices missing payment dates", [invoice, payment], [
        _step("validate", columns=[invoice], rule="unique"),
        _step("filter", column=payment, operator="is_null"),
    ], None, ["Duplicate invoice IDs are reported in the quality check. Source rows remain available for review."]


RECIPES = {
    "remove duplicate transactions remove cancelled orders fill missing region values with unknown and calculate total revenue by region": _sales,
    "clean the employee dataset standardize department names remove missing employee ids and calculate average salary by department": _employees,
    "convert the order dates into a consistent format and create a monthly revenue report": _monthly,
    "identify duplicate invoices and create a report of invoices with missing payment dates": _invoices,
}

CUSTOMERS = (
    "combine these customer and transaction files using customer id remove customers with no completed "
    "transactions and calculate lifetime revenue per customer"
)


def single_recipe(key, role, columns, resolve):
    recipe = RECIPES.get(key)
    if recipe is None:
        return None
    name, required, steps, output, assumptions = recipe(lambda label: resolve(label, columns))
    return {
        "name": name, "inputs": [{"id": role, "required_columns": required}], "steps": steps,
        "assumptions": assumptions, "expected_output_schema": output or list(columns),
        "validation_recommendations": ["Compare against a known report using the same source files."],
    }


def customer_recipe(tables, resolve):
    source = [
        role for role, table in tables.items()
        if {"status", "revenue"}.issubset({column.casefold() for column in table["columns"]})
    ]
    if len(tables) != 2 or len(source) != 1:
        return None
    transactions = source[0]
    customers = next(role for role in tables if role != transactions)
    columns = tables[transactions]["columns"]
    transaction_key, status, revenue = [resolve(name, columns) for name in ("customer id", "status", "revenue")]
    customer_key = resolve("customer id", tables[customers]["columns"])
    return {
        "name": "Lifetime revenue per customer",
        "inputs": [
            {"id": transactions, "required_columns": [transaction_key, status, revenue]},
            {"id": customers, "required_columns": [customer_key]},
        ],
        "steps": [
            _step("filter", input=transactions, column=status, operator="equals", value="Completed"),
            _step("join", right=customers, left_on=[transaction_key], right_on=[customer_key], how="semi"),
            _group(revenue, transaction_key, "sum", "lifetime_revenue"),
        ],
        "expected_output_schema": [transaction_key, "lifetime_revenue"],
        "assumptions": ["Counts only transactions with status Completed and a matching customer ID."],
        "validation_recommendations": ["Check unmatched customer counts before exporting."],
    }
