"""Machine-readable catalogue for the loopback API."""

from copy import deepcopy

SECTIONS = {
    "/health": [("get", "Read server status")],
    "/api/dashboard": [("get", "Read workspace metrics")],
    "/api/templates": [("get", "List examples")],
    "/api/demos/{demo}": [("post", "Load synthetic example", 201)],
    "/api/operations": [("get", "List supported workflow operations")],
    "/api/files": [("get", "List spreadsheet files"), ("post", "Upload spreadsheet", 201, "binary")],
    "/api/files/{file_id}": [("get", "Read file metadata"), ("delete", "Delete file", 204)],
    "/api/files/{file_id}/preview": [("get", "Read file preview")],
    "/api/files/{file_id}/sheet": [("post", "Read an alternate worksheet", 201, "Sheet")],
    "/api/workflows": [("get", "List saved workflows"), ("post", "Save workflow", 201, "DefinitionRequest")],
    "/api/workflows/generate": [("post", "Draft workflow from instructions", 200, "Generate")],
    "/api/workflows/infer": [("post", "Draft workflow from example input and output", 200, "Infer")],
    "/api/workflows/{workflow_id}": [
        ("get", "Read saved workflow"), ("patch", "Save workflow version", 200, "DefinitionRequest"),
        ("delete", "Delete workflow", 204),
    ],
    "/api/workflows/{workflow_id}/versions": [("get", "List workflow versions")],
    "/api/workflows/{workflow_id}/execute": [("post", "Execute saved workflow", 201, "SavedRun")],
    "/api/workflows/{workflow_id}/python": [("get", "Download standalone Python")],
    "/api/workflows/{workflow_id}/json": [("get", "Download workflow definition")],
    "/api/runs": [("get", "List recent runs"), ("post", "Execute a workflow", 201, "Run")],
    "/api/runs/{run_id}": [("get", "Read run report")],
    "/api/runs/{run_id}/results": [("get", "Read run output preview")],
    "/api/runs/{run_id}/download": [("get", "Download output CSV")],
    "/api/runs/{run_id}/validation": [("get", "Download validation JSON")],
    "/api/runs/{run_id}/python": [("get", "Download standalone Python")],
    "/api/runs/{run_id}/json": [("get", "Download workflow definition")],
    "/api/recordings": [("post", "Upload reference recording", 201, "binary")],
    "/api/recordings/{recording_id}": [("get", "Read recording metadata"), ("delete", "Delete recording", 204)],
    "/api/recordings/{recording_id}/analyze": [("post", "Analyze or prepare review", 200, "Analysis")],
    "/api/recordings/{recording_id}/media": [("get", "Stream recording")],
}


def _reference(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _object(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required)}


def _string_array():
    return {"type": "array", "items": {"type": "string"}}


def _schemas():
    text = {"type": "string"}
    identity = {"type": "string", "pattern": "^[a-f0-9]{32}$"}
    bindings = {"type": "object", "additionalProperties": identity, "minProperties": 1, "maxProperties": 12}
    workflow = _object({
        "name": text, "summary": text, "steps": {"type": "array", "items": {"type": "object"}},
        "inputs": {"type": "array", "items": _object({"id": text, "required_columns": _string_array(), "column_mapping": {"type": "object", "additionalProperties": text}}, ["id"])},
        "assumptions": _string_array(), "warnings": _string_array(),
        "expected_output_schema": _string_array(), "validation_recommendations": _string_array(),
    }, ["name", "inputs", "steps"])
    run_properties = {
        "inputs": bindings, "expected_id": identity, "ordered": {"type": "boolean"},
        "tolerance": {"type": "number", "minimum": 0}, "keys": _string_array(),
    }
    return {
        "Error": _object({"error": text}, ["error"]),
        "Sheet": _object({"sheet": text}, ["sheet"]),
        "Workflow": workflow,
        "DefinitionRequest": _object({"workflow": _reference("Workflow")}, ["workflow"]),
        "Generate": _object({"instruction": text, "inputs": bindings}, ["instruction", "inputs"]),
        "Infer": _object({"inputs": bindings, "expected_id": identity}, ["inputs", "expected_id"]),
        "SavedRun": _object(run_properties, ["inputs"]),
        "Run": _object(run_properties | {"workflow": _reference("Workflow"), "workflow_id": identity}, ["inputs", "workflow"]),
        "Analysis": _object({"inputs": bindings, "send_to_openai": {"type": "boolean"}, "instruction": text}, ["inputs"]),
    }


def _response_media(path):
    if path.endswith("/python"):
        return {"text/plain": {"schema": {"type": "string"}}}
    if path.endswith("/download"):
        return {"text/csv": {"schema": {"type": "string"}}}
    if path.endswith("/media"):
        return {mime: {"schema": {"type": "string", "format": "binary"}} for mime in (
            "video/mp4", "video/quicktime", "video/webm"
        )}
    return {"application/json": {"schema": _reference("Workflow") if path.endswith("/json") else {}}}


def describe():
    paths = {}
    for path, definitions in SECTIONS.items():
        path_params = [
            {"in": "path", "name": part[1:-1], "required": True, "schema": {"type": "string"}}
            for part in path.split("/") if part.startswith("{")
        ]
        operations = {}
        for method, summary, *options in definitions:
            code, *request = options or (200,)
            outcome = {"description": "Success"}
            if code != 204:
                outcome["content"] = _response_media(path)
            errors = {"description": "Request rejected", "content": {"application/json": {"schema": _reference("Error")}}}
            operation = {"summary": summary, "responses": {str(code): outcome, "default": errors}}
            if path.endswith("/media"):
                operation["responses"]["206"] = outcome | {"description": "Requested byte range"}
            params = deepcopy(path_params)
            if request and request[0] == "binary":
                fields = ["name", "sheet"] if path == "/api/files" else ["name", "duration"]
                params.extend({
                    "in": "query", "name": field, "required": field == "name", "schema": {
                        "type": "number" if field == "duration" else "string"
                    }
                } for field in fields)
                operation["requestBody"] = {"required": True, "content": {
                    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
                }}
            elif request:
                operation["requestBody"] = {"required": True, "content": {
                    "application/json": {"schema": _reference(request[0])}
                }}
            if params:
                operation["parameters"] = params
            operations[method] = operation
        paths[path] = operations
    return {
        "openapi": "3.1.0", "info": {"title": "Unsheet Local API", "version": "0.1.0"},
        "servers": [{"url": "/"}], "paths": paths, "components": {"schemas": _schemas()},
    }
