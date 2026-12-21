"""CI smoke check for a unique disposable Compose project using ephemeral credentials."""

import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time

from test_beta import issue


def check(config, port=9443):
    context = ssl.create_default_context(cafile=str(config / "clients-ca.pem"))
    context.load_cert_chain(config / "ada.pem", config / "ada.key")
    for _ in range(30):
        try:
            conn = http.client.HTTPSConnection("localhost", port, context=context, timeout=3)
            conn.request("GET", "/health")
            health = conn.getresponse()
            assert health.status == 200 and json.loads(health.read())["pilot"]
            conn.close()
            break
        except (ConnectionError, TimeoutError):
            time.sleep(1)
    else:
        raise RuntimeError("Pilot did not become ready")
    for path in ("/app", "/assets/main.js", "/demo.mp4", "/api/recordings/example", "/api/recordings/example?example=formula"):
        conn = http.client.HTTPSConnection("localhost", port, context=context, timeout=5)
        method = "POST" if path == "/api/recordings/example" else "GET"
        conn.request(method, path, headers={"Origin": f"https://localhost:{port}"})
        response = conn.getresponse()
        assert response.status == (201 if method == "POST" else 200), (path, response.status)
        assert response.read()
        conn.close()


def main():
    with tempfile.TemporaryDirectory() as temp:
        config = Path(temp)
        issue(config)
        mount = config / "server"
        mount.mkdir()
        # Only the non-root container needs read access inside this private temporary tree.
        mount.chmod(0o755)
        for name in ("clients.json", "clients-ca.pem", "server.key", "server.pem"):
            shutil.copyfile(config / name, mount / name)
            (mount / name).chmod(0o444)
        env = {**os.environ, "UNSHEET_BETA_CONFIG": str(mount)}
        compose = ["docker", "compose", "-p", "pilot-" + secrets.token_hex(10)]
        try:
            subprocess.run([*compose, "up", "--build", "--detach"], env=env, check=True)
            check(config)
        finally:
            subprocess.run([*compose, "logs", "--tail", "15"], env=env, check=False)
            subprocess.run([*compose, "down", "--volumes"], env=env, check=True)


if __name__ == "__main__":
    main()
