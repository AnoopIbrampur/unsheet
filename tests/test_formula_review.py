from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_server import serving
from unsheet.engine import execute
from unsheet.local_vision import propose, review, LARGE_MODEL
from unsheet.providers import ProviderError


def frame(time, heading, controls=""):
    return {"time": time, "heading": heading, "subtitle": "", "controls": controls}


class FormulaTests(unittest.TestCase):
    tables = {"input": {"columns": ["Area", "Unit Price", "Units", "Discount"],
                        "rows": [["W", 20, 3, 0.5], ["N", 50, 2, 0], ["W", 10, 2, 0]]}}

    def draft(self, *items):
        return propose({"duration": 30}, self.tables, list(items))

    def test_relative_and_structured_formulas(self):
        for expression in ("=$B2*C2*(1-D2)", "=[@[Unit Price]]*[@Units]*(1-[@Discount])",
                           "unit_price × units × (1 − Discount)"):
            with self.subTest(expression=expression):
                result = self.draft(
                    frame(1, "Calculated column", f"New column: Total\nFormula: {expression}"),
                    frame(3, "Group by", "Group by: Area\nColumn: Total\nFunction: Sum"),
                    frame(5, "Sort range", "Column: sum_Total\nOrder: Descending"),
                )
                self.assertFalse(result["ambiguities"])
                self.assertEqual(execute(result["workflow"], self.tables)["output"]["rows"], [["N", 100], ["W", 50]])

    def test_unknown_unsafe_and_cross_row_formulas(self):
        for expr in ("=B2*C3", "=B$2*C2", "=G2", "=B1+C1", "=QTY*Units", "=SUM(B2:B10)",
                     "=B2**C2", "=B2%2", "=B2+open('file')", "=1+2", "=A2!B2"):
            with self.subTest(expr=expr):
                result = self.draft(frame(1, f"Calculate Total = {expr}"))
                self.assertIsNone(result["workflow"])
                self.assertTrue(result["ambiguities"])

    def test_schema_follows_renames_and_duplicate_columns_are_rejected(self):
        result = self.draft(frame(1, "Rename column", "Column: Units\nNew name: Count"),
                            frame(2, "Calculate Gross = Count*unit_price"),
                            frame(3, "Rename Gross to Area"))
        self.assertEqual(len(result["workflow"]["steps"]), 2)
        self.assertIn("duplicate", result["ambiguities"][0])
        self.assertEqual(execute(result["workflow"], self.tables)["output"]["rows"][0][-1], 60)

    def test_invalid_or_reordered_readings(self):
        for items in [[], [frame(1,"a")]*2, [frame(31,"a")], [frame(0,"a"*501)], [None], [{}]]:
            with self.assertRaises(ProviderError):
                self.draft(*items)

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_retry_empty_dialog_and_limit_model(self, read, _):
        frames = [{"time": 1, "image": "/9j//9k="}]
        read.side_effect = [frame(1, "Filter rows"), frame(1, "Filter rows", "Column: Units\nOperator: >=\nValue: 3")]
        draft = review({"duration": 4}, self.tables, frames, LARGE_MODEL)
        self.assertEqual(execute(draft["workflow"], self.tables)["output"]["rows"], self.tables["input"]["rows"][:1])
        self.assertTrue(read.call_args.kwargs["retry"])
        with self.assertRaises(ProviderError):
            review({"duration": 4}, self.tables, frames, "unlisted:cloud")

    @patch("unsheet.local_vision._call", side_effect=AssertionError("No model request expected"))
    def test_correct_a_misreading_via_http_offline(self, _):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, example = call("POST", "/api/recordings/example")
            path = "/api/recordings/" + example["recording"]["id"] + "/propose"
            body = {"inputs": {"input": example["source"]["id"]}, "readings": [frame(1, "Sort xyz descending")]}
            status, result = call("POST", path, body)
            self.assertEqual(status, 200)
            self.assertIsNone(result["workflow"])
            body["readings"][0]["heading"] = "Sort region descending"
            self.assertEqual(call("POST", path, body)[1]["workflow"]["steps"][0]["columns"], ["region"])

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_stop_preserves_completed_evidence_and_clears_status(self, read, _):
        from unsheet.local_vision import progress

        def stop_scan(*args):
            self.assertEqual(progress("test")["total"], 2)
            self.assertTrue(progress("test", stop=True)["stopping"])
            return frame(1, "Sort Units descending")

        read.side_effect = stop_scan
        result = review({"duration": 5, "id": "test"}, self.tables,
                        [{"time": i, "image": "/9j//9k="} for i in (1, 2)])
        self.assertEqual(len(result["readings"]), 1)
        self.assertTrue(result["partial"])
        self.assertEqual(progress("test"), {"active": False})

    def test_formula_example_through_recording_and_verified_run(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            code, example = call("POST", "/api/recordings/example?example=formula")
            self.assertEqual(code, 201)
            self.assertEqual(call("POST", "/api/recordings/example?example=other")[0], 422)
            sales = call("POST", "/api/recordings/example")[1]
            self.assertNotEqual(example["source"]["id"], sales["source"]["id"])
            base = "/api/recordings/" + example["recording"]["id"]
            self.assertEqual(call("GET", base + "/progress")[1], {"active": False})
            self.assertEqual(call("GET", base + "/media", headers={"Range": "bytes=4-7"}), (206, b"ftyp"))
            inputs = {"input": example["source"]["id"]}
            steps = [frame(0.5, "Filter rows", "Column: Status\nOperator: equals\nValue: Open"),
                     frame(2, "Calculated column", "New column: Total\nFormula: =B2*C2"),
                     frame(4, "Group by", "Group by: Region\nColumn: Total\nFunction: Sum"),
                     frame(6, "Sort range", "Column: sum_Total\nOrder: Descending")]
            _, draft = call("POST", base + "/propose", {"inputs": inputs, "readings": steps})
            code, result = call("POST", "/api/runs", {"inputs": inputs, "workflow": draft["workflow"],
                                                       "expected_id": example["expected"]["id"]})
            self.assertEqual(code, 201, result)
            self.assertTrue(result["validation"]["matched"])

    def test_reference_preflight_and_correction(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, sample = call("POST", "/api/recordings/example?example=complex")
            path = "/api/recordings/" + sample["recording"]["id"] + "/propose"
            body = {"inputs":{"input":sample["source"]["id"]}, "expected_id":sample["expected"]["id"],
                    "readings":[frame(1,"Sort Region ascending")]}
            code, result = call("POST",path,body)
            self.assertEqual(code,200)
            self.assertFalse(result["reference_check"]["matched"])
            self.assertIn("Total",result["reference_check"]["message"])
            body["expected_id"] = sample["source"]["id"]
            result = call("POST",path,body)[1]
            self.assertIn("Data row 1",result["reference_check"]["message"])
            self.assertNotIn("West",result["reference_check"]["message"])
            body["ordered"] = False
            self.assertTrue(call("POST",path,body)[1]["reference_check"]["matched"])
            body["expected_id"] = 42
            self.assertEqual(call("POST",path,body)[0],422)
