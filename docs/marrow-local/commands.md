# Marrow launch commands

| Application | Native Kiro Workflow | Named Kiro Skill | Verification |
|---|---|---|---|
| Ghost Lap | `/workflow run ghostlap-launch` | `/ghostlap-launch` | Isolated menu and short server-authoritative movement |
| Revenant | `/workflow run revenant-launch` | `/revenant-launch` | Isolated prepared Control Tower, Rewind comparison and supporting screens |

Run these from the toolkit checkout. Start a fresh Kiro session after changing runtime prerequisites or preparing the pinned MCP packages. Workflows and Skills use the same run state, scoped browser binding and final opener. The native workflow adds hook receipts and workflow completion artifacts. Skills load from `.kiro/skills/<name>/SKILL.md` and execute the available tools directly. Both paths keep explicit scoped authorization for the runtime and test interaction.

The shared helper is `tools/bootstrap/ghostlap_workflow.py`. The name is historical. Its `discover --application ghostlap|revenant` creates the application-bound launch run. Each subsequent step accepts its exact run ID. Use `tools/bootstrap/marrow-local.sh workflow` or `./tools/bootstrap/MarrowLocal.ps1 workflow` for terminal use.

[Ghost Lap owned lifecycle](runtime.md) · [Revenant owned lifecycle](revenant.md) · [Platform preparation](platforms.md)

## Test without Kiro

Run from the checkout root with Python 3.10+ on PATH. On Windows use `./tools/bootstrap/MarrowLocal.ps1` in PowerShell 7 with the same arguments. Use the platform checks above to prepare prerequisites when needed.

### Ghost Lap

Use an explicitly authorized compatible running stack, discovered with `tools/bootstrap/marrow-local.sh discover --json`. Substitute the actual project and loopback URL. The smoke test creates an isolated test guest and checks authoritative movement.

```sh
tools/bootstrap/marrow-local.sh status --path borrowed --project PROJECT --url URL --allow-borrow --json
npm --prefix tools/marrow-runtime-mcp run prepare-local
tools/bootstrap/marrow-local.sh launch --path borrowed --project PROJECT --url URL \
  --allow-borrow --allow-test-guest --json
```

For an owned fresh installation, first run `tools/bootstrap/marrow-local.sh plan --path fresh --port 5280 --json`. This requires a local Linux-container Docker daemon, Compose 2.24+ and at least 12 GiB of free space for builds. With explicit provisioning and test-guest permission, run `tools/bootstrap/marrow-local.sh launch --path fresh --port 5280 --allow-provision --allow-test-guest --json`. The expected fresh URL is `http://localhost:5280/`. Inspect the reported URL and result. The owned lifecycle and recovery rules are in the [runtime contract](runtime.md). Fresh Docker provisioning still needs a clean-machine acceptance run.

### Prepared Revenant

Check for the already running owned server with `tools/bootstrap/marrow-local.sh revenant-runtime status --path prepared` and open the reported URL. To start it when unavailable, use Node 24 LTS or Node 22.18+ within the 22 line with npm. If the application lacks both compatible prepared output and its locked web dependencies, run `npm --prefix web ci` with installation approval. With consent to serve the prepared demo and exercise it, run the existing preparation and readiness steps.

```sh
tools/bootstrap/marrow-local.sh workflow discover --application revenant
# Set RUN_ID to data.runId from discovery.
tools/bootstrap/marrow-local.sh workflow authorize "$RUN_ID" --path prepared --consent serve-and-test
tools/bootstrap/marrow-local.sh workflow prepare "$RUN_ID"
tools/bootstrap/marrow-local.sh workflow ready "$RUN_ID"
tools/bootstrap/marrow-local.sh workflow runtime-url "$RUN_ID"
```

Stop on a nonzero exit and use the command's recovery field. Preparation can install the pinned toolkit packages if they are absent. Open the returned `data.runtime.url` manually for browser testing. The preferred URL is `http://127.0.0.1:5281/?view=r8&demo=1`. The automated launch and system opener have their own isolated functional gate. The [prepared runtime contract](revenant.md) describes lifecycle and the synthetic browser scenario.

The [Shelf verification fixture](../../tools/verify/reference/README.md) provides a local test command for the shipped Marrow integration, including a pure profile that needs neither Kiro nor PostgreSQL.
