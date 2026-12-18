"""Opt-in SDK contract tests. All traffic goes to an in-memory transport."""

import importlib.util
import json
import unittest

from unsheet.providers import OpenAIWorkflowProvider, ProviderError
from unsheet.recordings import analyze_recording


TABLES = {"input": {"columns": ["region"], "rows": [["ROW_NOT_SENT"]]}}
PROPOSAL = {
    "name": "Clean regions", "summary": "Trim the region column.",
    "inputs": [{"id": "input", "required_columns": ["region"]}],
    "steps": [{"operation": "trim", "parameters_json": '{"columns":["region"]}'}],
    "assumptions": [], "warnings": [],
}


@unittest.skipUnless(importlib.util.find_spec("openai"), "optional OpenAI SDK is not installed")
class OpenAIAdapterTests(unittest.TestCase):
    def provider(self, handler):
        import httpx2
        from openai import OpenAI

        transport = httpx2.MockTransport(handler)
        http_client = httpx2.Client(transport=transport)
        self.addCleanup(http_client.close)
        return OpenAIWorkflowProvider(model="gpt-6.3-astra", client=OpenAI(api_key="mock", http_client=http_client))

    @staticmethod
    def response(data):
        import httpx2

        return httpx2.Response(200, json={
            "id": "resp_test", "object": "response", "status": "completed",
            "created_at": 0, "model": "gpt-6.3-astra",
            "output": [{
                "type": "message", "role": "assistant", "id": "msg_test", "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(data), "annotations": []}],
            }],
        })

    def test_structured_generation_redacts_cells(self):
        calls = []

        def handle(request):
            calls.append(request)
            body = json.loads(request.read())
            self.assertEqual(request.url.path, "/v1/responses")
            self.assertFalse(body["store"])
            self.assertEqual(body["text"]["format"]["type"], "json_schema")
            self.assertNotIn("ROW_NOT_SENT", json.dumps(body))
            return self.response(PROPOSAL)

        result = self.provider(handle).generate_workflow("Trim region.", TABLES)
        self.assertEqual(result["steps"], [{"operation": "trim", "columns": ["region"]}])
        self.assertEqual(len(calls), 1)

    def test_rejects_out_of_registry_proposal(self):
        unsafe = PROPOSAL | {"steps": [{"operation": "shell", "parameters_json": "{}"}]}
        with self.assertRaises(ProviderError):
            self.provider(lambda _: self.response(unsafe)).generate_workflow("Trim region.", TABLES)

    def test_recording_requires_consent_and_deletes_remote_file(self):
        import httpx2

        calls = []
        fixture = {
            "observations": [{
                "timestamp_start": 1.2, "timestamp_end": 4.0, "observed_action": "Trim region",
                "proposed_operation": "trim", "evidence": "Trim confirmed in the menu",
                "requires_confirmation": True,
            }],
            "ambiguities": [], "proposal": PROPOSAL,
        }

        def handle(request):
            calls.append((request.method, request.url.path))
            if request.url.path == "/v1/files":
                self.assertIn(b"test.mp4", request.read())
                return httpx2.Response(200, json={
                    "id": "file_test", "object": "file", "bytes": 12, "created_at": 0,
                    "filename": "test.mp4", "purpose": "user_data", "status": "processed",
                })
            if request.method == "DELETE":
                return httpx2.Response(200, json={"id": "file_test", "object": "file", "deleted": True})
            body = json.loads(request.read())
            self.assertEqual(body["tools"], [{"type": "video_read", "execution": "server"}])
            self.assertIn("Trim the region values.", json.dumps(body))
            self.assertNotIn("ROW_NOT_SENT", json.dumps(body))
            return self.response(fixture)

        provider = self.provider(handle)
        metadata = {"name": "test.mp4", "duration": 10.0, "content_type": "video/mp4"}
        with self.assertRaisesRegex(ProviderError, "Confirm"):
            analyze_recording(provider, metadata, b"mocked video", TABLES, {})
        self.assertEqual(calls, [])
        review = analyze_recording(provider, metadata, b"mocked video", TABLES, {
            "send_to_openai": True, "instruction": "Trim the region values.",
        })
        self.assertEqual(review["observations"][0]["timestamp_start"], 1.2)
        self.assertEqual(review["workflow"]["steps"][0]["operation"], "trim")
        self.assertEqual(calls, [("POST", "/v1/files"), ("POST", "/v1/responses"), ("DELETE", "/v1/files/file_test")])
