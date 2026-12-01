# Register an external application

Use Python 3.10+ and Node 20+ with the shared toolkit dependencies. Pick an absolute canonical target path outside the toolkit and engine. Keep the same owner-private state directory for every operation on that target. Prepare shared dependencies as described in the [Power guide](power.md).

```sh
toolkit="/absolute/path/to/marrow-for-kiro"
engine="$toolkit"
target="/absolute/path/to/Your Application"
private="/absolute/path/to/private-state"
registrar="$toolkit/tools/adopt/marrow_register.py"

python3 -B "$registrar" plan --target "$target" --state-dir "$private" \
  --engine "$engine" --objective "Plan durable recording and exact restore for one aggregate."
python3 -B "$registrar" register --target "$target" --state-dir "$private" \
  --engine "$engine" --objective "Plan durable recording and exact restore for one aggregate."
python3 -B "$registrar" status --target "$target" --state-dir "$private"
cd "$target"
kiro-cli --v3 chat --trust-workspace
```

Use `/workflow run` to list recipes or `/workflow run marrow-adopt` to start the native plan. Workflows require `chat.enableWorkflows` on CLI 3.7.0. Use `/marrow-adopt` for guided independent sessions when Workflows are off. See the [workflow guide](workflow.md) for role inputs, spec viewing and deterministic acceptance.

Native specs go to the first unused `.kiro/specs/marrow-integration[-vN]` directory. The run retains its evidence under `.kiro/marrow-adopt/runs/<run-id>/`. Run the acceptance check from the same target after a distinct Auditor records its verdict.

```sh
python3 -B .kiro/marrow-toolkit/tools/adopt/marrow_adopt.py accept --run RUN_ID
```

## Optional local workspace protection

Marrow reads an optional `.marrow-workspace-policy.json` from the operating user's home directory. Keep it outside target workspaces and the toolkit. On POSIX, use an operator-owned regular file with owner-only permissions such as mode `0600`. On Windows, use an operator-only ACL. Native calls read the same file under the same OS user.

```json
{
  "protected": ["/absolute/path/to/Protected Project"],
  "readOnlyReferences": ["/absolute/path/to/Preserved Plans"]
}
```

Use canonical absolute paths that identify the directories themselves. Resolve symlinks before recording a root. A protected root, its descendants, and any target that contains it are unavailable for adoption and registration. Read-only references are also protected from those operations. The verifier can read an audited plan from a read-only reference, and can verify that reference itself only with an unregistered `plan-only` binding and separate private report state. A malformed policy stops the command. Target-owned configuration cannot override this file. Toolkit and engine root protection and explicit target selection also apply without a policy file.

After toolkit relocation, invoke the registrar from the new toolkit and supply `--engine` if its source is separate. `rebind` checks prior fingerprints and retains the registration ID. It can also repair a missing owned file or link. Rebind outside active adoption runs because their checks bind the prior configuration and source identity.

```sh
python3 -B "$registrar" rebind --target "$target" --state-dir "$private" --engine "$engine"
python3 -B "$registrar" recover --target "$target" --state-dir "$private"
python3 -B "$registrar" unregister --target "$target" --state-dir "$private"
```

Use `recover` after an interrupted mutation. It resumes the journaled operation, merges Marrow keys into the current MCP document, and stops at a conflicting live edit. Resolve that edit at the reported path or server key and rerun recovery. Unregister is scoped to verified owned records. A changed owned record blocks the removal and preserves the operator edit. Matching pre-existing files and entries are borrowed. Specs, run evidence and application source are outside the removal inventory. Native Power removal is a separate command.

The registrar and native commands were exercised on macOS. POSIX locking and link handling are designed for Linux as well. Windows command arrays avoid shell interpolation. Windows requires suitable ACLs for the private state directory and directory symlink support. Native Linux and Windows behavior awaits validation.
