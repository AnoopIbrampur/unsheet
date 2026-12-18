import unittest
from unittest.mock import patch

from unsheet.local_vision import review
from unsheet.providers import ProviderError


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.tables = {"input": {"columns": ["region", "revenue"], "rows": []}}
        self.frames = [{"time": 1, "image": "/9j//9k="}, {"time": 2, "image": "/9j//9k="}]

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_duplicate_consecutive_frames(self, read, available):
        read.return_value = {"heading": "Total revenue by region", "subtitle": ""}
        result = review({"duration": 3}, self.tables, self.frames)
        self.assertEqual(len(result["observations"]), 1)
        self.assertEqual(result["workflow"]["steps"][0]["operation"], "group_by")

    @patch("unsheet.local_vision.available", return_value=True)
    @patch("unsheet.local_vision.read_frame")
    def test_unknown_columns_require_review(self, read, available):
        read.return_value = {"heading": "Total sales by city", "subtitle": ""}
        result = review({"duration": 3}, self.tables, self.frames)
        self.assertIsNone(result["workflow"])
        self.assertTrue(result["ambiguities"])

    def test_bad_timestamps(self):
        with self.assertRaises(ProviderError):
            review({"duration": 1}, self.tables, self.frames)
