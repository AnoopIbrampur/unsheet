"""Durable local schedules with atomic claims and pinned workflow versions."""

from datetime import datetime, timedelta
import json
import logging
import math
from threading import Event, Thread

from . import inbox
from .execution import evaluate
from .store import encode, identifier, now

LOGGER = logging.getLogger("unsheet.schedules")


def _after(stamp, minutes):
    return (datetime.fromisoformat(stamp) + timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


def _public(store, row):
    result = dict(row)
    result.update(json.loads(result.pop("config")))
    if "watch_role" in result:
        result["watch_directory"] = str(inbox.directory(store, row["id"]))
        result.pop("watch_digest", None)
        result.pop("watch_mtime_ns", None)
    result["enabled"] = bool(result["enabled"])
    result["running"] = bool(result.pop("claim")) and result["lease_end"] > now()
    result.pop("lease_end")
    return result


def _fetch(db, key):
    row = db.execute("SELECT * FROM schedules WHERE id=?", (key,)).fetchone()
    if row is None:
        raise KeyError("Schedule no longer exists.")
    return row


def _options(body):
    config = {key: body[key] for key in ("inputs", "expected_id", "keys", "ordered", "tolerance") if key in body}
    tolerance = config.get("tolerance", 0)
    if type(tolerance) not in (int, float) or not 0 <= tolerance <= 1e308 or not math.isfinite(tolerance):
        raise ValueError("Choose a finite, nonnegative comparison tolerance.")
    if type(config.get("ordered", True)) is not bool:
        raise ValueError("Row order must be true or false.")
    keys = config.get("keys", [])
    if (not isinstance(keys, list) or not all(isinstance(key, str) and key.strip() for key in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("Comparison keys must be distinct column names.")
    return config


class Scheduler:
    def __init__(self, store):
        self.store = store
        self.stop = Event()
        self.worker = Thread(target=self._loop, name="unsheet-schedules", daemon=True)

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception:
                LOGGER.exception("Scheduled run interrupted")
            self.stop.wait(5)

    def list(self):
        with self.store.connect() as db:
            return [_public(self.store, row) for row in db.execute("SELECT * FROM schedules ORDER BY created_at DESC, rowid DESC")]

    def create(self, body):
        minutes = body.get("interval_minutes")
        if type(minutes) is not int or not 1 <= minutes <= 525600:
            raise ValueError("Choose an interval of 1 to 525,600 whole minutes.")
        workflow_id, version = body.get("workflow_id"), body.get("version")
        if not isinstance(workflow_id, str) or type(version) is not int or not 1 <= version <= 2**31:
            raise ValueError("Select a saved workflow version.")
        config = _options(body)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT definition FROM versions WHERE workflow_id=? AND version=?",
                             (workflow_id, version)).fetchone()
            if row is None:
                raise KeyError("Saved workflow version was not found.")
            workflow = json.loads(row["definition"])
            bindings = config["inputs"]
            if set(bindings) != {entry["id"] for entry in workflow["inputs"]}:
                raise ValueError("Select one file for every required input.")
            files = list(bindings.values())
            if config.get("expected_id") is not None:
                files.append(config["expected_id"])
            for file_id in files:
                if not isinstance(file_id, str) or not db.execute("SELECT 1 FROM files WHERE id=?", (file_id,)).fetchone():
                    raise ValueError("Select existing files for this schedule.")
            key, stamp = identifier(), now()
            if "watch_role" in body:
                role = body["watch_role"]
                if not isinstance(role, str) or role not in bindings:
                    raise ValueError("Choose a workflow input for the inbox.")
                metadata = db.execute("SELECT metadata FROM files WHERE id=?", (bindings[role],)).fetchone()
                config.update(watch_role=role, watch_sheet=json.loads(metadata["metadata"]).get("sheet"),
                              watch_note="Waiting for a CSV or XLSX file.")
                inbox.provision(self.store, key)
            db.execute("""INSERT INTO schedules
                (id, workflow_id, version, name, config, interval_minutes, enabled, created_at, next_run_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                       (key, workflow_id, version, workflow["name"], encode(config), minutes, stamp, _after(stamp, minutes)))
            return _public(self.store, _fetch(db, key))

    def enable(self, key, enabled):
        if type(enabled) is not bool:
            raise ValueError("Set enabled to true or false.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = _fetch(db, key)
            if bool(row["enabled"]) != enabled:
                db.execute("""UPDATE schedules SET enabled=?, next_run_at=?, claim=NULL, lease_end=NULL
                              WHERE id=?""", (enabled, _after(now(), row["interval_minutes"]), key))
            return _public(self.store, _fetch(db, key))

    def delete(self, key):
        with self.store.connect() as db:
            if not db.execute("DELETE FROM schedules WHERE id=?", (key,)).rowcount:
                raise KeyError("Schedule no longer exists.")

    def tick(self):
        stamp = now()
        with self.store.connect() as db:
            keys = db.execute("""SELECT id FROM schedules WHERE enabled=1 AND next_run_at<=?
                               AND (claim IS NULL OR lease_end<=?) ORDER BY next_run_at LIMIT 10""",
                              (stamp, stamp)).fetchall()
        for row in keys:
            if self.stop.is_set():
                break
            try:
                self.run(row["id"], automatic=True)
            except KeyError:
                continue  # Deleted after the due list was read.

    def run(self, key, automatic=False):
        token = identifier()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = _fetch(db, key)
            stamp = now()
            if automatic and (not row["enabled"] or row["next_run_at"] > stamp):
                return None
            if row["claim"] and row["lease_end"] > stamp:
                if automatic:
                    return None
                raise ValueError("This schedule is already running.")
            db.execute("UPDATE schedules SET claim=?, lease_end=? WHERE id=?", (token, _after(stamp, 15), key))
            saved = db.execute("SELECT definition FROM versions WHERE workflow_id=? AND version=?",
                               (row["workflow_id"], row["version"])).fetchone()
            workflow = json.loads(saved["definition"])
        config = json.loads(row["config"])
        source = self.store
        status = None
        try:
            if "watch_role" in config:
                source, config["watch_note"] = inbox.refresh(self.store, key, config, automatic)
            if source is not None:
                status, count, details = evaluate(source, workflow, config)
        except Exception as exc:
            if isinstance(exc, (KeyError, ValueError)):
                message = str(exc.args[0])
            else:
                LOGGER.exception("Scheduled evaluation failed")
                message = "An unexpected error interrupted the run."
            status, count = "failed", 0
            details = {"workflow": workflow, "error": message, "output": None, "validation": None,
                       "input_preview": None, "steps": [], "warnings": []}
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = _fetch(db, key)
            if current["claim"] != token:
                return _public(self.store, current)
            # The run and the next deadline commit together. Expired workers cannot publish stale results.
            deadline = _after(now(), row["interval_minutes"]) if automatic else row["next_run_at"]
            if "watch_role" in config:
                if status == "failed":
                    # A failed file must be eligible for another attempt after resume.
                    config = json.loads(row["config"])
                    config["watch_note"] = "Last check failed. Fix the file and resume."
                elif status is not None:
                    details["inbox"] = {"role": config["watch_role"], "name": config["watch_file"],
                                        "sha256": config["watch_digest"]}
                config["watch_checked_at"] = now()
                db.execute("UPDATE schedules SET config=? WHERE id=?", (encode(config), key))
            if status is None:
                db.execute("UPDATE schedules SET claim=NULL, lease_end=NULL, next_run_at=? WHERE id=?",
                           (deadline, key))
                return _public(self.store, _fetch(db, key))
            details.update(schedule_id=key, workflow_version=row["version"])
            run = self.store.insert_run(db, workflow, row["workflow_id"], status, count, details)
            db.execute("""UPDATE schedules SET claim=NULL, lease_end=NULL, last_run_id=?, last_status=?,
                          last_error=?, enabled=?, next_run_at=? WHERE id=?""",
                       (run["id"], status, details.get("error"), bool(row["enabled"]) and status != "failed",
                        deadline, key))
            return _public(self.store, _fetch(db, key))
