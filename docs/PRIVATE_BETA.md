# Private pilot on a single host

For a small, operator-managed evaluation with synthetic or approved redacted data, use the separate HTTPS entry point below. The ordinary `make dev` server is still an unauthenticated personal workspace. Never publish either server on the public internet.

Each participant authenticates with a client certificate. A certificate must chain to the configured client authority **and** appear in the operator's allowlist. Its SHA-256 fingerprint selects one private workspace. Each workspace has its own SQLite database, uploads, run history and schedule worker. The pilot uses the deterministic local workflow provider, including manual video review. Shared filesystem inboxes, OpenAI and local Ollama analysis are disabled in this mode. Use the ordinary personal app for local model experiments.

## Try it without issuing live credentials

From the checkout, run the loopback tests with Python 3.11+ and the OpenSSL CLI.

```sh
python3 -m unittest discover -s tests -p test_beta.py -v
```

The tests generate a temporary test authority and certificates, send requests over real HTTPS and discard their temporary files at exit. They check missing and unlisted identities, wrong hosts and origins, cross-workspace reads and deletes, persistence across restarts, health status, log redaction and expiration.

For the container exercise on a disposable Docker host with port 9443 free, run `PYTHONPATH=. python3 tests/pilot_container.py`. This builds locally, checks health, app assets, tour playback bytes and the example recording, then removes only the test's randomly named Compose project and its test volume. The same check runs in [Pilot image CI](../.github/workflows/pilot.yml). No registry publishing is configured.

## Operator setup

1. Obtain short-lived server and per-participant client certificates through your managed certificate authority. Use a server certificate valid for DNS name `localhost` and server authentication. Each participant keeps their own client key in a separate browser profile or managed device. Never share profiles or enroll the test authority.
2. Prepare a dedicated private configuration directory **outside this checkout**. It should contain only `server.pem` (server chain), `server.key` (restricted private key), `clients-ca.pem` (trusted client issuer certificates) and `clients.json` (allowlist). Keep CA private keys and participant private keys off this server. Restrict access to the service account.
3. Compute the lowercase fingerprint from each participant's public leaf certificate. Confirm identity through an approved channel before mapping it to a permanent, unique workspace name.

```sh
python3 -c 'import hashlib, ssl, sys, pathlib; print(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pathlib.Path(sys.argv[1]).read_text())).hexdigest())' participant.pem
```

Use that 64-character hex value as the JSON key. This illustration contains a placeholder.

```json
{
  "<fingerprint>": "analyst_01"
}
```

Use 1–20 entries. Names begin with a lowercase letter and may contain lowercase letters, digits, underscores and hyphens, up to 40 characters. Never reassign an existing name to a different person. Rotation replaces the fingerprint while preserving the name. Remove a participant by removing their entry and restarting the service. The mapping is loaded at startup. Removing the entry stops their scheduler on restart and leaves their data in place.

## Start one instance

For a native host, choose a new dedicated persistent data directory. Protect the parent directory from other local users. Never point the pilot at an existing personal workspace.

```sh
python3 -m unsheet.beta --config /srv/unsheet/config --data-dir /srv/unsheet/data
```

For the Compose alternative, ensure UID 10001 can read the four config files. The service has a read-only root filesystem and a writable named volume at `/var/lib/unsheet`. Keep the same project name across upgrades to reuse that volume.

```sh
export UNSHEET_BETA_CONFIG=/srv/unsheet/config
docker compose -p unsheet-pilot config -q
docker compose -p unsheet-pilot up --build -d
docker compose -p unsheet-pilot logs --tail 30
docker compose -p unsheet-pilot stop
```

Use `https://localhost:9443/app` with the enrolled profile on the host or through an approved private tunnel forwarding localhost port 9443 unchanged. The browser must trust the server issuer. Avoid public tunnels and TLS termination upstream. The native command binds to loopback by default. The container-only flag listens on container interfaces, so keep Compose's host publication on 127.0.0.1. Never run that flag directly on a regular host.

## Monitoring and data lifecycle

- Use an enrolled participant's client on their device to check readiness. The API returns 503 for an unreadable workspace database, a stopped schedule worker or a failed cleanup cycle. State-changing API requests must include `Origin: https://localhost:9443` and the exact Host header.
- Inspect response status and elapsed milliseconds in process logs. Events omit request bodies, paths, client names and query strings. Monitor repeated 5xx responses, expiration failures, free disk and certificate expiry. A connection event can indicate a failed handshake or a cancelled client request.
- No automatic deletion is enabled by default. After approval of a retention period, add `--retention-days 30` to the native command or use `command: ["--retention-days", "30"]` under the Compose service. This permanently removes old run history and uploaded recordings on startup and hourly for active participants. Expiration uses UTC creation times. It preserves spreadsheet uploads, workflow versions and schedules. Deactivated accounts require separate operator cleanup.
- Back up each workspace using the SQLite online backup API or stop the service before copying complete directories including WAL files. Test recovery in a private staging location. Use encrypted storage and backups with their own expiration policy. Logical deletion does not guarantee removal from backups, downloaded files or storage media.

```sh
curl --fail --cacert server-ca.pem --cert participant.pem --key participant.key https://localhost:9443/health
```

## Boundaries

This pilot shares one process and machine. Workspace separation is enforced by application routing. An operator with disk access can read all databases. Processing uses the Python standard library HTTP server with bounded request workers. There is no self-service enrollment, per-tenant resource quota, automatic certificate revocation list, managed cloud database, billing or high availability. Before inviting real customers, arrange security review, service monitoring, recovery drills, informed consent and data handling terms.
