# Portable adoption registration contract v1

The entry point is `tools/adopt/marrow_register.py`. Supply `--target` and `--state-dir` as absolute canonical paths. `--toolkit` defaults to the script installation. Use `--engine` for a separate reviewed source checkout. Initial `plan` and `register` require `--objective`. Subsequent operations can read the stored objective. Changing the objective, toolkit or engine requires `rebind`.

| Command | Successful outcome | Effect |
|---|---|---|
| `plan` | `planned` | Compute inventory and conflicts without writing |
| `register` | `registered` or `unchanged` | Add assets and write ownership state |
| `status` | `registered` or `unregistered` | Validate current installed resources and owned or borrowed records |
| `rebind` | `rebound` or `unchanged` | Refresh validated bindings and repair absent owned assets |
| `recover` | `recovered` or `unchanged` | Resume an interrupted operation |
| `unregister` | `unregistered` or `unchanged` | Remove verified owned records |

Exit 0 returns JSON containing `ok`, `schemaVersion`, `outcome`, `target` and `stateDirectory`. Operations that inspect or change a registration can include `registration`, `installation`, the `resources` inventory, or the `changes.files` and `changes.servers` name lists. Recovery includes the recovered `operation`. Exit 2 denotes argument usage, exit 3 conflicts or a pending transaction, and exit 4 validation, inaccessible resources or I/O failure. Structured errors contain `ok:false`, `schemaVersion:1` and `error`.

## Identity and ownership

The target identity combines canonical path, device and directory inode. The registrar rejects toolkit, engine, protected roots and ambiguous destination symlinks. The installation identity records toolkit version 0.1.0, canonical toolkit and engine roots, and catalog SHA-256. Moving or replacing the target creates a different identity. The same private state location should be used until removal completes.

The manifest lives at `<state-dir>/<SHA-256 of filesystem-encoded target path>/manifest.json`. It records a 32-hex registration ID, lifecycle timestamps and rebind count, objective, former MCP document and server-container presence, and per-resource kind, ownership and SHA-256. See the [manifest schema](../../tools/adopt/registration-manifest.schema.json). Raw regular-file bytes and symlink destinations are hashed. Server entries are hashed as sorted compact UTF-8 JSON. Matching operator-owned assets remain borrowed, including compatible pre-existing MCP entries with an identical value. An unowned toolkit link requires operator resolution. The private records hold only Marrow-managed payloads and fingerprints. Unrelated MCP values remain in the workspace.

Before changing a target, the registrar checks all paths and merge keys and writes an owner-private transaction journal. POSIX mutations take an exclusive lock on the target directory inode. The Windows code uses a lock in the selected private state directory. File replacement is atomic per path where supported. The transaction becomes clean when all owned results have been checked and the manifest has been published. Recovery compares live resources against the before or after fingerprint and resumes from the current version. It reapplies only owned MCP keys to the current document. Cooperating registrar processes serialize and arbitrary editor changes are checked at merge boundaries. Managed writes may reformat the MCP document and preserve unrelated values and keys. Empty directories can remain after removal.

## Asset and engine bindings

`ASSETS` extends `BASE_ASSETS` in the registrar. V1 includes copies of the five Stage 08 agent profiles, `marrow-adopt.workflow.json`, three manual steering documents and `.kiro/skills/marrow-adopt/SKILL.md`. A generated target marker records the selected objective and installation paths. One managed symlink, `.kiro/marrow-toolkit`, keeps the exact helper command and its permission patterns from Stage 08. The helper binds the validated toolkit, engine path and catalog identity to a portable run. Legacy Stage 08 markers retain their existing engine lookup semantics.

The workspace MCP merge uses exact IDs `marrow-intelligence` and `Context7`. Only the Intelligence launcher and explicit engine environment are transformed. The profiles and recipe are copied byte-for-byte, retaining include flags, resource paths, permissions, stage order, bounded revisions and the final `accepted.json` gate. Intake, publication, spec digest computation and independent acceptance all use the canonical helper. The Power materializer uses the same launcher and a separately managed Kiro Power route. See the [Power guide](power.md).

To extend registration, append canonical workspace paths to `ASSETS` and add any new merge keys explicitly. Preserve the v1 minimum inventory and test an extension against live registrations, borrowed files and an interrupted operation. Additive inventory can be installed with `register` without taking ownership of matching operator resources. Use `rebind` for a change to already owned bindings. Update the schema and supply a migration if ownership rules or the manifest format change.

Native automated subagent delegation with Workflows disabled remains provisional. The supported operator-assisted pathway starts each registered agent in a fresh standalone Kiro session and retains the same helper acceptance gate.
