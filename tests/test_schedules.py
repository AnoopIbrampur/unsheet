from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from test_server import serving
from unsheet.execution import evaluate
from unsheet.schedules import Scheduler
from unsheet.store import Store


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.store = Store(self.directory)
        self.scheduler = Scheduler(self.store)
        self.workflow = {
            "name": "Trim", "inputs": [{"id": "input", "required_columns": ["region"]}],
            "steps": [{"operation": "trim", "columns": ["region"]}],
        }
        self.saved = self.store.save_workflow(self.workflow)
        self.file = self.store.add_file("sales.csv", {"columns": ["region"], "rows": [[" West "]]}, {})
        self.spec = {"inputs": {"input": self.file["id"]}, "workflow_id": self.saved["id"],
                     "version": 1, "interval_minutes": 10}

    def overdue(self, key):
        with self.store.connect() as db:
            db.execute("UPDATE schedules SET next_run_at='2000-01-01T00:00:00+00:00' WHERE id=?", (key,))

    def test_restart_runs_once_with_pinned_version(self):
        key = self.scheduler.create(self.spec)["id"]
        self.store.save_workflow(self.workflow | {"steps": [{"operation": "upper", "columns": ["region"]}]},
                                 self.saved["id"])
        self.overdue(key)
        with serving(self.directory) as call:
            from time import monotonic, sleep
            deadline = monotonic() + 3
            while monotonic() < deadline and not self.store.runs():
                sleep(0.025)
            schedule = call("GET", "/api/schedules")[1][0]
            report = call("GET", "/api/runs/" + schedule["last_run_id"])[1]
            self.assertEqual(report["output"]["rows"], [["West"]])
            self.assertEqual(report["workflow_version"], 1)
            self.assertEqual(report["schedule_id"], key)
            self.scheduler.tick()
            self.assertEqual(len(self.store.runs()), 1)

    def test_lifecycle_via_http(self):
        with serving(self.directory) as call:
            path = "/api/schedules"
            status, item = call("POST", path, self.spec)
            self.assertEqual(status, 201)
            path += "/" + item["id"]
            self.assertFalse(call("PATCH", path, {"enabled": False})[1]["enabled"])
            self.overdue(item["id"])
            self.scheduler.tick()
            self.assertFalse(self.store.runs())
            self.assertEqual(call("POST", path + "/run")[1]["last_status"], "completed")
            self.assertTrue(call("PATCH", path, {"enabled": True})[1]["enabled"])
            self.assertEqual(call("DELETE", path)[0], 204)
            self.assertEqual(call("GET", "/api/schedules")[1], [])
            self.assertEqual(call("POST", path + "/run")[0], 404)

    def test_invalid_parameters(self):
        with serving(self.directory) as call:
            for change in ({"interval_minutes": 0}, {"interval_minutes": True}, {"inputs": {}},
                           {"version": 0}, {"expected_id": 1}, {"ordered": "yes"}, {"tolerance": -1}):
                with self.subTest(change=change):
                    self.assertEqual(call("POST", "/api/schedules", self.spec | change)[0], 422)

    def test_missing_file_pauses_schedule(self):
        key = self.scheduler.create(self.spec)["id"]
        self.store.delete_file(self.file["id"])
        item = self.scheduler.run(key)
        self.assertFalse(item["enabled"])
        self.assertIn("file", item["last_error"])
        self.assertEqual(self.store.run(item["last_run_id"])["status"], "failed")

    def test_two_workers_and_pause_during_evaluation(self):
        key = self.scheduler.create(self.spec)["id"]
        self.overdue(key)
        entered, resume = Event(), Event()

        def blocked(*args):
            entered.set()
            resume.wait(5)
            return evaluate(*args)

        with patch("unsheet.schedules.evaluate", side_effect=blocked):
            worker = Thread(target=self.scheduler.tick)
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                Scheduler(self.store).tick()
                with self.assertRaisesRegex(ValueError, "already running"):
                    self.scheduler.run(key)
                self.scheduler.enable(key, False)
            finally:
                resume.set()
                worker.join()
        self.assertEqual(self.store.runs(), [])
        self.assertFalse(self.scheduler.list()[0]["enabled"])

    def test_expired_claim_recovers(self):
        key = self.scheduler.create(self.spec)["id"]
        self.overdue(key)
        with self.store.connect() as db:
            db.execute("UPDATE schedules SET claim='stale', lease_end=next_run_at WHERE id=?", (key,))
        self.scheduler.tick()
        self.assertEqual(self.scheduler.list()[0]["last_status"], "completed")
