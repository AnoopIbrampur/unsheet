"""Integration tests for opt-in fresh-file schedules."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_intake import workbook
from unsheet.schedules import Scheduler
from unsheet.store import Store


class InboxTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(directory.name)
        self.scheduler = Scheduler(self.store)
        saved = self.store.save_workflow({
            "name": "Trim regions", "inputs": [{"id": "sales", "required_columns": ["region"]}],
            "steps": [{"operation": "trim", "columns": ["region"]}],
        })
        source = self.store.add_file("sales.xlsx", {"columns": ["region"], "rows": [[" West "]]},
                                     {"sheet": "West"})
        self.spec = {"inputs": {"sales": source["id"]}, "workflow_id": saved["id"], "version": 1,
                     "interval_minutes": 10, "watch_role": "sales"}
        item = self.scheduler.create(self.spec)
        self.key = item["id"]
        self.folder = Path(item["watch_directory"])

    def tick(self):
        with self.store.connect() as db:
            db.execute("UPDATE schedules SET next_run_at='2000-01-01T00:00:00+00:00' WHERE id=?", (self.key,))
        Scheduler(self.store).tick()
        return self.scheduler.list()[0]

    def export(self, name, data, timestamp):
        path = self.folder / name
        path.write_bytes(data)
        os.utime(path, (timestamp, timestamp))
        return path

    def test_automatic_changed_only_and_manual_replay(self):
        self.assertIn("Waiting", self.tick()["watch_note"])
        self.assertFalse(self.store.runs())
        self.export("one.csv", b"region\n East \n", 1)
        path = self.export("two.csv", b"region\n North \n", 2)
        item = self.tick()
        result = self.store.run(item["last_run_id"])
        self.assertEqual(result["output"]["rows"], [["North"]])
        self.assertEqual(result["inbox"]["name"], "two.csv")
        self.assertEqual(len(self.store.files()), 1)
        self.assertIn("No change", self.tick()["watch_note"])
        self.assertEqual(len(self.store.runs()), 1)
        self.scheduler.run(self.key)
        self.assertEqual(len(self.store.runs()), 2)
        self.export("one.csv", b"region\n East \n", 3)
        self.export("two.csv", path.read_bytes(), 4)
        self.assertIn("No change", self.tick()["watch_note"])
        path.unlink()
        self.assertIn("newer", self.tick()["watch_note"])
        self.export("one.csv", b"region\n South \n", 5)
        self.assertEqual(self.store.run(self.tick()["last_run_id"])["output"]["rows"], [["South"]])

    def test_unstable_file_is_deferred(self):
        with patch("unsheet.inbox.time.time_ns", return_value=6_000_000_000):
            self.export("new.csv", b"region\n East \n", 5)
            self.assertIn("just changed", self.tick()["watch_note"])
        self.assertFalse(self.store.runs())
        self.assertEqual(self.tick()["last_status"], "completed")

    def test_schema_changes_pause_until_repaired(self):
        for csv, error in [(b"other\n12", "columns changed"), (b"region\n15", "changed from"),
                           (b"region\n", "no data rows")]:
            self.export("new.csv", csv, 3)
            failed = self.tick()
            self.assertFalse(failed["enabled"])
            self.assertIn(error, failed["last_error"])
            self.scheduler.enable(self.key, True)
        self.export("new.csv", b"region\n East ", 4)
        item = self.tick()
        self.assertEqual(item["last_status"], "completed")
        self.assertIsNone(item["last_error"])

    def test_pinned_worksheet(self):
        row = '<row><c r="A1" t="inlineStr"><is><t>region</t></is></c></row>'
        data = row + '<row><c r="A2" t="inlineStr"><is><t> North </t></is></c></row>'
        self.export("new.xlsx", workbook(row, data), 5)
        report = self.store.run(self.tick()["last_run_id"])
        self.assertEqual(report["output"]["rows"], [["North"]])

    def test_no_arbitrary_paths_links_or_device_files(self):
        outside = self.store.path.parent / "outside.csv"
        outside.write_bytes(b"region\n East ")
        (self.folder / "link.csv").symlink_to(outside)
        os.link(outside, self.folder / "hard.csv")
        os.mkfifo(self.folder / "pipe.csv")
        (self.folder / "~$tmp.csv").write_bytes(b"region\n unsafe ")
        self.assertIn("Waiting", self.tick()["watch_note"])
        self.folder.rename(self.folder.with_name("old"))
        self.folder.symlink_to(outside.parent, target_is_directory=True)
        self.assertFalse(self.tick()["enabled"])

    def test_reject_bad_role_and_disabled_inbox(self):
        for role in ["../outside", [], 32, "other"]:
            with self.assertRaises(ValueError):
                self.scheduler.create(self.spec | {"watch_role": role})
        with patch.dict(os.environ, {"UNSHEET_DISABLE_INBOX": "1"}):
            with self.assertRaisesRegex(ValueError, "disabled"):
                self.scheduler.create(self.spec)
            self.assertIn("disabled", self.tick()["last_error"])

    def test_delete_keeps_user_files(self):
        path = self.export("new.csv", b"region\n East ", 2)
        self.scheduler.delete(self.key)
        self.assertTrue(path.exists())
