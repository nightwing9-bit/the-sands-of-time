# Marrow Local MCP integration

## Preparation and activation

The shared toolkit lives in `tools/marrow-runtime-mcp`. It uses Node.js 20+, official TypeScript SDK v1 `@modelcontextprotocol/sdk@1.32.2`, `zod@4.6.7`, and Microsoft's `@playwright/mcp@0.0.86`. Microsoft pins Playwright and Playwright Core to `1.66.0-alpha-2026-11-18` in this release. The lockfile shares that Playwright copy with the deterministic verifier. The v1 SDK supplies stdio and schema-aware tools without a TypeScript build. Python 3.10+ remains the Stage 02 runtime implementation. Both MCP servers communicate over stdio.

From the checkout root, prepare the toolkit after authorizing the package install.

```bash
npm --prefix tools/marrow-runtime-mcp run prepare-local
```

The helper checks pinned package versions, skips a ready installation, and otherwise runs `npm ci --ignore-scripts --no-audit --no-fund` in the toolkit with browser downloads disabled. Generated packages are ignored by the existing `node_modules` rule. Future Marrow MCP servers can use the same package directory and SDK.

Kiro 3.7.0 resolves the workspace `.kiro/settings/mcp.json` commands from the checkout root. The `marrow-runtime` and `playwright` entries use `command: node` with `args: ["tools/marrow-runtime-mcp/launch.mjs", "runtime"]` or the same path with `"workflow-playwright"`. Both have `disabled: false` and empty `autoApprove`. Playwright also filters out code evaluation, files, raw network and console output, storage state, screenshot and install tools. Context7 retains its enabled configuration and Chrome DevTools retains its disabled configuration.

Start Kiro from the checkout root. Native discovery can run before preparing the packages. Leave `--require-mcp-startup` off during discovery so a failed local server is nonfatal. Start a new V3 chat after preparation or an environment change. `kiro-cli mcp list` and `mcp status --name SERVER` report configuration. A live tool load and call establish the connection. Missing Node is a launch prerequisite. Missing packages report the preparation command on stderr. Runtime MCP can initialize without Python and reports `PYTHON_REQUIRED` on calls until an interpreter is available. `MARROW_PYTHON` is an optional operator-supplied interpreter override. Bootstrap resolves relative to its own source, supports spaces in paths, and runs with fixed argument arrays.

The current workspace Playwright entry discovers its tool catalog at startup. `bind_launch_run` reads the authorized Ghost Lap or Revenant run and binds the exact URL and current runtime identity. Launch workflows and Skills need no target export. The legacy standalone launcher mode `playwright` remains available for a manually scoped Ghost Lap probe with `MARROW_GHOSTLAP_URL`.

The scoped connection selects an installed managed Chromium, Chrome, Chromium or Edge executable, or the explicit absolute `MARROW_BROWSER_EXECUTABLE` override. It uses a headless isolated context, blocked service workers, a single allowed origin and temporary output. Ghost Lap exposes only the observed menu path and close. Revenant uses one fixed prepared browser scenario and retains only sanitized evidence. Both paths close the official connection on completion. See [the browser recipe](revenant.md) for the Revenant assertions.

Stage 03 exercised macOS arm64, Node 24.12.0, npm 11.6.2, Python 3.14.2, Compose 5.5.1, Kiro CLI 3.7.0 and installed Google Chrome 158.0.8127.88. Linux and Windows have interpreter and browser selection paths and await execution. Fresh provisioning remains outside this stage.

## Runtime MCP contract

`marrow-runtime` server version `0.1.0` exposes exactly eight tools. Input objects reject extra keys. The shared `target` is one of:

- `{"path":"fresh"}` for the instance positively identified by the Stage 02 state registry and Compose resource labels.
- `{"path":"borrowed","project":"NAME","url":"http://localhost:PORT/","allowBorrow":true}` for a known authorized runtime. `project` matches `^[a-z0-9][a-z0-9_-]{0,62}$`. The URL accepts only an HTTP root at `localhost` or `127.0.0.1` with an explicit integer port from 1024 to 65535. The boolean is optional in the schema so a missing or false authorization returns the Stage 02 refusal. A discovery result is never borrowing authorization.

| Tool | Input | Stage 02 operation | Evidence and failure | Suggested consumer |
|---|---|---|---|---|
| `inspect_environment` | `{}` | `discover --json` | OS/architecture/storage, dependency flags, relevant Compose candidates, supported paths and the default port. A metadata failure retains approved partial fields. | Scout |
| `check_dependencies` | `{}` | `preflight --json` | Base required tools, separate fresh and browser requirements, Python and Compose versions where available, manual authorization and official install docs. Base prereqs can pass while fresh remains unavailable. | Scout, Provisioner |
| `check_ports` | `{}` or `{"port": integer}` (1024–65535) | `discover --json`, with `--path fresh --port PORT` for an explicit port | Reports a loopback bind observation. Default is 5280. `available: false` identifies a conflict or otherwise unavailable bind. The probe creates no listener and reserves no port. | Scout, Provisioner |
| `inspect_stack` | `{"target": target}` | `status --json` plus selection args | Project, ownership, known service/container/image IDs and states, checkpoint, lifecycle, readiness and provenance. An unrelated project is refused and its metadata withheld. | Runtime |
| `check_migrations` | `{"target": target}` | `status --json` plus selection args | Observed migrator exit and persisted owned checkpoint if available, contract/readiness evidence, recorder authentication gate, and `perMigrationAttestation: unverified`. | Runtime |
| `get_health_report` | `{"target": target}` | `status --json` plus selection args | Live frontend, contracts and backend dependencies, provenance, and a previous functional timestamp/binding if available. `gameplayExecuted` is false. | Runtime, Sentinel |
| `inspect_runtime_failure` | Exactly one of `{"target": target}` or `{"failureCode": CODE}` | `status --json` plus selection args, or local lookup of a supported Stage 02 failure code | `live_status` for a selected probe, `supplied_code` for a user-supplied code. Uses known failure codes and an owned checkpoint if present. | Provisioner, Runtime |
| `get_application_urls` | `{"target": target}` or `{"application":"revenant","runId":"…"}` | Ghost Lap status or current-run Revenant URL lookup | Returns the authorized frontend URL and current readiness. Revenant rechecks that the run, prepared frontend and runtime identity still match. | Runtime, Launcher |

Borrowed selection translates to `--path borrowed --project NAME --url URL` and includes `--allow-borrow` only when the boolean is true. Fresh selection translates to `--path fresh`. All eight tools are read-only for infrastructure. The adapter validates all inputs and accepts only `discover`, `preflight` and `status`. Failure-code input accepts the codes listed in `runtime-manifest.schema.json#/$defs/result` that denote a failure, including `BUSY`, `PROVISION_FAILED` and `VERIFICATION_FAILED`. Treat supplied codes as diagnosis requests, not as new observations.

Runtime replies carry the same compact JSON as MCP `structuredContent` and as text for Kiro. The version 1 shape includes `tool`, `operation`, `ok`, `code`, `path`, `ownership`, `data`, `missingPrerequisites` and `error`. Check `ok` and `code` before consuming evidence. The adapter checks the bootstrap envelope, operation identity and exit status and projects a field allowlist. It uses fixed diagnostic text, limits output to 256 KiB per child stream, and allows 45 seconds for an operation. Process errors and invalid JSON become structured MCP errors. Invalid input is rejected by the MCP tool schema. Raw stderr, Docker logs, state paths, credentials, and arbitrary caller strings are excluded. Kiro enforces named-tool consent independently of explicit borrowed authorization.

Borrowed readiness shows a successful one-shot migrator, reachable contracts and the unauthenticated recorder gate. Per-migration application and image revision attestation are independent. Historical functional evidence includes its UTC timestamp and whether the recorded frontend fingerprint and container instances match the current selection. Use `verify` for a current acceptance gate.

## Stage 04 Sentinel and permissions

The minimum official Playwright tool set is `browser_navigate`, `browser_snapshot`, `browser_click`, `browser_wait_for` and `browser_close`. Add `browser_press_key` only for a specific input check. Runtime and browser permissions are independent. Use per-tool selectors such as `@marrow-runtime/get_health_report` and `@playwright/browser_snapshot`.

The existing deterministic gate uses a disposable browser and requires explicit test-guest permission. It resolves Playwright from `MARROW_PLAYWRIGHT_MODULE` when supplied, otherwise from an existing compatible local installation, then from the toolkit. `MARROW_BROWSER_CHANNEL=chrome` reuses installed Chrome. Without a channel the verifier uses its selected Playwright package's installed managed browser. This Stage 02 verifier has its own browser selection and a separate context from browser MCP.

```bash
MARROW_BROWSER_CHANNEL=chrome tools/bootstrap/marrow-local.sh verify \
  --path borrowed --project PROJECT --url http://localhost:PORT/ \
  --allow-borrow --allow-test-guest --json
```

The deterministic command must exit zero with `ok: true`, `code: VERIFIED` and `data.verification.ok: true` plus `step: complete`. Preserve the successful current-run result and application URL. On failure, return the exit code, Stage 02 failure code and sanitized step. The command records a private verification timestamp and runtime binding, which `open` requires to be no older than 15 minutes. The direct Node verifier is also available as `node tests/E2E/marrow-local-ghostlap.mjs URL --allow-test-guest smoke`, but only the Stage 02 `verify` wrapper persists the evidence required by `open`. Use `--complete-history` through the wrapper for opt-in save, reopen and seek acceptance.

| Agent | Deterministic operation and minimum tools | Permission and structured handoff |
|---|---|---|
| `marrow-scout` | Native `discover --json` and `preflight --json` first. Once ready, optionally use `inspect_environment`, `check_dependencies` and `check_ports`. | Read-only. Hand off supported paths, prerequisites, candidates, requested explicit borrow authorization and free/occupied port evidence. Runtime MCP and Node are optional for initial discovery. |
| `marrow-provisioner` | `plan --json` for the chosen path. Fresh may use `launch --prepare-only --allow-provision --json` after specific approval. Toolkit preparation uses `prepare-local`. Optionally use `check_dependencies`, `check_ports` and `inspect_runtime_failure`. | Exact shell entries and approved lifecycle arguments. Require adequate disk, compatible Docker/Compose and owner permission for fresh. Hand off selected target, plan/current checkpoint and actionable failure if present. No browser MCP needed. |
| `marrow-runtime` | `status --json` or `inspect_stack`, `check_migrations`, `get_health_report`, `get_application_urls` and optional `inspect_runtime_failure`. | Read-only and explicit borrowed authorization. Hand off ownership, URL, live readiness, migrations, provenance and historical verification identity. |
| `ghostlap-sentinel` | `get_application_urls` and `get_health_report`, then the scoped browser inspection tools above and Stage 02 `verify --allow-test-guest --json`. | Bind navigation to a verified URL. Confirm rendered menu and child screen, close the MCP browser, then use the deterministic gate for fresh authoritative movement. Require permission for an isolated guest and normal test application records. Hand off pass/fail, target, URL, and current-run verification with step and code. |
| `ghostlap-launcher` | Optionally recheck `get_application_urls`. Invoke Stage 02 `open --json` for the same verified selection. | Read current-run Sentinel evidence and authorize ordinary browser opening only after acceptance. Pass through `data.browser`, verified URL and failure status. No Playwright tool needed. |

Official references. [TypeScript SDK v1](https://github.com/modelcontextprotocol/typescript-sdk/tree/v1.x) · [Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [Microsoft Playwright MCP](https://github.com/microsoft/playwright-mcp) · [Kiro MCP configuration](https://kiro.dev/docs/mcp/configuration/) · [Kiro CLI headless](https://kiro.dev/docs/cli/headless/) · [Kiro agent configuration](https://kiro.dev/docs/custom-agents/configuration-reference/)
