"""Exercise the running HTTP API and independently execute its exported script."""

from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from unsheet import demos
from unsheet.providers import LocalDemoWorkflowProvider, ProviderError
from unsheet.server import make_server
from test_intake import workbook


@contextmanager
def serving(directory, provider=None):
    with make_server(port=0, directory=directory, provider=provider or LocalDemoWorkflowProvider()) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def request(method, path, body=None, headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            headers = dict(headers or {})
            if isinstance(body, dict):
                headers["Content-Type"] = "application/json"
                body = json.dumps(body)
            try:
                connection.request(method, path, body, headers)
                response = connection.getresponse()
                content = response.read()
                if content and response.headers.get_content_type() == "application/json":
                    content = json.loads(content)
                return response.status, content
            finally:
                connection.close()

        try:
            yield request
        finally:
            server.shutdown()
            thread.join()


def build_mp4(seconds):
    def box(kind, data):
        return struct.pack(">I4s", 8 + len(data), kind) + data
    return box(b"ftyp", b"isom0000") + box(
        b"moov", box(b"mvhd", bytes(12) + struct.pack(">II", 1000, seconds * 1000))
    )


class ServerTests(unittest.TestCase):
    def test_sales_acceptance_and_persistence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with serving(root) as call:
                self.assertEqual(call("GET", "/health"), (200, {"status": "ok", "provider": "local", "inbox_available": True}))
                status, schema = call("GET", "/openapi.json")
                self.assertEqual(status, 200)
                self.assertEqual(schema["openapi"], "3.1.0")
                self.assertIn("post", schema["paths"]["/api/runs"])
                status, demo = call("POST", "/api/demos/sales")
                self.assertEqual(status, 201)
                inputs = {role: file["id"] for role, file in demo["inputs"].items()}
                status, proposal = call("POST", "/api/workflows/generate", {
                    "instruction": demo["prompt"], "inputs": inputs,
                })
                self.assertEqual(status, 200, proposal)
                self.assertEqual(proposal["provider"], "local")
                self.assertEqual(len(proposal["workflow"]["steps"]), 8)
                status, run = call("POST", "/api/runs", {
                    "workflow": proposal["workflow"], "inputs": inputs,
                    "expected_id": demo["expected"]["id"], "tolerance": 1e-7,
                })
                self.assertEqual(status, 201, run)
                self.assertEqual(run["status"], "verified")
                self.assertEqual(run["input_rows"], 5945)
                self.assertEqual(run["output_rows"], 5)
                self.assertTrue(run["validation"]["matched"])
                self.assertTrue(run["steps"])
                status, processed = call("GET", f"/api/runs/{run['id']}/download")
                self.assertEqual(status, 200)
                self.assertIn(b"region,revenue", processed)
                status, script = call("GET", f"/api/runs/{run['id']}/python")
                self.assertEqual(status, 200)
                script_path = root / "exported.py"
                script_path.write_bytes(script)
                sample = Path("examples/datasets/sales-sales.csv").resolve()
                output = root / "standalone.csv"
                result = subprocess.run([
                    sys.executable, str(script_path), "--input", str(sample), "--output", str(output),
                ], capture_output=True, cwd=root, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.read_bytes(), processed)

                status, saved = call("POST", "/api/workflows", {"workflow": proposal["workflow"]})
                self.assertEqual(status, 201)
                repeated = call("POST", "/api/demos/sales")[1]
                self.assertEqual(repeated["inputs"]["sales"]["id"], inputs["sales"])
                report = call("GET", f"/api/runs/{run['id']}/validation")[1]
                self.assertTrue(report["validation"]["matched"])

            with serving(root) as call:
                status, persisted = call("GET", f"/api/workflows/{saved['id']}")
                self.assertEqual(status, 200)
                self.assertEqual(persisted["workflow"], proposal["workflow"])
                changed = persisted["workflow"] | {"name": "Fresh data test"}
                status, revised = call("PATCH", f"/api/workflows/{saved['id']}", {"workflow": changed})
                self.assertEqual(status, 200)
                self.assertEqual(revised["version"], 2)
                self.assertEqual(call("PATCH", f"/api/workflows/{saved['id']}", {"workflow": changed})[1]["version"], 2)
                self.assertEqual(len(call("GET", f"/api/workflows/{saved['id']}/versions")[1]), 2)
                status, file = call("POST", "/api/files?name=next.csv",
                                    b"transaction_id,region,quantity,unit_price,discount,status\nTX-7,south,2,10,0.1,Completed\n")
                self.assertEqual(status, 201)
                status, fresh = call("POST", f"/api/workflows/{saved['id']}/execute",
                                     {"inputs": {"sales": file["id"]}})
                self.assertEqual(status, 201)
                self.assertEqual(fresh["output"]["rows"], [["South", 18.0]])
                self.assertEqual(fresh["status"], "completed")
                incompatible = call("POST", "/api/files?name=incompatible.csv", b"other\nexample\n")[1]
                status, failed = call("POST", f"/api/workflows/{saved['id']}/execute",
                                      {"inputs": {"sales": incompatible["id"]}})
                self.assertEqual(status, 422)
                self.assertIn("transaction_id", failed["error"])
                _, dashboard = call("GET", "/api/dashboard")
                self.assertEqual(dashboard["workflow_count"], 1)
                self.assertEqual(dashboard["run_count"], 3)
                self.assertEqual(dashboard["successful_runs"], 2)

    def test_generic_instruction_and_unsupported_clause(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            status, file = call("POST", "/api/files?name=orders.csv",
                                b"id,region,amount\nA, West ,10\nA, West ,10\nB,,15\nC,East,2\n")
            self.assertEqual(status, 201)
            inputs = {"input": file["id"]}
            status, proposal = call("POST", "/api/workflows/generate", {
                "instruction": "Remove duplicates by id, trim region, fill missing region with Unknown; "
                               "filter amount >= 10 and sum amount by region", "inputs": inputs,
            })
            self.assertEqual(status, 200, proposal)
            status, run = call("POST", "/api/runs", {"workflow": proposal["workflow"], "inputs": inputs})
            self.assertEqual(status, 201, run)
            self.assertEqual(run["output"]["rows"], [["West", 10], ["Unknown", 15]])
            status, invalid = call("POST", "/api/workflows/generate", {
                "instruction": "Trim region and calculate management overhead", "inputs": inputs,
            })
            self.assertEqual(status, 422)
            self.assertIn("could not interpret", invalid["error"])

    def test_selects_an_alternate_workbook_sheet(self):
        header = '<row><c r="A1" t="inlineStr"><is><t>Amount</t></is></c></row>'
        data = workbook(header + '<row><c r="A2"><v>25</v></c></row>',
                        header + '<row><c r="A2"><v>40</v></c></row>')
        with TemporaryDirectory() as directory, serving(directory) as call:
            code, uploaded = call("POST", "/api/files?name=orders.xlsx", data)
            self.assertEqual(code, 201, uploaded)
            self.assertEqual(uploaded["sheet"], "Sales")
            self.assertEqual(uploaded["sheets"], ["Sales", "West"])
            code, alternate = call("POST", f"/api/files/{uploaded['id']}/sheet", {"sheet": "West"})
            self.assertEqual(code, 201, alternate)
            self.assertEqual(alternate["profile"]["preview"]["rows"], [[40]])
            self.assertEqual(call("GET", f"/api/files/{uploaded['id']}")[1]["profile"]["preview"]["rows"], [[25]])

    def test_infer_from_example_files(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, source = call("POST", "/api/files?name=source.csv", b"id,region\n1,West\n2,East\n")
            _, expected = call("POST", "/api/files?name=expect.csv", b"Region Name\nWest\nEast\n")
            bindings = {"a": source["id"]}
            code, response = call("POST", "/api/workflows/infer", {"inputs": bindings, "expected_id": expected["id"]})
            self.assertEqual(code, 200)
            self.assertEqual(call("GET", "/api/runs"), (200, []))
            code, run = call("POST", "/api/runs", {
                "workflow": response["workflow"], "inputs": bindings, "expected_id": expected["id"],
            })
            self.assertEqual(code, 201)
            self.assertEqual(run["status"], "verified")

    def test_origin_storage_and_recording_preparation(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            status, _ = call("POST", "/api/files?name=test.csv", b"name\na\n", {"Origin": "https://example.org"})
            self.assertEqual(status, 403)
            status, _ = call("GET", "/health", headers={"Host": "example.org"})
            self.assertEqual(status, 403)
            self.assertEqual(call("GET", "/api/files"), (200, []))
            self.assertEqual(call("POST", "/api/files?name=invalid.xlsx", b"not a spreadsheet")[0], 422)
            file = call("POST", "/api/files?name=source.csv", b"name\na\n")[1]
            self.assertEqual(call("POST", "/api/recordings?name=long.mp4", build_mp4(601))[0], 422)
            status, recording = call("POST", "/api/recordings?name=demo.mp4", build_mp4(25))
            self.assertEqual(status, 201)
            self.assertEqual(recording["duration"], 25)
            identity = recording["id"]
            media = f"/api/recordings/{identity}/media"
            self.assertEqual(call("GET", media), (200, build_mp4(25)))
            self.assertEqual(call("GET", media, headers={"Range": "bytes=4-7"}), (206, b"ftyp"))
            self.assertEqual(call("GET", media, headers={"Range": "bytes=500-"}), (416, b""))
            status, analysis = call("POST", f"/api/recordings/{identity}/analyze", {"inputs": {"input": file["id"]}})
            self.assertEqual(status, 200)
            self.assertEqual(analysis["status"], "manual_review")
            self.assertEqual(analysis["observations"], [])
            self.assertEqual(call("DELETE", f"/api/recordings/{identity}")[0], 204)
            self.assertEqual(call("GET", f"/api/recordings/{identity}")[0], 404)
            self.assertEqual(call("DELETE", f"/api/files/{file['id']}")[0], 204)
            self.assertEqual(call("GET", f"/api/files/{file['id']}")[0], 404)

    def test_demo_catalogue_matches_local_provider(self):
        provider = LocalDemoWorkflowProvider()
        for entry in demos.list_demos():
            demo = demos.load_demo(entry["id"])
            self.assertEqual(provider.generate_workflow(entry["prompt"], demo["inputs"]), demo["workflow"])
        with self.assertRaises(ProviderError):
            provider.generate_workflow("Confuse the table", demos.load_demo("sales")["inputs"])

    def test_local_default_ignores_available_api_key(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "fixture"}, clear=True):
            from unsheet.providers import configured_provider
            self.assertEqual(configured_provider().name, "local")
