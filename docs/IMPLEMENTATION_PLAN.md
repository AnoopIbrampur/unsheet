# Unsheet implementation plan

## Starting point

This project started in a projectless workspace. No local Unsheet checkout surfaced and GitHub's connected installation search returned no match. Keep work in this local repository until a remote is verified. GitHub CLI authentication failed. Python 3.13, SQLite, Node 22, and Chrome are available. Docker Desktop is installed and its daemon is stopped. Shell DNS is restricted and FFmpeg is absent. No OpenAI key was present in the process environment.

## Architecture

Ship a same-origin Python application on loopback with a local browser client, SQLite as the durable store, and a Python transformation registry shared with standalone exports. Use browser-native modules so a user can run the P0 path from a clean Python installation. Keep transport, data parsing, generation, and workflow execution separate. Default to a deterministic local provider. An opt-in configured OpenAI provider sends instructions and schema metadata only. Choose this footprint over a multi-server stack to keep setup and verification independent of registry availability.

## Work and acceptance

1. Build bounded CSV and XLSX intake with schema and row previews, clear error states, and demo data.
2. Build typed and validated transformation definitions and a deterministic executor with per-step reporting, schema errors, expected-output comparison, and CSV and Python exports.
3. Wire proposal, review, execution, download, workflow persistence, compatible reruns, and history through one API and browser flow. No generated code executes on the server.
4. Build a responsive landing page and dashboard with synthetic demo paths and real persisted metrics.
5. Verify the sales use case by comparing an independent expected output, executing its generated script, restarting, rerunning with fresh input, and attempting an incompatible schema.
6. Add meaningful P1 work after the core path is stable. Prefer editable steps, multiple inputs, version snapshots, and honest recording review status. Integrations with missing binaries or credentials should remain explicit.
7. Verify browser behavior, save screenshots, and finish handoff with commands, gaps, and repository status.

## Risks

- XLSX needs bounded decompression, safe XML parsing, and clear treatment of cached formulas.
- Rules-based generation must flag unsupported clauses and avoid silently changing their meaning.
- Signed-in access to the Mac and GitHub is separate from local product verification.
- External model calls require user configuration and explicit cost authorization for this session.

## Execution updates

- Retried GitHub access through approved network execution, confirmed the authenticated account, and created the private Unsheet repository at the founder's direction.
- Used the OpenAI SDK only with a mocked transport. The default development workflow and synthetic demos ran without external model calls.
- Used an approved local Chrome and loopback server for browser verification. The Docker daemon remained stopped.
