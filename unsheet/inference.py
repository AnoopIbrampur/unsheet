"""Conservative proposals from a source sheet and a known result."""

from .engine import compare, execute, validate_workflow


class InferenceError(ValueError):
    pass


def _column_mapping(source, expected):
    source_cols, output_cols = source["columns"], expected["columns"]
    mapping = {name: name for name in output_cols if name in source_cols}
    unknown = [name for name in output_cols if name not in mapping]
    if not unknown:
        return mapping
    if not source["rows"] or len(source["rows"]) != len(expected["rows"]):
        raise InferenceError("Renamed columns require comparable rows in the same order.")
    remaining = [name for name in source_cols if name not in mapping]
    for name in unknown:
        output_index = output_cols.index(name)
        signature = tuple((type(row[output_index]), row[output_index]) for row in expected["rows"])
        candidates = []
        for candidate in remaining:
            index = source_cols.index(candidate)
            if all((type(row[index]), row[index]) == cell for row, cell in zip(source["rows"], signature)):
                candidates.append(candidate)
        if len(candidates) != 1:
            raise InferenceError(f"Could not map output column '{name}' to one distinct source column.")
        mapping[name] = candidates[0]
        remaining.remove(candidates[0])
    return mapping


def infer_workflow(role, source, expected):
    """Propose an exact reported projection, rename, or whole-result deduplication."""
    if len(source["rows"]) * len(source["columns"]) > 250_000:
        raise InferenceError("Spreadsheet comparison supports up to 250,000 source cells.")
    fields = _column_mapping(source, expected)
    projected = [fields[name] for name in expected["columns"]]
    rename = {original: new for new, original in fields.items() if new != original}
    steps = []
    if projected != source["columns"]:
        steps.append({"operation": "select", "columns": projected})
    if rename:
        steps.append({"operation": "rename", "mapping": rename})
    if len(expected["rows"]) < len(source["rows"]):
        steps.append({"operation": "drop_duplicates", "columns": expected["columns"]})
    if not steps:
        steps.append({"operation": "export"})
    workflow = validate_workflow({
        "name": "Workflow from example output",
        "summary": "Propose transformations by comparing source and expected spreadsheets.",
        "inputs": [{"id": role, "required_columns": projected}],
        "steps": steps,
        "expected_output_schema": expected["columns"],
        "assumptions": ["These steps reproduce the supplied example in row order. Other business rules could produce the same result."],
        "validation_recommendations": ["Check the proposal against a second source and expected output pair before reuse."],
    })
    result = execute(workflow, {role: source})
    if not compare(result["output"], expected)["matched"]:
        raise InferenceError("Column selection, renaming, and exact deduplication could not reproduce this output. Describe the additional rules explicitly.")
    return workflow
