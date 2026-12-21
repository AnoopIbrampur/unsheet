"""Ephemeral test PKI, real TLS sockets and independent databases."""

from contextlib import contextmanager
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest

from unsheet.beta import BetaServer, expire, identities
from unsheet.store import Store


def issue(directory):
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True, capture_output=True)

    def key(name):
        openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", name + ".key")

    key("ca")
    (directory / "ca.cnf").write_text("""[req]
distinguished_name=dn
x509_extensions=v3
[dn]
[v3]
basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
""")
    openssl("req", "-config", "ca.cnf", "-new", "-x509", "-sha256", "-days", "1", "-key", "ca.key",
            "-subj", "/CN=TestOnly", "-out", "clients-ca.pem")
    mapping = {}
    for n, name in enumerate(("server", "ada", "lin", "unknown"), 1):
        key(name)
        openssl("req", "-new", "-key", name + ".key", "-subj", "/CN=" + name, "-out", "request.csr")
        purpose = "serverAuth\nsubjectAltName=DNS:localhost" if name == "server" else "clientAuth"
        (directory / "leaf.cnf").write_text(
            "basicConstraints=critical,CA:FALSE\nauthorityKeyIdentifier=keyid\nextendedKeyUsage=" + purpose + "\n")
        openssl("x509", "-req", "-sha256", "-in", "request.csr", "-CA", "clients-ca.pem", "-CAkey", "ca.key",
                "-set_serial", str(n), "-days", "1", "-out", name + ".pem", "-extfile", "leaf.cnf")
        if name in ("ada", "lin"):
            cert = ssl.PEM_cert_to_DER_cert((directory / (name + ".pem")).read_text())
            mapping[hashlib.sha256(cert).hexdigest()] = name
    (directory / "clients.json").write_text(json.dumps(mapping))


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL CLI required for ephemeral test certificates")
class BetaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.config = Path(temp.name)
        issue(cls.config)

    @contextmanager
    def serving(self, root):
        with BetaServer(("127.0.0.1", 0), self.config, root) as server:
            self.port = server.server_port
            thread = threading.Thread(target=server.serve_forever, args=(0.02,))
            thread.start()
            try:
                yield server
            finally:
                server.shutdown()
                thread.join()

    def call(self, user, path="/health", method="GET", body=None, **headers):
        context = ssl.create_default_context(cafile=str(self.config / "clients-ca.pem"))
        if user:
            context.load_cert_chain(self.config / (user + ".pem"), self.config / (user + ".key"))
        connection = http.client.HTTPSConnection("localhost", self.port, context=context, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_access(self):
        with tempfile.TemporaryDirectory() as root, self.serving(Path(root)) as server:
            with self.assertRaises((OSError, http.client.HTTPException)):
                self.call(None)
            self.assertEqual(self.call("unknown")[0], 403)
            self.assertEqual(self.call("ada", Host="other.example")[0], 403)
            self.assertEqual(self.call("ada", Origin="https://other.example")[0], 403)
            self.assertEqual(self.call("ada", "/api/files?name=x.csv", "POST", b"x\n1")[0], 403)
            self.assertEqual(self.call("ada"), (200, {"provider": "local", "inbox_available": False,
                                                       "status": "ok", "pilot": True,
                                                       "retention_days": None}))
            self.assertEqual(self.call("ada", "/api/recordings/local"), (200, {"available": False}))
            server.maintenance_ok = False
            with self.assertLogs("unsheet.beta", level="ERROR"):
                self.assertEqual(self.call("ada")[0], 503)

    def test_pilot_image_checks_against_native_https(self):
        from pilot_container import check
        with tempfile.TemporaryDirectory() as root, self.serving(Path(root)):
            check(self.config, self.port)

    def test_persistence_and_scope(self):
        with tempfile.TemporaryDirectory() as root:
            with self.serving(Path(root)) as server:
                with self.assertLogs("unsheet.beta", level="INFO") as captured:
                    code, file = self.call("ada", "/api/files?name=private.csv", "POST",
                                           b"name\nConfidential\n", Origin="https://" + server.authority)
                self.assertEqual(code, 201)
                self.assertNotIn("private.csv", str(captured.output))
                self.assertNotIn("Confidential", str(captured.output))
                path = "/api/files/" + file["id"]
                self.assertEqual(self.call("lin", path)[0], 404)
                self.assertEqual(self.call("lin", "/api/files"), (200, []))
                self.assertEqual(self.call("lin", path, "DELETE", Origin="https://" + server.authority)[0], 404)
                self.assertEqual(len({s.store.path for s in server.workspaces.values()}), 2)
            with self.serving(Path(root)):
                self.assertEqual(self.call("ada", path), (200, file))
                self.assertEqual(self.call("lin", path)[0], 404)


class PilotPolicyTests(unittest.TestCase):
    def test_invalid_entries(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "clients.json"
            for invalid in ({}, {"a"*64: "../workspace"}, {"b"*64: "ada", "c"*64: "ada"}, {"abc": "ada"}):
                file.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    identities(file)

    def test_retention(self):
        with tempfile.TemporaryDirectory() as root:
            db = Store(root)
            db.add_recording({"created_at": "2000-01-01"}, b"old")
            recent = db.add_recording({}, b"new")
            with db.connect() as conn:
                conn.execute("INSERT INTO runs VALUES ('old',NULL,'name','failed','2000-01-01',0,'{}')")
            with self.assertRaises(ValueError):
                expire(db, 0)
            self.assertEqual(expire(db, 30), (1, 1))
            self.assertEqual(expire(db, 30), (0, 0))
            self.assertEqual(db.recording(recent["id"])[1], b"new")
