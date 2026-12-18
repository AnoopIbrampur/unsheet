"""Check downloaded artifacts outside the repository."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from test_server import serving


class BundleTests(unittest.TestCase):
    def test_download_reproduces_report(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, demo = call("POST", "/api/demos/sales")
            _, run = call("POST", "/api/runs", {
                "workflow": demo["workflow"], "inputs": {"sales": demo["inputs"]["sales"]["id"]},
                "expected_id": demo["expected"]["id"],
            })
            base = "/api/runs/" + run["id"]
            code, data = call("GET", base + "/bundle")
            self.assertEqual(code, 200)
            root = Path(directory)
            with ZipFile(BytesIO(data)) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "workflow.py", "workflow.json", "workflow.sql", "validation.json", "requirements.txt", "README.txt"
                })
                self.assertEqual(archive.read("workflow.sql"), call("GET", base + "/sql")[1])
                self.assertTrue(json.loads(archive.read("validation.json"))["validation"]["matched"])
                for name in ("workflow.py", "workflow.json"):
                    (root / name).write_bytes(archive.read(name))
            source = Path("examples/datasets/sales-sales.csv").resolve()
            expected = call("GET", base + "/download")[1]
            for command, cwd in [([str(root / "workflow.py")], root),
                                 (["-m", "unsheet", "run", str(root / "workflow.json")], Path.cwd())]:
                output = root / "output.csv"
                result = subprocess.run([sys.executable, *command, "--input", str(source), "--output", str(output)],
                                        cwd=cwd, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.read_bytes(), expected)
                output.unlink()

    def test_unsupported_sql_keeps_python_available(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, file = call("POST", "/api/files?name=source.csv", b"age\n5\n")
            _, run = call("POST", "/api/runs", {
                "workflow": {"name": "Remainder", "inputs": [{"id": "data"}], "steps": [
                    {"operation": "calculate", "column": "remainder", "expression": "age % 2"}]},
                "inputs": {"data": file["id"]},
            })
            base = "/api/runs/" + run["id"]
            self.assertEqual(call("GET", base + "/sql")[0], 422)
            with ZipFile(BytesIO(call("GET", base + "/bundle")[1])) as archive:
                self.assertNotIn("workflow.sql", archive.namelist())
                self.assertIn("workflow.py", archive.namelist())
