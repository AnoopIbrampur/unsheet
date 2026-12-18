"""Check generated example artifacts and their independent reference outputs."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from unsheet.demos import list_demos, load_demo, write_examples
from unsheet.engine import compare, execute, export_python
from unsheet.intake import parse


class DemoTests(unittest.TestCase):
    def test_expected_totals_and_demo_catalog(self):
        self.assertEqual([demo["id"] for demo in list_demos()],
                         ["sales", "reconciliation", "invoices", "basketball"])
        sales = load_demo("sales")
        self.assertEqual(len(sales["inputs"]["sales"]["rows"]), 5_945)
        self.assertEqual(set(row[0] for row in sales["expected"]["rows"]),
                         {"Midwest", "Northeast", "South", "West", "Unknown"})
        reconciliation = load_demo("reconciliation")
        self.assertIn("Unmatched", {row[0] for row in reconciliation["expected"]["rows"]})
        invoices = load_demo("invoices")
        self.assertTrue(all(row[3] is None for row in invoices["expected"]["rows"]))
        basketball = load_demo("basketball")
        points = [row[2] for row in basketball["expected"]["rows"]]
        self.assertEqual(points, sorted(points, reverse=True))

    def test_generation_matches_checked_in_examples(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            write_examples(output)
            root = Path(__file__).resolve().parents[1] / "examples"
            for example in output.rglob("*"):
                if example.is_file():
                    checked_in = root / example.relative_to(output)
                    self.assertEqual(checked_in.read_bytes(), example.read_bytes())
            transaction_file = output / "datasets" / "sales-sales.csv"
            parsed = parse(transaction_file.read_bytes(), transaction_file.name)
            self.assertEqual(parsed, load_demo("sales")["inputs"]["sales"])

    def test_engine_matches_all_independent_reference_outputs(self):
        for spec in list_demos():
            with self.subTest(demo=spec["id"]):
                demo = load_demo(spec["id"])
                result = execute(demo["workflow"], demo["inputs"])
                report = compare(result["output"], demo["expected"], tolerance=1e-7)
                self.assertTrue(report["matched"], report)

    def test_exported_scripts_reproduce_reference_outputs_outside_the_repository(self):
        datasets = Path(__file__).resolve().parents[1] / "examples" / "datasets"
        with TemporaryDirectory() as directory:
            target = Path(directory)
            script = target / "automation.py"
            result_path = target / "result.csv"
            for spec in list_demos():
                with self.subTest(demo=spec["id"]):
                    demo_id = spec["id"]
                    demo = load_demo(demo_id)
                    script.write_text(export_python(demo["workflow"]), encoding="utf-8")
                    args = [sys.executable, "-I", str(script), "--output", str(result_path)]
                    for input_id in spec["input_ids"]:
                        args.extend(["--input", f"{input_id}={datasets / f'{demo_id}-{input_id}.csv'}"])
                    completed = subprocess.run(args, cwd=target, capture_output=True, text=True, timeout=30)
                    self.assertEqual(completed.returncode, 0, completed.stderr)
                    result = parse(result_path.read_bytes(), result_path.name)
                    report = compare(result, demo["expected"], tolerance=1e-7)
                    self.assertTrue(report["matched"], report)

    def test_unknown_demo(self):
        with self.assertRaisesRegex(ValueError, "not found"):
            load_demo("missing")
