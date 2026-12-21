"""SQLite persistence for uploaded tables, workflows, versions, and run artifacts."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def identifier():
    return uuid4().hex


class Store:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "unsheet.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                    metadata TEXT NOT NULL, data TEXT NOT NULL, source BLOB,
                    demo_key TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, definition TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS versions (
                    workflow_id TEXT NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
                    version INTEGER NOT NULL, created_at TEXT NOT NULL, definition TEXT NOT NULL,
                    PRIMARY KEY (workflow_id, version)
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, workflow_id TEXT REFERENCES workflows(id) ON DELETE SET NULL,
                    name TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    rows_processed INTEGER NOT NULL, details TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, version INTEGER NOT NULL,
                    name TEXT NOT NULL, config TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                    enabled INTEGER NOT NULL, created_at TEXT NOT NULL, next_run_at TEXT NOT NULL,
                    last_run_id TEXT, last_status TEXT, last_error TEXT,
                    claim TEXT, lease_end TEXT,
                    FOREIGN KEY (workflow_id, version) REFERENCES versions(workflow_id, version) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS due ON schedules(enabled, next_run_at);
                CREATE TABLE IF NOT EXISTS recordings (
                    id TEXT PRIMARY KEY, metadata TEXT NOT NULL, source BLOB NOT NULL
                );
            """)
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _insert_file(self, db, name, table, metadata, source=None, demo_key=None):
        file_id = identifier()
        db.execute(
            "INSERT OR IGNORE INTO files VALUES (?, ?, ?, ?, ?, ?, ?)",
            (file_id, name, now(), encode(metadata), encode(table), source, demo_key),
        )
        if demo_key:
            row = db.execute("SELECT * FROM files WHERE demo_key=?", (demo_key,)).fetchone()
        else:
            row = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
        return self._file_descriptor(row)

    def add_file(self, name, table, metadata, source=None, demo_key=None):
        with self.connect() as db:
            return self._insert_file(db, name, table, metadata, source, demo_key)

    def add_demo_files(self, entries):
        with self.connect() as db:
            return [
                self._insert_file(db, name, table, metadata, demo_key=key)
                for name, table, metadata, key in entries
            ]

    @staticmethod
    def _file_descriptor(row):
        return {
            "id": row["id"], "name": row["name"], "created_at": row["created_at"],
            **json.loads(row["metadata"]),
        }

    def files(self):
        with self.connect() as db:
            rows = db.execute("SELECT id, name, created_at, metadata FROM files ORDER BY created_at DESC")
            return [self._file_descriptor(row) for row in rows]

    def file(self, file_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
            if row is None:
                raise KeyError("File no longer exists.")
            return self._file_descriptor(row), json.loads(row["data"]), row["source"]

    def tables(self, bindings):
        with self.connect() as db:
            db.execute("BEGIN")
            tables = {}
            for role, file_id in bindings.items():
                row = db.execute("SELECT data FROM files WHERE id=?", (file_id,)).fetchone()
                if row is None:
                    raise KeyError(f"Select an existing file for input '{role}'.")
                tables[role] = json.loads(row["data"])
            return tables

    def delete_file(self, file_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM files WHERE id=?", (file_id,)).rowcount:
                raise KeyError("File no longer exists.")

    @staticmethod
    def _workflow(row):
        result = dict(row)
        result["workflow"] = json.loads(result.pop("definition"))
        return result

    def save_workflow(self, workflow, workflow_id=None):
        name = workflow["name"]
        definition = encode(workflow)
        stamp = now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if workflow_id is None:
                workflow_id = identifier()
                version = 1
                db.execute(
                    "INSERT INTO workflows VALUES (?, ?, ?, ?, ?, ?)",
                    (workflow_id, name, version, stamp, stamp, definition),
                )
            else:
                previous = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
                if previous is None:
                    raise KeyError("Workflow no longer exists.")
                if json.loads(previous["definition"]) == workflow:
                    return self._workflow(previous)
                version = previous["version"] + 1
                db.execute(
                    "UPDATE workflows SET name=?, version=?, updated_at=?, definition=? WHERE id=?",
                    (name, version, stamp, definition, workflow_id),
                )
            db.execute("INSERT INTO versions VALUES (?, ?, ?, ?)", (workflow_id, version, stamp, definition))
            row = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
            return self._workflow(row)

    def workflow(self, workflow_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
            if row is None:
                raise KeyError("Workflow no longer exists.")
            return self._workflow(row)

    def workflows(self):
        with self.connect() as db:
            return [
                self._workflow(row)
                for row in db.execute("SELECT * FROM workflows ORDER BY updated_at DESC, id")
            ]

    def versions(self, workflow_id):
        self.workflow(workflow_id)
        with self.connect() as db:
            return [
                self._workflow(row)
                for row in db.execute(
                    "SELECT * FROM versions WHERE workflow_id=? ORDER BY version DESC", (workflow_id,)
                )
            ]

    def delete_workflow(self, workflow_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM workflows WHERE id=?", (workflow_id,)).rowcount:
                raise KeyError("Workflow no longer exists.")

    def add_run(self, workflow, workflow_id, status, rows_processed, details):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return self.insert_run(db, workflow, workflow_id, status, rows_processed, details)

    @staticmethod
    def insert_run(db, workflow, workflow_id, status, rows_processed, details):
        run_id = identifier()
        name = workflow["name"]
        stamp = now()
        if workflow_id and db.execute("SELECT 1 FROM workflows WHERE id=?", (workflow_id,)).fetchone() is None:
            workflow_id = None
        db.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, workflow_id, name, status, stamp, rows_processed, encode(details)),
        )
        return {
            "id": run_id, "workflow_id": workflow_id, "name": name,
            "status": status, "created_at": stamp, "rows_processed": rows_processed, **details,
        }

    def runs(self, limit=250):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id, workflow_id, name, status, created_at, rows_processed "
                "FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
            )]

    def run(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError("Run no longer exists.")
            result = dict(row)
            result.update(json.loads(result.pop("details")))
            return result

    def dashboard(self):
        with self.connect() as db:
            counts = dict(db.execute("""
                SELECT COUNT(*) AS run_count,
                       COALESCE(SUM(rows_processed), 0) AS rows_processed,
                       COUNT(CASE WHEN status IN ('completed', 'verified', 'warnings') THEN 1 END) AS successful_runs
                  FROM runs
            """).fetchone())
        workflows = self.workflows()
        return counts | {"workflow_count": len(workflows), "workflows": workflows[:5], "runs": self.runs(8)}

    def add_recording(self, metadata, source):
        recording = {"id": identifier(), "created_at": now(), **metadata}
        with self.connect() as db:
            db.execute("INSERT INTO recordings VALUES (?, ?, ?)", (recording["id"], encode(recording), source))
        return recording

    def recording(self, recording_id, *, include_source=True):
        with self.connect() as db:
            query = ("SELECT metadata, source FROM recordings WHERE id=?" if include_source else
                     "SELECT metadata, NULL AS source FROM recordings WHERE id=?")
            row = db.execute(query, (recording_id,)).fetchone()
            if row is None:
                raise KeyError("Recording no longer exists.")
            return json.loads(row["metadata"]), row["source"]

    def delete_recording(self, recording_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM recordings WHERE id=?", (recording_id,)).rowcount:
                raise KeyError("Recording no longer exists.")
