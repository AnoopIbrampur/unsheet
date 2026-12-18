"""Build portable workflow artifacts in memory."""

from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile

from .engine import export_python
from .sql import export_sql, SqlExportError


def report(run):
    return {key: run.get(key) for key in (
        "id", "status", "steps", "warnings", "validation", "profile_before", "profile_after", "error"
    )}


def bundle(run):
    workflow = run["workflow"]
    inputs = " ".join(f"--input {item['id']}={item['id']}.csv" for item in workflow["inputs"])
    contents = {
        "workflow.py": export_python(workflow),
        "workflow.json": json.dumps(workflow, indent=2, ensure_ascii=False),
        "validation.json": json.dumps(report(run), indent=2, ensure_ascii=False),
        "requirements.txt": "# Python 3.11 or later. Standard library only.\n",
    }
    try:
        contents["workflow.sql"] = export_sql(workflow, input_columns=run.get("input_columns"))
        sql_note = "The optional DuckDB query expects tables named after the input roles."
    except SqlExportError:
        sql_note = "This workflow requires the Python runner."
    contents["README.txt"] = (
        "Unsheet automation bundle\n\n"
        "Extract the archive and supply your CSV or XLSX files. Replace the example paths below.\n"
        "Run with Python 3.11 or newer from the extracted directory.\n\n"
        f"python3 workflow.py {inputs} --output result.csv\n\n"
        "Choose a new output path. Existing output files are replaced after a successful run.\n"
        "For Excel workbooks choose an alternate worksheet with --sheet ROLE=NAME.\n"
        "The validation report describes the original run and may include mismatch examples.\n"
        "Check fresh results separately. " + sql_note + "\n"
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, value in contents.items():
            archive.writestr(name, value)
    return buffer.getvalue()
