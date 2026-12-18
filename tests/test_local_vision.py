import unittest
from unittest.mock import patch

from unsheet.local_vision import review
from unsheet.providers import ProviderError


def evidence(heading="", subtitle="", controls=""):
    return {"heading": heading, "subtitle": subtitle, "controls": controls}


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.tables = {"input": {"columns": ["region", "revenue", "status"], "rows": []}}
        self.frames = [{"time": 1, "image": "/9j//9k="}, {"time": 2, "image": "/9j//9k="}]

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_duplicate_consecutive_frames_extend_the_observed_interval(self, read, available):
        read.return_value = evidence("Total revenue by region")
        result = review({"duration": 3}, self.tables, self.frames)
        self.assertEqual(len(result["observations"]), 1)
        self.assertEqual(result["observations"][0]["timestamp_end"], 2)
        self.assertEqual(result["workflow"]["steps"][0]["operation"], "group_by")

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_controls_without_action_caption_propose_filter_and_sort(self, read, available):
        read.side_effect = [
            evidence("Accounts receivable", controls="Action: Filter rows\nColumn: Status\n"
                     "Operator: equals\nValue: Open"),
            evidence("Sort range", subtitle="Column: Revenue\nOrder: Descending"),
        ]
        result = review({"duration": 3}, self.tables, self.frames)
        filter_step, sort_step = result["workflow"]["steps"]
        self.assertEqual((filter_step["operation"], filter_step["column"], filter_step["value"]),
                         ("filter", "status", "Open"))
        self.assertEqual((sort_step["operation"], sort_step["columns"], sort_step["descending"]),
                         ("sort", ["revenue"], True))
        self.assertTrue(all(item["requires_confirmation"] for item in result["observations"]))

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_conflicting_control_and_caption_require_review(self, read, available):
        read.side_effect = [
            evidence("Sort revenue ascending", controls="Action: Sort\nColumn: Revenue\nOrder: Descending"),
            evidence("Remove duplicate transactions"),
        ]
        result = review({"duration": 3}, self.tables, self.frames)
        self.assertIsNone(result["workflow"])
        self.assertIn("different steps", result["ambiguities"][0])
        self.assertIn("key", result["ambiguities"][1])

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_unknown_columns_and_unreadable_frames_preserve_uncertainty(self, read, available):
        read.side_effect = [evidence("Total sales by city"), {"heading": ["unexpected"]}]
        result = review({"duration": 3}, self.tables, self.frames)
        self.assertIsNone(result["workflow"])
        self.assertEqual(len(result["ambiguities"]), 2)

    def test_bad_timestamps_and_jpeg_encoding(self):
        with self.assertRaisesRegex(ProviderError, "timestamp"):
            review({"duration": 1}, self.tables, self.frames)
        with self.assertRaisesRegex(ProviderError, "encoding"):
            review({"duration": 3}, self.tables, [{"time": 1, "image": "invalid base64!"}])
