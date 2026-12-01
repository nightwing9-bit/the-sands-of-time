# Native Ghost Lap launch hooks

Kiro CLI 3.7.0 V3 loads five inline command hooks with the launch profiles. Start a trusted toolkit session with `kiro-cli chat` and run `/workflow run ghostlap-launch`. Scout discovers candidates, Provisioner records consent and prepares the pinned tools, Runtime checks readiness and consults Runtime MCP, Sentinel independently checks the browser and authoritative gameplay, and Launcher requests the system opener.

| Hook | Event and matcher | Profile under `.kiro/agents/` | Operation | Success | Failure |
|---|---|---|---|---|---|
| `marrow-environment-discovery` | `SessionStart`, no matcher | `marrow-scout.json` | Reuses bootstrap discovery and checks the installed MCP versions | Reports platform, tools, storage and paths. Scout can reuse the inventory by session ID. | Advisory. Scout can run ordinary discovery. Install Python 3 if the command cannot start. |
| `marrow-installation-preflight` | `PreToolUse`, `shell` | `marrow-provisioner.json` | Dry-checks `authorize` and checks authorization, selected runtime ownership and tooling before `prepare RUN_ID --kiro-hooks` | Records eligibility. The underlying command still goes through Kiro permissions. | Exit 2, with an actionable reason on stderr. |
| `marrow-dependency-verification` | `PostToolUse`, `shell` | `marrow-provisioner.json` | Matches the successful prepare result to private state and independently checks local pinned versions | Records reuse or installation and publishes a per-run receipt. | Reports to Kiro and withholds the receipt. The profile and next helper enforce the verdict. |
| `marrow-runtime-readiness` | `PostToolUse`, `shell` | `marrow-runtime.json` | Checks the `ready RUN_ID` result against fresh private state, selected identity, frontend, contracts, dependencies and migration-job status | Records the authorized URL and publishes a per-run receipt. | Reports to Kiro and withholds the receipt. Runtime and browser binding enforce readiness. |
| `ghostlap-launch-completion-gate` | `PreToolUse`, `shell` | `ghostlap-launcher.json` | Calls the production acceptance function before the exact `open RUN_ID` command | Records accepted current readiness and Sentinel evidence. The opener revalidates in its own transaction. | Exit 2 with the refusal on stderr. Launcher stops without substituting another opener. |

The runtime helper and MCP calls remain responsible for their own checks. H04 consumes their local readiness boundary without repeating the HTTP probes. Borrowed image revision and migration-by-migration attestation remain unverified. The completed migration job and recorder route are readiness evidence. Sentinel supplies the independent current-run gameplay evidence.

## Native event and private state

The installed client sends JSON to the command on stdin. The observed fields are `hook_event_name`, `cwd` and `session_id`. Tool events include `tool_name` and `tool_input`. The observed macOS tool was `execute_bash`, with shell input fields `command`, `cwd`, `description`, `run_in_background` and `timeout`. Post-tool events add a `tool_response` string. For a successful shell operation it contains an `Output:` section and an `Exit Code: 0` footer. Agent names were absent in these payloads. Inline configuration supplies the scope. Kiro documents `execute_pwsh` as a shell tool ID and `mcp_<server>_<tool>` as the form of internal MCP IDs. The production hooks match shell IDs only. [Kiro hook triggers](https://kiro.dev/docs/hooks/types/)

[`tools/bootstrap/marrow_hooks.py`](../../tools/bootstrap/marrow_hooks.py) validates the event type, checkout, foreground shell input and whole command shape. The handler never evaluates the payload as a command. It ignores irrelevant commands in Provisioner and Runtime. Launcher shell calls must match the guarded opener. Hooks run as native local commands, outside the agent tool loop. The independent launcher guard remains effective for direct calls.

H01 starts before a launch record exists. It records a discovery snapshot under the native Scout session ID in the existing private checkout-specific launch directory. Scout can pass that exact ID to `discover --scout-session` within 60 seconds. The helper creates a distinct launch ID and records which Scout snapshot it consumed. It falls back to ordinary discovery after cache expiry or loss.

The prepare and ready helpers each emit a random attempt ID after success. H03 and H04 match the native shell result to that ID and the corresponding private run under its existing lock, checking a 120-second freshness window. Re-execution invalidates the corresponding prior verdict and receipt. The workflow agents read only their exact receipts under the ignored `tools/bootstrap/.launch-output/` directory. The private state is the source of truth for downstream readiness and browser binding. Existing direct helper runs can continue without the native opt-in.

The private `hook-events.json` keeps the latest 64 applicable events. `hook-discovery.json` keeps the latest 12 Scout snapshots. Each event records timestamp, hook, trigger, duration, outcome, observed shell tool, session and run IDs as applicable, plus a short projected verdict or actionable reason. Work uses the toolkit's owner-private directory, locks and atomic state writes. The evidence excludes tool payloads, credentials, raw prompts, arbitrary shell strings and application records.

Pre-tool success exits zero with no output. A modeled refusal exits 2 with stderr, which Kiro uses to block the call. H01 and the post-tool checks emit compact JSON on success. In the installed workflow child, native post-tool output did not reliably reach agent context. The receipts make that handoff explicit. Post-tool errors exit 1 and are advisory to Kiro. The configured timeouts are 25 seconds each for H01 and H02, 15 for H03, 10 for H04 and 45 for H05. Timeouts bound the native command. The independent opener guard and missing-receipt checks remain in effect if a hook times out. [Profile-scoped hooks](https://kiro.dev/docs/custom-agents/configuration-reference/) · [Command action and timeout](https://kiro.dev/docs/hooks/actions/)

## Permissions and portability

The hooks grant no tool permission. The parent session policy and profile policy both apply to workflow tools. Borrowing and isolated guest testing still require explicit authorization. H01 avoids duplicate machine discovery on a fresh hit while keeping the Scout's remaining URL probes. The original three standalone hooks retain their existing settings. [Kiro permission evaluation](https://kiro.dev/docs/permissions/)

Kiro invokes the Python hook handler through the small `marrow-hook.mjs` interpreter resolver. It preserves hook stdin, stdout and exit status. It checks Python 3.10+ on the developer machine and accepts the bounded Windows `py -3` and `python` shell forms. Linux and Windows native execution and fresh provisioning remain unverified.

## Native acceptance on macOS

On macOS, the native workflow reused a borrowed runtime and verified server-authoritative movement in an isolated browser context before requesting the opener. A native launcher call without Sentinel evidence was blocked by H05 with exit 2. A direct helper call refused the same evidence with exit 5. Both left the runtime available. H02 blocked preparation of an unapproved run with exit 2 and left the run at `DISCOVERED` without a preparation receipt.

## Application-aware verdicts

H01 remains a generic session-start inventory hook. Its Ghost Lap discovery cache is only consumed by a Ghost Lap run. H02 checks application-specific authorization and preparation requirements. H03 verifies pinned packages and, on the owned Revenant path, the compatible prepared build. H04 verifies current static Revenant readiness without applying Ghost Lap migration or route assertions. H05 uses the shared application-specific guarded opener acceptance. The original five hooks keep their names, scopes, receipts and exit-code behavior.
