# Marrow Local runtime contract

Stage 02 provides a local Ghost Lap runtime interface for developer tools. The entry points share one Python 3.10+ standard-library implementation. Bash works with the system Bash on macOS. Windows uses PowerShell 7 and an installed Python interpreter. Run these examples from the repository root.

```bash
tools/bootstrap/marrow-local.sh discover --json
tools/bootstrap/marrow-local.sh plan --path borrowed --project <authorized-project> --url http://localhost:<port>/ --allow-borrow --json
tools/bootstrap/marrow-local.sh launch --path borrowed --project <authorized-project> --url http://localhost:<port>/ --allow-borrow --allow-test-guest --json
tools/bootstrap/marrow-local.sh plan --path fresh --port 5280 --json
```

```powershell
pwsh -NoProfile -File ./tools/bootstrap/MarrowLocal.ps1 discover --json
pwsh -NoProfile -File ./tools/bootstrap/MarrowLocal.ps1 plan --path fresh --port 5280 --json
```

Use an explicitly authorized Compose project and loopback frontend URL for borrowing. Supported URLs are HTTP roots on `localhost` or `127.0.0.1` with an explicit port from 1024 to 65535. The URL has no credentials, path suffix, query or fragment. Readiness probes connect directly to loopback and refuse redirects. A conflicting IPv6 localhost frontend also fails verification.

## Operations

| Operation | Arguments and behavior |
|---|---|
| `discover` | No selection required. Read-only host, tooling, storage, default loopback port and Compose candidates. A listing does not authorize borrowing or establish toolkit ownership. |
| `preflight` | Optional path. With a selection it checks borrowed compatibility or available owned prerequisites, storage and port. Fresh supports `--port`. Read-only. |
| `plan` | Required path. Performs preflight and reports the steps. Without `--allow-provision`, a fresh plan reports the outstanding authorization. Read-only. |
| `status` | Required path. Reports actual service readiness, migration job state and application URL for the selected runtime. Read-only. |
| `verify` | Required path and `--allow-test-guest`. Starts a disposable browser context and saves sanitized verification evidence. Add `--complete-history` for a normal 90-second original, owner reopen and recorded-state seek. |
| `launch` | Required path and `--allow-test-guest`. Fresh additionally requires `--allow-provision`. Runs the browser gate then requests system browser opening. `--no-open` leaves the result verified. Fresh `--prepare-only` starts the runtime with HTTP readiness and no guest creation or browser opening. |
| `open` | Required path. Checks live readiness and a successful functional verification from the last 15 minutes for this configuration, container instances and frontend entry. Returns `requested` when the platform accepted the request, or `no_graphical_browser` with the URL. |
| `stop` | Fresh and `--allow-provision` only. Stops a positively identified toolkit stack while preserving volumes. |
| `restart` | Fresh, `--allow-provision` and `--allow-test-guest` only. Stops the identified stack, starts it in dependency order and repeats the gate. Supports `--no-open` and `--complete-history`. |

All selected borrowed operations take `--project NAME --url URL --allow-borrow`. Borrowed stop and restart return an ownership refusal before any Compose mutation. Fresh uses the reserved project `marrow-kiro-local` and accepts `--port`, which defaults to 5280 and is pinned on initial allocation. Already-bound ports fail deterministically. Another process can still claim a port after the check. Compose then fails without displacing the listener.

## Machine-readable output

`--json` emits one JSON object on standard output. The envelope schema is `tools/bootstrap/runtime-manifest.schema.json#/$defs/result` and the manifest is the root schema. The envelope contains `schemaVersion`, `operation`, `ok`, `code`, `ownership`, `path`, `data`, `missingPrerequisites`, `error`, and `recovery`. Diagnostic fields available in `data` include:

| Field | Meaning |
|---|---|
| `machine` | OS, CPU, physically installed memory when available, free bytes on source and state filesystems, source and configuration identities, Docker/Compose and optional Node/npm/browser tooling |
| `freshPort`, `supportedPaths`, `candidates`, `installation` | Port probe, conservative pathway availability, Compose labels grouped by candidate and official/manual installation actions |
| `project`, `containers`, `storage`, `checkpoint` | Selected resource identity and health, owned resource names and resumable checkpoint when applicable |
| `migration` | `complete` means the inspected one-shot migration container exited 0. Otherwise missing or the Docker container state. Inspect the migrator row for its exit code. |
| `readiness`, `provenance`, `frontendUrl` | HTTP and/or healthcheck evidence, constrained revision-label evidence and selected loopback URL |
| `verification`, `browser`, `manifest` | Sanitized functional results or failure step, system opener result, path of the latest non-secret manifest |

| Exit | Codes |
|---|---|
| 0 | `OK`, `READY`, `VERIFIED`, `STOPPED` |
| 2 | `INVALID_ARGUMENT` |
| 3 | `MISSING_PREREQUISITE` |
| 4 | `AUTHORIZATION_REQUIRED`, `OWNERSHIP_REFUSED` |
| 5 | `INCOMPATIBLE`, `NOT_READY`, `VERIFICATION_FAILED` |
| 6 | `PORT_OCCUPIED`, `INSUFFICIENT_STORAGE`, `BUSY` |
| 7 | `PROVISION_FAILED`, `BROWSER_OPEN_FAILED`, `STATE_ERROR` |

A functional failure can include an earlier successful stage such as guest creation, movement, or save. The top-level exit code remains authoritative. Readiness and migrator inspection return the currently observed container state. The last successful verification in a manifest is historical evidence.

## State and resource ownership

State is outside the checkout at `~/Library/Application Support/marrow-local` on macOS, `${XDG_STATE_HOME:-~/.local/state}/marrow-local` on Linux, or `%LOCALAPPDATA%\marrow-local` on Windows. POSIX directories and files are owner-only, with mode 0700 and 0600 respectively. Windows uses a user-specific inherited ACL under the private state directory. A local advisory file lock serializes owned lifecycle operations and borrowed browser verification, with lock release on process exit. State writes use atomic replacement.

The private `owned.json` ties a random instance ID to the canonical source checkout, Git revision, deployment configuration hash, Docker engine ID, port and setup checkpoint. Compose resources carry instance and configuration labels. Before a Compose mutation the launcher checks the registry and all reserved/namespaced containers, networks and volumes. A conflicting name, engine, label or checkout refuses mutation. Source migration or takeover requires an explicit future procedure. A completed migration job is reused. A failed startup keeps the same credentials and checkpoint, and a retry consults live resources before doing more work.

The isolated stack runs PostgreSQL 18.6, Redis 7.4, the existing one-shot migrator, the existing API and a single Realtime host, and a locked production Ghost Lap build served by Nginx. Health-gated ordering is PostgreSQL/Redis, migration, API/Realtime, gateway. Only the gateway's port is published, on IPv4 loopback. It forwards the actual guest, metadata, solo history and gameplay hub routes, preserving Host and Origin. It allows supported production shell navigation and replay deep links. The existing frontend entry dynamically imports a legacy test shell when special query switches are present. The built frontend may contain that chunk, while the gateway accepts only supported navigation queries at the app entry. No existing frontend source was changed.

Six independently generated 256-bit secrets stay in private `owned.json` and enter the Compose invocation through its child environment. These cover the database administrator, API, Realtime, Realtime solo, Redis and the shared identity master secret. Compose automatically loading a checkout dotenv file is disabled. The migrator applies repository migrations including its shared schema dependencies, and provisions the configured Ghost Lap roles. Only the API and Realtime roles needed for Ghost Lap are wired. PostgreSQL and Redis data stay in dedicated volumes. Local Docker administrators retain ordinary Docker-level access to services and configuration.

A borrowed manifest contains the checked source and image evidence, frontend URL and readiness data. It has no database configuration or secrets. The known Sands runtime needs a reachable frontend, compatible existing host entrypoints, its completed migration job, one healthy Realtime authority, loopback backend readiness and matching contracts. Functional acceptance supplies stronger evidence than the service names and HTTP probes. Missing OCI revision evidence is reported independently of functional compatibility. The launcher skips all provisioning and lifecycle mutations when borrowing.

## Installation and platform limits

Git, Python and local Docker are launcher prerequisites. Fresh also requires a Linux-container Docker daemon and Compose 2.24 or newer. Stage 02 uses a conservative 12 GiB free-space floor on both source and state filesystems when builds may run. This is a host check. Docker Desktop's guest filesystem may impose a different limit. Determine Desktop/Engine setup, daemon access, virtualization or restart needs through the platform's official setup, then rerun preflight. [macOS Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) · [Windows Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) · [Linux Docker Engine](https://docs.docker.com/engine/install/) · [Linux Compose plugin](https://docs.docker.com/compose/install/linux/) · [Python downloads](https://www.python.org/downloads/)

Application hosts and the frontend build run in containers. Running the prepared stack requires neither host .NET nor host Node. Functional browser acceptance needs host Node and an installed Playwright/browser pair. The runtime operations install no OS prerequisites. Use the separately authorized host preparation entry point for supported prerequisite installations. System browser opening uses `open` on macOS, `os.startfile` on Windows, and `xdg-open` with an active desktop on Linux. A clean-machine Docker build and platform execution are separate acceptance checks.

## Stage 03 interfaces

Use the platform entry with `--json` and propagate its exit code. Invoke executables with argument arrays and explicit timeouts. Selected commands take the path and authorization arguments stated above. Stage 03 can use these read-only mappings:

| Runtime MCP tool | Operation and output |
|---|---|
| `inspect_environment` | `discover` → `data.machine`, `data.candidates`, `data.supportedPaths` |
| `check_dependencies` | `preflight` → `data.machine.tools`, `missingPrerequisites`, `data.installation`, `recovery` |
| `check_ports` | `discover` for default availability or `preflight --path fresh --port PORT` for an explicit owned selection. The latter can return exit 6. |
| `inspect_stack` | `status` → `data.project`, `data.containers`, `data.storage`, `data.checkpoint`, ownership |
| `check_migrations` | `status` → `data.migration` and the migrator row. This checks completion evidence only. Per-migration schema attestation and queries are outside Stage 02. |
| `get_health_report` | `status` → `data.readiness`, `data.provenance`, and earlier observations on failure |
| `inspect_runtime_failure` | `status` for an explicit selection, or re-use the failed operation envelope. Forward only approved service fields, the checkpoint, `error` and `recovery`. Raw application/Docker logs and secret-bearing diagnostics are outside the contract. |
| `get_application_urls` | Successful `status` → `data.frontendUrl`. A verified browser request goes through the separately invoked `open` operation. |

The Playwright MCP and Sentinel can wrap `verify --allow-test-guest --json` with the selected runtime arguments. For narrowly scoped browser work with an already selected compatible runtime, reuse `node tests/E2E/marrow-local-ghostlap.mjs URL --allow-test-guest smoke` or replace `smoke` with `history`. It runs one fresh headless context on the real game with no web-server fixture. Set `MARROW_PLAYWRIGHT_MODULE` to a compatible installed module if it is outside the candidate. Set `MARROW_BROWSER_CHANNEL=chrome` to use installed Chrome where supported. Omit it for Playwright's installed Chromium. The verifier returns sanitized JSON on stdout and a nonzero exit on failure. The last completed stage and any created test original appear in evidence. No personal browser profile enters verification.

The read-only interface creates no guest or runtime state and needs no approval beyond explicit selected-runtime authorization. `verify` writes normal application records and needs isolated guest permission. `open` and a default `launch` request an ordinary system browser. Owned provisioning, stop, and restart require explicit lifecycle authorization. Stage 03 owns the MCP integration and its tool permission wiring.

Stage 06 adds a separate [prepared Revenant runtime](revenant.md) and [host preparation commands](platforms.md).
