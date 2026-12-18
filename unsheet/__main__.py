"""Run a workflow definition directly from disk."""

import argparse
import json
from pathlib import Path

from .cli_runtime import run_cli
from .engine import validate_workflow


def main():
    parser = argparse.ArgumentParser(prog="python -m unsheet")
    commands = parser.add_subparsers(required=True)
    run = commands.add_parser("run", help="Run a workflow from a JSON definition")
    run.add_argument("definition", type=Path)
    run.add_argument("options", nargs=argparse.REMAINDER, help="--input [ID=]FILE --output FILE")
    args = parser.parse_args()
    try:
        with args.definition.open("rb") as stream:
            data = stream.read(262145)
        if len(data) > 262144:
            raise ValueError("Workflow definitions are limited to 256 KB.")
        workflow = validate_workflow(json.loads(data))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    run_cli(workflow, args.options)


if __name__ == "__main__":
    main()
