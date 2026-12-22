"""Shared evaluation for scheduled and interactive runs."""
from . import engine


def preview(table):
    return {"columns": table["columns"], "rows": table["rows"][:100]}


def validate_input_size(tables):
    input_count = sum(len(table["rows"]) for table in tables.values())
    if input_count > 250_000 or sum(len(t["rows"]) * len(t["columns"]) for t in tables.values()) > 2_000_000:
        raise ValueError("A run can process up to 250,000 input rows and 2 million input cells.")
    return input_count


def evaluate(store, workflow, request):
    bindings = request["inputs"]
    expected_id = request.get("expected_id")
    all_bindings = bindings | ({"#expected": expected_id} if expected_id else {})
    tables = store.tables(all_bindings)
    expected = tables.pop("#expected", None)
    first_role = workflow["steps"][0].get("input", workflow["inputs"][0]["id"])
    first = tables[first_role]
    input_count = validate_input_size(tables)
    try:
        execution = engine.execute(workflow, tables)
    except engine.WorkflowError as exc:
        return "failed", 0, {
            "workflow": workflow, "input_preview": preview(first), "output": None, "steps": [],
            "warnings": [], "validation": None, "error": str(exc),
        }
    validation = None
    warnings = execution["warnings"]
    status = "warnings" if warnings else "completed"
    if expected is not None:
        try:
            validation = engine.compare(
                execution["output"], expected, request.get("tolerance", 1e-8),
                request.get("ordered", True), request.get("keys"),
            )
            status = "verified" if validation["matched"] else "review"
        except engine.WorkflowError as exc:
            warnings.append(f"Expected output comparison requires review: {exc}")
            validation = {"matched": False, "error": str(exc)}
            status = "review"
    details = execution | {
        "input_columns": {name: table["columns"] for name, table in tables.items()},
        "workflow": workflow, "input_preview": preview(first), "validation": validation,
        "input_rows": len(first["rows"]), "output_rows": len(execution["output"]["rows"]),
    }
    details.pop("status")
    return status, input_count, details
