"""Shared command line for the package and standalone exports."""

from pathlib import Path

from .intake import MAX_UPLOAD, parse, csv_bytes
from .engine import WorkflowError, execute


# Standalone entry point
def run_cli(workflow, arguments=None):
    import argparse
    import sys
    import os
    import tempfile

    parser = argparse.ArgumentParser(description=workflow["name"])
    parser.add_argument("--input", action="append", required=True, metavar="[ID=]PATH",
                        help="Input CSV, XLSX or XLSM path. Repeat with ID=PATH for multiple inputs.")
    parser.add_argument("--sheet", action="append", default=[], metavar="[ID=]SHEET",
                        help="XLSX or XLSM worksheet name. Use ID=SHEET for multiple inputs.")
    parser.add_argument("--output", required=True, type=Path, help="Path for the result CSV.")
    args = parser.parse_args(arguments)
    try:
        input_ids = {entry["id"] for entry in workflow["inputs"]}

        def assignments(values):
            assigned = {}
            for value in values:
                candidate, separator, name = value.partition("=")
                if separator and candidate in input_ids:
                    id_, item = candidate, name
                elif len(input_ids) == 1:
                    id_, item = next(iter(input_ids)), value
                else:
                    raise WorkflowError("Supply each value with its declared input ID.")
                if id_ in assigned:
                    raise WorkflowError(f"Input {id_!r} was specified more than once.")
                assigned[id_] = item
            return assigned

        sources = {}
        sheets = assignments(args.sheet)
        for id_, source in assignments(args.input).items():
            path = Path(source)
            if path.resolve() == args.output.resolve():
                raise WorkflowError("Choose an output path different from every input.")
            with path.open("rb") as stream:
                sources[id_] = parse(stream.read(MAX_UPLOAD + 1), path.name, sheets.get(id_))
        result = execute(workflow, sources)
        payload = csv_bytes(result["output"])
        with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(payload)
                stream.close()
                os.replace(temporary, args.output)
            finally:
                temporary.unlink(missing_ok=True)
        for warning in result["warnings"]:
            print(f"Warning: {warning}", file=sys.stderr)
        print(f"Wrote {len(result['output']['rows'])} rows to {args.output}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Unsheet: {exc}\n")
