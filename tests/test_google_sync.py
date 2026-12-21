"""Offline contracts for Google downloads and local inbox publishing."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_intake import workbook
from unsheet import google_sync, intake
from unsheet.schedules import Scheduler
from unsheet.store import Store


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Store(temp)
        saved = self.store.save_workflow({
            "name": "Regions", "inputs": [{"id": "sales", "required_columns": ["region"]}],
            "steps": [{"operation": "trim", "columns": ["region"]}],
        })
        source = self.store.add_file("sales.xlsx", {"columns": ["region"], "rows": [[" West "]]},
                                     {"sheet": "West"})
        self.scheduler = Scheduler(self.store)
        self.spec = {"inputs": {"sales": source["id"]}, "workflow_id": saved["id"], "version": 1,
                     "interval_minutes": 10}
        item = self.scheduler.create(self.spec | {"watch_role": "sales"})
        self.key = item["id"]
        self.folder = Path(item["watch_directory"])
        self.enterContext(patch.dict(os.environ, {"UNSHEET_GOOGLE_ACCESS_TOKEN": "fake-test"}))
        self.http = self.enterContext(patch("unsheet.google_sync.http.client.HTTPSConnection"))
        self.response = self.http.return_value.getresponse.return_value
        self.response.status = 200
        self.response.length = None
        self.response.read.return_value = b"region\n North \n"

    def sync(self, kind="csv", tab=None):
        return google_sync.sync(self.store, self.key, "abc_123", kind, tab)

    def test_drive_download_checked_and_executed(self):
        self.assertTrue(self.sync())
        self.http.assert_called_once_with("www.googleapis.com", timeout=30)
        self.http.return_value.request.assert_called_once_with(
            "GET", "/drive/v3/files/abc_123?alt=media&supportsAllDrives=true",
            headers={"Authorization": "Bearer fake-test"})
        self.response.read.assert_called_once_with(intake.MAX_UPLOAD + 1)
        file, = self.folder.iterdir()
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        stamp = file.stat().st_mtime_ns
        self.assertFalse(self.sync())
        self.assertEqual(file.stat().st_mtime_ns, stamp)
        result = self.store.run(self.scheduler.run(self.key)["last_run_id"])
        self.assertEqual(result["output"]["rows"], [["North"]])

    def test_xlsx_uses_selected_worksheet(self):
        row = '<row><c r="A1" t="inlineStr"><is><t>region</t></is></c></row>'
        data = row + '<row><c r="A2" t="inlineStr"><is><t> Downtown </t></is></c></row>'
        self.response.read.return_value = workbook(row, data)
        self.assertTrue(self.sync("xlsx"))
        result = self.store.run(self.scheduler.run(self.key)["last_run_id"])
        self.assertEqual(result["output"]["rows"], [["Downtown"]])

    def test_sheet_escaping_and_padding(self):
        self.response.read.return_value = json.dumps({"values": [["region"], [" East, central "]]}).encode()
        self.assertTrue(self.sync("sheets", "Owner's sheet"))
        self.http.assert_called_once_with("sheets.googleapis.com", timeout=30)
        self.assertIn("/abc_123/values/%27Owner%27%27s%20sheet%27?", self.http.return_value.request.call_args.args[1])
        result = self.store.run(self.scheduler.run(self.key)["last_run_id"])
        self.assertEqual(result["output"]["rows"], [["East, central"]])
        csv = google_sync._sheet_csv(b'{"values":[["name","price"],["a",12],["b"]]}')
        self.assertEqual(intake.parse(csv, "test.csv")["rows"], [["a", 12], ["b", None]])

    def test_no_network_for_bad_source_configuration(self):
        fixed = self.scheduler.create(self.spec)
        for key, file_id, kind, sheet in [(fixed["id"], "abc", "csv", None),
                                          (self.key, "abc", "sheets", None),
                                          (self.key, "../abc?a", "csv", None),
                                          (self.key, "abc", "xlsx", "unbound")]:
            with self.assertRaises(ValueError):
                google_sync.sync(self.store, key, file_id, kind, sheet)
        with patch.dict(os.environ, {"UNSHEET_GOOGLE_ACCESS_TOKEN": ""}):
            with self.assertRaises(ValueError):
                self.sync()
        self.http.assert_not_called()

    def test_errors_never_publish(self):
        for status in (302, 401, 403, 429, 500):
            self.response.status = status
            with self.assertRaisesRegex(ValueError, f"HTTP {status}"):
                self.sync()
        self.response.read.assert_not_called()
        self.response.status = 200
        self.response.length = 1024
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.sync()
        self.response.length = None
        self.response.read.return_value = b"bad_header\nEast"
        with self.assertRaisesRegex(ValueError, "columns changed"):
            self.sync()
        self.assertFalse(list(self.folder.iterdir()))

    def test_interrupted_rename_keeps_previous_snapshot(self):
        self.sync()
        previous, = self.folder.iterdir()
        old = previous.read_bytes()
        self.response.read.return_value = b"region\nSouth"
        with patch("unsheet.google_sync.os.replace", side_effect=OSError("disk error")):
            with self.assertRaises(ValueError):
                self.sync()
        self.assertEqual(list(self.folder.iterdir()), [previous])
        self.assertEqual(previous.read_bytes(), old)
