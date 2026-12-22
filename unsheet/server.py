"""Same-origin HTTP service for the local Unsheet workspace."""

import argparse
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import socket
from urllib.parse import parse_qs, unquote, urlsplit

from . import demos, engine, intake, local_vision, mac_vision
from .execution import evaluate, preview, validate_input_size
from .bundle import bundle, report
from .inference import infer_workflow
from .openapi import describe
from .providers import configured_provider
from .recordings import analyze_recording, inspect_recording
from .store import Store, encode
from .schedules import Scheduler

WEB = Path(__file__).resolve().parents[1] / "web"
MAX_JSON = 256 * 1024
MAX_RECORDING = 60 * 1024 * 1024
FILE_ID = re.compile(r"[a-f0-9]{32}")
ROLE = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}")
LOGGER = logging.getLogger("unsheet")


class RequestError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def _filename(value):
    value = re.split(r"[\\/]", str(value))[-1]
    if not value or len(value) > 200 or any(ord(character) < 32 for character in value):
        raise RequestError("Choose a filename of up to 200 characters.")
    return value


def _bindings(value):
    if not isinstance(value, dict) or not 1 <= len(value) <= 12:
        raise RequestError("Select between one and twelve input files.")
    if any(not isinstance(name, str) or not ROLE.fullmatch(name)
           or not isinstance(file_id, str) or not FILE_ID.fullmatch(file_id)
           for name, file_id in value.items()):
        raise RequestError("Each input role must point to an uploaded file.")
    return value


def _descriptor(table, sheet=None, sheets=None):
    return {"sheet": sheet, "sheets": sheets or [], "profile": intake.profile(table)}


def _upload(store, name, body, sheet=None):
    sheets = intake.list_sheets(body) if Path(name).suffix.lower() in {".xlsx", ".xlsm"} else []
    selected = sheet or (sheets[0] if sheets else None)
    table = intake.parse(body, name, selected)
    return store.add_file(name, table, _descriptor(table, selected, sheets), body if sheets else None)


def _demo(store, demo_id):
    if demo_id not in {item["id"] for item in demos.list_demos()}:
        raise KeyError("This template does not exist.")
    example = demos.load_demo(demo_id)
    tables = example.pop("inputs")
    expected = example.pop("expected")
    entries = [
        (f"{demo_id}-{role}.csv", table, _descriptor(table), f"{demo_id}:input:{role}")
        for role, table in tables.items()
    ]
    entries.append((f"{demo_id}-expected.csv", expected, _descriptor(expected), f"{demo_id}:expected"))
    *descriptors, expected_file = store.add_demo_files(entries)
    return example | {"inputs": dict(zip(tables, descriptors)), "expected": expected_file}


def _run(store, request):
    workflow = engine.validate_workflow(request.get("workflow"))
    bindings = _bindings(request.get("inputs"))
    required = {item["id"] for item in workflow["inputs"]}
    if set(bindings) != required:
        raise RequestError("Select a file for each declared workflow input.")
    expected_id = request.get("expected_id")
    if expected_id is not None and (not isinstance(expected_id, str) or not FILE_ID.fullmatch(expected_id)):
        raise RequestError("Choose an uploaded expected output file.")
    workflow_id = request.get("workflow_id")
    if workflow_id is not None:
        if not isinstance(workflow_id, str) or not FILE_ID.fullmatch(workflow_id):
            raise RequestError("Choose an existing saved workflow.")
        store.workflow(workflow_id)

    status, count, details = evaluate(store, workflow, request)
    run = store.add_run(workflow, workflow_id, status, count, details)
    if status == "failed":
        raise engine.WorkflowError(details["error"])
    return _run_view(run)


def _run_view(result):
    return result | {"output": preview(result["output"]) if result["output"] is not None else None}


class Handler(BaseHTTPRequestHandler):
    server_version = "Unsheet"
    timeout = 25

    def __init__(self, *args, store, provider, **kwargs):
        self.store = store
        self.provider = provider
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):
        # Log method/status without filenames or user-supplied query strings.
        if os.getenv("UNSHEET_VERBOSE") == "1":
            LOGGER.info("%s %s", self.command, args[1] if len(args) > 1 else "")

    def _send(self, payload, content_type, status=200, filename=None, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; media-src 'self' blob:; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _json(self, result, status=200):
        self._send(encode(result).encode("utf-8"), "application/json; charset=utf-8", status)

    def _read(self, limit):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise RequestError("Invalid request size.", 400) from exc
        if self.headers.get("Transfer-Encoding"):
            raise RequestError("Use a request with a known body length.", 400)
        if not 0 <= length <= limit:
            raise RequestError("This request exceeds the supported size limit.", 413)
        data = self.rfile.read(length)
        if len(data) != length:
            raise RequestError("The upload was interrupted.", 400)
        return data

    def _body(self, limit=MAX_JSON):
        if self.headers.get_content_type() != "application/json":
            raise RequestError("Send JSON for this action.", 415)
        try:
            def reject_constant(value):
                raise ValueError(value)
            value = json.loads(self._read(limit), parse_constant=reject_constant)
        except RequestError:
            raise
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise RequestError("Send valid JSON for this action.", 400) from exc
        if not isinstance(value, dict):
            raise RequestError("Send a JSON object for this action.", 400)
        return value

    @property
    def scheduler(self):
        return self.server.scheduler

    def _check_origin(self):
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"}
        host = self.headers.get("Host", "")
        if host not in hosts:
            raise RequestError("Open Unsheet using its localhost URL.", 403)
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{host}":
            raise RequestError("Requests must come from this Unsheet workspace.", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site" and self.command != "GET":
            raise RequestError("Cross-site requests are disabled.", 403)

    def _call(self):
        try:
            self._check_origin()
            url = urlsplit(self.path)
            query = parse_qs(url.query, max_num_fields=15)
            self._route(unquote(url.path), query)
        except RequestError as exc:
            self._json({"error": str(exc)}, exc.status)
        except KeyError as exc:
            self._json({"error": str(exc.args[0])}, 404)
        except ValueError as exc:
            self._json({"error": str(exc)}, 422)
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            return
        except Exception:
            LOGGER.exception("Unhandled application error")
            self._json({"error": "The local server could not complete this action."}, 500)

    do_GET = do_POST = do_PATCH = do_DELETE = _call

    def _route(self, path, query):
        method = self.command
        if method == "GET" and path == "/health":
            self._json({"status": "ok", "provider": self.provider.name,
                        "inbox_available": os.environ.get("UNSHEET_DISABLE_INBOX") != "1"})
        elif method == "GET" and path == "/openapi.json":
            self._json(describe())
        elif method == "GET" and (path in {"/", "/app", "/app/"} or path.startswith("/assets/")):
            self._asset(path)
        elif method == "GET" and path == "/demo.mp4":
            tour = WEB.parent / "docs/media/unsheet-tour.mp4"
            if not tour.is_file():
                raise RequestError("Tour unavailable.", 404)
            self._media(tour.read_bytes(), "video/mp4")
        elif method == "GET" and path == "/api/dashboard":
            self._json(self.store.dashboard())
        elif method == "GET" and path == "/api/templates":
            self._json(demos.list_demos())
        elif method == "POST" and (match := re.fullmatch(r"/api/demos/([a-z-]+)", path)):
            self._json(_demo(self.store, match[1]), 201)
        elif method == "GET" and path == "/api/operations":
            self._json({name: {"description": entry.description, "fields": {
                key: {"label": field.label, "required": field.required} for key, field in entry.fields.items()
            }} for name, entry in engine.REGISTRY.items()})
        elif path == "/api/schedules" or path.startswith("/api/schedules/"):
            self._schedules(path)
        elif path == "/api/files" or path.startswith("/api/files/"):
            self._files(path, query)
        elif path == "/api/workflows" or path.startswith("/api/workflows/"):
            self._workflows(path)
        elif path == "/api/runs" or path.startswith("/api/runs/"):
            self._runs(path)
        elif path == "/api/recordings" or path.startswith("/api/recordings/"):
            self._recordings(path, query)
        else:
            raise RequestError("This page does not exist.", 404)

    def _asset(self, path):
        name = "index.html" if path in {"/", "/app", "/app/"} else path[len("/assets/"):]
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9]+", name):
            raise RequestError("Asset not found.", 404)
        asset = WEB / name
        if not asset.is_file():
            raise RequestError("Asset not found.", 404)
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if name.endswith(".js"):
            mime = "text/javascript"
        self._send(asset.read_bytes(), mime)

    def _files(self, path, query):
        method = self.command
        if path == "/api/files":
            if method == "GET":
                return self._json(self.store.files())
            if method == "POST":
                name = _filename(query.get("name", [""])[0])
                return self._json(_upload(self.store, name, self._read(intake.MAX_UPLOAD),
                                          query.get("sheet", [None])[0]), 201)
        if match := re.fullmatch(r"/api/files/([a-f0-9]{32})(?:/(preview|sheet))?", path):
            file_id, action = match.groups()
            if method == "GET" and action != "sheet":
                descriptor, _, _ = self.store.file(file_id)
                return self._json(descriptor["profile"]["preview"] if action == "preview" else descriptor)
            if method == "DELETE" and not action:
                self.store.delete_file(file_id)
                return self._send(b"", "application/json", 204)
            if method == "POST" and action == "sheet":
                descriptor, _, source = self.store.file(file_id)
                if source is None:
                    raise RequestError("Only uploaded XLSX and XLSM workbooks have worksheets.")
                sheet = self._body().get("sheet")
                if not isinstance(sheet, str) or not sheet:
                    raise RequestError("Choose a worksheet.")
                return self._json(_upload(self.store, descriptor["name"], source, sheet), 201)
        raise RequestError("File action not found.", 404)

    def _workflows(self, path):
        method = self.command
        if path == "/api/workflows/infer" and method == "POST":
            body = self._body()
            bindings = _bindings(body.get("inputs"))
            expected_id = body.get("expected_id")
            if len(bindings) != 1 or not isinstance(expected_id, str) or not FILE_ID.fullmatch(expected_id):
                raise RequestError("Choose one input file and one expected output file.")
            role = next(iter(bindings))
            tables = self.store.tables(bindings | {"#expected": expected_id})
            return self._json({"workflow": infer_workflow(role, tables[role], tables["#expected"])})
        if path == "/api/workflows/generate" and method == "POST":
            body = self._body()
            instruction = body.get("instruction")
            if not isinstance(instruction, str) or not 1 <= len(instruction.strip()) <= 4_000:
                raise RequestError("Describe your workflow in 1 to 4,000 characters.")
            tables = self.store.tables(_bindings(body.get("inputs")))
            workflow = self.provider.generate_workflow(instruction.strip(), tables)
            return self._json({"workflow": workflow, "provider": self.provider.name})
        if path == "/api/workflows":
            if method == "GET":
                return self._json(self.store.workflows())
            if method == "POST":
                workflow = engine.validate_workflow(self._body().get("workflow"))
                return self._json(self.store.save_workflow(workflow), 201)
        if match := re.fullmatch(r"/api/workflows/([a-f0-9]{32})(?:/(versions|python|json|execute))?", path):
            workflow_id, action = match.groups()
            if method == "GET":
                if action == "versions":
                    return self._json(self.store.versions(workflow_id))
                saved = self.store.workflow(workflow_id)
                if action == "python":
                    return self._python(saved["workflow"])
                if action == "json":
                    return self._definition(saved["workflow"])
                if not action:
                    return self._json(saved)
            if method == "PATCH" and not action:
                workflow = engine.validate_workflow(self._body().get("workflow"))
                return self._json(self.store.save_workflow(workflow, workflow_id))
            if method == "DELETE" and not action:
                self.store.delete_workflow(workflow_id)
                return self._send(b"", "application/json", 204)
            if method == "POST" and action == "execute":
                body = self._body() | {
                    "workflow_id": workflow_id, "workflow": self.store.workflow(workflow_id)["workflow"],
                }
                return self._json(_run(self.store, body), 201)
        raise RequestError("Workflow action not found.", 404)

    def _schedules(self, path):
        scheduler = self.scheduler
        if path == "/api/schedules":
            if self.command == "GET":
                return self._json(scheduler.list())
            if self.command == "POST":
                body = self._body()
                _bindings(body.get("inputs"))
                return self._json(scheduler.create(body), 201)
        match = re.fullmatch(r"/api/schedules/([a-f0-9]{32})(/run)?", path)
        if match:
            key, run = match.groups()
            if self.command == "POST" and run:
                return self._json(scheduler.run(key))
            if self.command == "PATCH" and not run:
                return self._json(scheduler.enable(key, self._body().get("enabled")))
            if self.command == "DELETE" and not run:
                scheduler.delete(key)
                return self._send(b"", "application/json", 204)
        raise RequestError("Schedule action not found.", 404)

    def _runs(self, path):
        if path == "/api/runs":
            if self.command == "POST":
                return self._json(_run(self.store, self._body()), 201)
            if self.command == "GET":
                return self._json(self.store.runs())
        if self.command == "GET" and (match := re.fullmatch(
                r"/api/runs/([a-f0-9]{32})(?:/(download|python|sql|json|validation|results|bundle))?", path)):
            run_id, action = match.groups()
            result = self.store.run(run_id)
            if action == "download":
                if result["output"] is None:
                    raise RequestError("This run has no output to download.", 409)
                return self._send(intake.csv_bytes(result["output"]), "text/csv; charset=utf-8", filename="unsheet-results.csv")
            if action == "sql":
                from .sql import export_sql
                sql = export_sql(result["workflow"], input_columns=result.get("input_columns"))
                return self._send(sql.encode(), "text/plain; charset=utf-8", filename="unsheet-workflow.sql")
            if action == "python":
                return self._python(result["workflow"])
            if action == "json":
                return self._definition(result["workflow"])
            if action == "bundle":
                if result["output"] is None:
                    raise RequestError("Run the workflow successfully before exporting a bundle.", 409)
                return self._send(bundle(result), "application/zip", filename="unsheet-automation.zip")
            if action == "validation":
                return self._send(encode(report(result)).encode(), "application/json; charset=utf-8",
                                  filename="unsheet-validation.json")
            if action == "results":
                return self._json(_run_view(result)["output"])
            return self._json(_run_view(result))
        raise RequestError("Run action not found.", 404)

    def _definition(self, workflow):
        payload = json.dumps(workflow, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        return self._send(payload, "application/json; charset=utf-8", filename="unsheet-workflow.json")

    def _python(self, workflow):
        return self._send(engine.export_python(workflow).encode("utf-8"), "text/plain; charset=utf-8",
                          filename="unsheet-workflow.py")

    def _media(self, data, content_type):
        headers = {"Accept-Ranges": "bytes"}
        requested = self.headers.get("Range")
        if not requested:
            return self._send(data, content_type, headers=headers)
        size = len(data)
        match = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", requested)
        if match and any(match.groups()):
            first, last = match.groups()
            start = int(first) if first else max(0, size - int(last))
            stop = min(size, int(last) + 1) if first and last else size
            if 0 <= start < stop:
                headers["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"
                return self._send(data[start:stop], content_type, 206, headers=headers)
        headers["Content-Range"] = f"bytes */{size}"
        return self._send(b"", content_type, 416, headers=headers)

    def _recordings(self, path, query):
        if self.command == "GET" and path == "/api/recordings/local":
            models = [name for name in (local_vision.MODEL, local_vision.LARGE_MODEL)
                      if local_vision.available(name)]
            if mac_vision.available():
                models.insert(0, mac_vision.MODEL)
            return self._json({"available": bool(models), "models": models})
        if self.command == "POST" and path == "/api/recordings/example":
            root = WEB.parent
            example = query.get("example", ["recording"])[0]
            if example not in ("recording", "formula", "excel", "complex", "advanced", "tiers", "stock"):
                raise RequestError("Choose the sales, formula or Excel recording.")
            video = "sales-recording.mp4" if example == "recording" else f"{example}-recording.mp4"
            entries = []
            for folder in ("datasets", "expected_outputs"):
                stem = "formula" if folder == "datasets" and example in ("excel", "complex") else example
                table = intake.parse((root / "examples" / folder / f"{stem}.csv").read_bytes(), f"{stem}.csv")
                entries.append((f"{stem}-{folder}.csv", table, _descriptor(table), stem + ":" + folder))
            if example in ("advanced", "tiers"):
                path = root / "examples" / "datasets" / ("thresholds.csv" if example == "tiers" else "territories.csv")
                rates = intake.parse(path.read_bytes(), path.name)
                entries.append((path.name, rates, _descriptor(rates), example + ":" + path.stem))
            source, expected, *additional = self.store.add_demo_files(entries)
            data = (root / "docs/media" / video).read_bytes()
            recording = self.store.add_recording(inspect_recording(video, data), data)
            sample = {"source": source, "expected": expected, "recording": recording}
            if additional:
                sample["inputs"] = {"input": source, "Rates": additional[0]}
            return self._json(sample, 201)
        if self.command == "POST" and path == "/api/recordings":
            name = _filename(query.get("name", [""])[0])
            data = self._read(MAX_RECORDING)
            metadata = inspect_recording(name, data, query.get("duration", [None])[0])
            return self._json(self.store.add_recording(metadata, data), 201)
        if match := re.fullmatch(r"/api/recordings/([a-f0-9]{32})(?:/(analyze|media|local|propose|progress))?", path):
            recording_id, action = match.groups()
            if self.command == "DELETE" and not action:
                self.store.delete_recording(recording_id)
                return self._send(b"", "application/json", 204)
            if action == "progress" and self.command in ("GET", "POST"):
                return self._json(local_vision.progress(recording_id, stop=self.command == "POST"))
            metadata, data = self.store.recording(recording_id, include_source=action in ("analyze", "media"))
            if self.command == "GET" and not action:
                return self._json(metadata)
            if self.command == "GET" and action == "media":
                return self._media(data, metadata["content_type"])
            if self.command == "POST" and action in ("local", "propose"):
                payload = self._body(12_500_000 if action == "local" else 2 * MAX_JSON)
                bindings = _bindings(payload.get("inputs")).copy()
                primary = payload.get("primary", "input" if "input" in bindings else next(iter(bindings)))
                if not isinstance(primary, str) or primary not in bindings:
                    raise RequestError("Choose a main input for this recording.")
                bindings = {primary: bindings[primary], **bindings}
                expected_id = payload.get("expected_id")
                if expected_id is not None:
                    if not isinstance(expected_id, str) or not FILE_ID.fullmatch(expected_id):
                        raise RequestError("Choose an uploaded expected output file.")
                    bindings["#expected"] = expected_id
                tables = self.store.tables(bindings)
                reference = None
                if expected_id is not None:
                    reference = {"expected": tables.pop("#expected"), "ordered": payload.get("ordered", True),
                                 "tolerance": payload.get("tolerance", 0), "keys": payload.get("keys")}
                validate_input_size(tables)
                if action == "propose":
                    return self._json(local_vision.propose(metadata, tables, payload.get("readings"),
                                                           reference=reference))
                return self._json(local_vision.review(metadata, tables, payload.get("frames"),
                                                      payload.get("model", local_vision.MODEL), payload.get("prior"),
                                                      reference=reference))
            if self.command == "POST" and action == "analyze":
                body = self._body()
                tables = self.store.tables(_bindings(body.get("inputs")))
                return self._json(analyze_recording(self.provider, metadata, data, tables, body))
        raise RequestError("Recording action not found.", 404)


class WorkspaceServer(ThreadingHTTPServer):
    # Browser module imports can arrive in a burst larger than the default queue.
    request_queue_size = 64

    def __init__(self, port, store, provider):
        handler = partial(Handler, store=store, provider=provider)
        super().__init__(("127.0.0.1", port), handler)
        self.scheduler = Scheduler(store)
        self.scheduler.worker.start()

    def server_close(self):
        if hasattr(self, "scheduler"):
            self.scheduler.stop.set()
            self.scheduler.worker.join()
        super().server_close()


def make_server(port=8765, directory=".unsheet", provider=None):
    return WorkspaceServer(port, Store(directory), provider or configured_provider())


def main():
    cli = argparse.ArgumentParser(description="Start the local Unsheet workspace.")
    cli.add_argument("--port", type=int, default=int(os.getenv("UNSHEET_PORT", "8765")))
    cli.add_argument("--data-dir", default=os.getenv("UNSHEET_DATA_DIR", ".unsheet"))
    options = cli.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with make_server(options.port, options.data_dir) as server:
        print(f"Unsheet is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
