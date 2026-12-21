"""Opt-in, single-host pilot service with mutually authenticated TLS."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import ssl
from threading import BoundedSemaphore, Event, Thread
from time import monotonic

from .providers import LocalDemoWorkflowProvider
from .schedules import Scheduler
from .server import Handler, RequestError
from .store import Store

LOG = logging.getLogger("unsheet.beta")


def identities(path):
    """One lowercase workspace name per pinned leaf certificate, no aliases."""
    def unique(entries):
        result = dict(entries)
        if len(entries) != len(result):
            raise ValueError("Duplicate certificate entry.")
        return result

    mapping = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(mapping, dict) or not 1 <= len(mapping) <= 20:
        raise ValueError("Configure 1–20 pilot workspaces.")
    for fingerprint, name in mapping.items():
        if (not re.fullmatch("[a-f0-9]{64}", fingerprint) or not isinstance(name, str)
                or not re.fullmatch("[a-z][a-z0-9_-]{0,39}", name)):
            raise ValueError("Expected a SHA-256 fingerprint and lowercase workspace name.")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each participant needs a separate workspace.")
    return mapping


def expire(store, days):
    """Opt-in logical expiration of runs and recordings. Keep inputs and recipes."""
    if type(days) is not int or not 1 <= days <= 3650:
        raise ValueError("Retention must be 1–3650 days.")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="milliseconds")
    with store.connect() as db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""UPDATE schedules SET last_run_id=NULL, last_error=NULL, last_status=NULL
                      WHERE last_run_id IN (SELECT id FROM runs WHERE created_at < ?)""", (cutoff,))
        runs = db.execute("DELETE FROM runs WHERE created_at < ?", (cutoff,)).rowcount
        videos = db.execute("DELETE FROM recordings WHERE json_extract(metadata, '$.created_at') < ?",
                            (cutoff,)).rowcount
        return runs, videos


class BetaHandler(Handler):
    def __init__(self, request, address, server):
        self.started = monotonic()
        pin = hashlib.sha256(request.getpeercert(binary_form=True)).hexdigest()
        self.workspace = server.workspaces.get(pin)
        super().__init__(request, address, server, store=self.workspace.store if self.workspace else None,
                         provider=LocalDemoWorkflowProvider())

    @property
    def scheduler(self):
        return self.workspace

    def _check_origin(self):
        if self.workspace is None:
            raise RequestError("Access denied.", 403)
        if self.headers.get_all("Host") != [self.server.authority]:
            raise RequestError("Invalid host.", 403)
        origins = self.headers.get_all("Origin", [])
        if origins or self.command != "GET":
            if origins != ["https://" + self.server.authority]:
                raise RequestError("Use the configured HTTPS origin.", 403)
        if self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
            raise RequestError("Use a direct workspace link.", 403)

    def _route(self, path, query):
        if path == "/health" and self.command == "GET":
            try:
                with self.store.connect() as db:
                    db.execute("SELECT id FROM workflows LIMIT 1").fetchone()
                ready = self.scheduler.worker.is_alive() and self.server.maintenance_ok
            except sqlite3.Error:
                ready = False
            return self._json({"status": "ok" if ready else "degraded", "provider": self.provider.name,
                               "inbox_available": False, "pilot": True,
                               "retention_days": self.server.retention_days}, 200 if ready else 503)
        if path == "/api/recordings/local":
            return self._json({"available": False})
        if path.startswith("/api/recordings/") and path.endswith(("/local", "/progress")):
            raise RequestError("Private beta recordings support manual review only.", 403)
        super()._route(path, query)

    def _json(self, result, status=200):
        if status == 403 and self.command in ("POST", "PATCH", "DELETE"):
            # An early TLS close with unread request bytes can reset the connection
            # before the client gets its rejection. Drain only a small, bounded body.
            length = self.headers.get("Content-Length", "")
            if re.fullmatch(r"[0-9]{1,5}", length) and 0 < int(length) <= 16384:
                self.connection.settimeout(0.25)
                try:
                    self.rfile.read(int(length))
                except OSError:
                    pass
                finally:
                    self.connection.settimeout(self.timeout)
        if isinstance(result, dict) and result.get("status") == "manual_review":
            result = result | {"message": "Recording saved to your private pilot workspace. "
                               "Use the player to review and describe your steps."}
        super()._json(result, status)

    def log_message(self, *args):
        pass

    def log_request(self, code="-", size="-"):
        # Never include query strings, filenames, request text or user identifiers.
        status = int(code)
        LOG.log(logging.ERROR if status >= 500 else logging.INFO,
                "event=response status=%d elapsed_ms=%d", status, (monotonic() - self.started) * 1000)


class BetaServer(ThreadingHTTPServer):
    # Browser module imports can arrive in a burst larger than the default queue.
    request_queue_size = 64

    daemon_threads = False

    def __init__(self, address, config, directory, days=None):
        if days is not None and (type(days) is not int or not 1 <= days <= 3650):
            raise ValueError("Retention must be 1–3650 days.")
        self.retention_days = days
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.tls.verify_mode = ssl.CERT_REQUIRED
        self.tls.load_verify_locations(cafile=str(config / "clients-ca.pem"))
        self.tls.load_cert_chain(config / "server.pem", config / "server.key")
        self.workspaces = {}
        for pin, name in identities(config / "clients.json").items():
            folder = directory / name
            if folder.is_symlink() or (folder / "unsheet.sqlite3").is_symlink():
                raise ValueError("Workspace links are not supported.")
            self.workspaces[pin] = Scheduler(Store(folder))
        self.slots = BoundedSemaphore(12)
        self.stop = Event()
        self.maintenance_ok = True
        self.cleaner = Thread(target=self._cleanup, args=(days,), daemon=True)
        super().__init__(address, BetaHandler)
        self.authority = f"localhost:{self.server_port}"
        for scheduler in self.workspaces.values():
            scheduler.worker.start()
        if days is not None:
            self.cleaner.start()

    def _cleanup(self, days):
        while not self.stop.is_set():
            ok = True
            for scheduler in self.workspaces.values():
                try:
                    runs, videos = expire(scheduler.store, days)
                    if runs or videos:
                        LOG.info("event=expiration runs=%d recordings=%d", runs, videos)
                except Exception:
                    LOG.error("event=expiration_failed")
                    ok = False
            self.maintenance_ok = ok
            self.stop.wait(3600)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            request.settimeout(8)
            with self.tls.wrap_socket(request, server_side=True) as secure:
                self.finish_request(secure, address)
        except OSError:
            LOG.info("event=connection_closed")
        except Exception:
            self.handle_error(request, address)
        finally:
            request.close()
            self.slots.release()

    def handle_error(self, request, address):
        LOG.error("event=request_error")

    def server_close(self):
        self.stop.set()
        for scheduler in self.workspaces.values():
            scheduler.stop.set()
        super().server_close()
        for worker in [self.cleaner, *(item.worker for item in self.workspaces.values())]:
            if worker.is_alive():
                worker.join()


class SafeEvents(logging.Filter):
    def filter(self, record):
        if record.name != LOG.name:
            record.msg, record.args = "event=application_error", ()
            record.exc_info = record.exc_text = None
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, default=9443)
    parser.add_argument("--retention-days", type=int, help="Opt in to expiring old runs and recordings")
    parser.add_argument("--container", action="store_true", help="Only with loopback-only port publishing")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["UNSHEET_DISABLE_INBOX"] = "1"
    handler = logging.StreamHandler()
    handler.addFilter(SafeEvents())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[handler])
    host = "0.0.0.0" if args.container else "127.0.0.1"
    with BetaServer((host, args.port), args.config, args.data_dir, args.retention_days) as server:
        LOG.info("event=start origin=https://%s", server.authority)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
