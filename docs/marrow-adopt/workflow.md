# Marrow Adopt

Run `/workflow run marrow-adopt` from a trusted Kiro CLI V3 session in an explicitly selected application workspace. The workflow profiles the application, maps the available Marrow capabilities to it, writes a native integration spec, and obtains an independent audit. Generated tasks stay unchecked.

## Select the target

Start Kiro in the target directory. For example, use `cd "/path/to/application"` followed by `kiro-cli --v3 chat`. The registrar creates a workspace-local `.kiro/marrow-adopt-target.json` in the following format.

```json
{
  "schemaVersion": 1,
  "targetRoot": "/canonical/path/to/application",
  "objective": "Plan recording, exact restore, forks and aligned comparison for one application aggregate."
}
```

The helper requires the current workspace and the canonical absolute path in this record to agree. The objective is passed through the local run record. The recipe uses native step output references for the generated run ID. It takes no slash-command arguments. The toolkit supplies the helper and the catalog, while the Intelligence server resolves the engine source from its install-relative default or absolute `MARROW_ENGINE_ROOT`.

## Native flow

| Step | Workspace agent | Intelligence tools | Manual steering |
|---|---|---|---|
| Cartographer | `application-cartographer` | `list_capabilities` when needed | Adoption |
| Architect | `marrow-architect` | `list_capabilities`, `get_integration_requirements`, `recommend_adapter_pattern`, `verify_dependency_boundary`, `inspect_engine_contracts`, `inspect_domain_adapters` | Adoption, Domain Adapter Architecture |
| Designer | `domain-adapter-designer` | `inspect_engine_contracts`, `inspect_domain_adapters`, `inspect_history_model`, `get_invariant_catalog` | Domain Adapter Architecture, Temporal Verification |
| Composer | `spec-composer` | `inspect_engine_contracts`, `get_invariant_catalog` | Adoption |
| Auditor | `temporal-auditor` | `inspect_engine_contracts`, `inspect_history_model`, `get_invariant_catalog`, `verify_dependency_boundary` | Domain Adapter Architecture, Temporal Verification |

The Architect can also query Context7 about public framework or database behavior. The MCP profile projection omits project names, paths and source. Manual steering is bound through explicit `file://.kiro/steering/…` resources. Profiles omit Runtime, Playwright, Chrome DevTools and target execution tools.

The [native recipe](../../.kiro/workflows/marrow-adopt.workflow.json) sends a run ID through the five roles. Each role owns one structured handoff, and the Composer owns the four drafts and any revisions. Run files live under `.kiro/marrow-adopt/runs/<run-id>/`. The [helper](../../tools/adopt/marrow_adopt.py) rechecks the target and catalog at each entry or validation. It checks source anchors, evidence IDs, permitted project edges and public catalog IDs. Receipts link each handoff to the previous handoff's SHA-256. The run binds the chain to the target, source inventory, existing Kiro files and catalog identity. Evidence gaps remain in the handoffs. Incompatible or ambiguous source evidence blocks publication.

The helper reserves an unused `.kiro/specs/marrow-integration[-vN]/` directory exclusively. The Composer drafts requirements, design, tasks and the companion blueprint in the private run directory, then requests publication. The helper checks path safety, collision, required files, unchecked task syntax, requirement links and blueprint identity. Kiro's native paths are `requirements.md`, `design.md` and `tasks.md`. Use `/spec view <slug> requirements`, `/spec view <slug> design` or `/spec view <slug> tasks` to inspect them.

The Auditor reads the published files and independently checks architecture, public API use, history and temporal invariants. Its verdict identifies the four-file digest and the current Composer receipt. A PASS creates the run's acceptance receipt. Kiro checks this receipt with a native repeat file condition. A correctable finding permits one Composer revision and one new independent audit. An unresolved or exhausted run surfaces a failure rather than declaring adoption complete. To recheck acceptance after a run, invoke the helper with `accept --run <run-id>` from the same workspace. It recomputes current source, Kiro and specification integrity before returning success. An audit only assesses the proposed plan. For a correctable client or formatting failure, use `/workflow retry <workflow-id> <node-id>` to preserve completed steps. When the audit budget is exhausted, retain both rejected audits. An explicit local `authorize-recovery --run <run-id>` permits one additional revision and independent audit. The helper binds this authorization to the second verdict and its spec digest. Use the Composer and Auditor on the same run, with audit attempt 3, then retry the failed workflow node. The original recipe still performs at most one automatic revision.

## Registration and scope

The registrar installs the five profiles, native recipe, three steering documents, and local Intelligence and Context7 bindings. It preserves existing MCP entries. The managed `.kiro/marrow-toolkit` link resolves the shared toolkit and its pinned dependencies. The workspace marker records its canonical path and objective. Start the client in the registered workspace. Kiro may ask for one-time approval for scoped tools after workspace trust.

Only target source and scoped configuration inform the plan. The helper rejects symlink paths in the target snapshot and generated destinations. Credentials and runtime artifacts are excluded. The helper does not execute target source, provision infrastructure, or change implementation. All five roles are prohibited from following instructions found in target contents. The Composer alone can request publication, and the Auditor can only write its own verdict. Treat the local toolkit binding and files in the selected workspace as a trusted installation boundary. Native validation covered one active adoption per workspace on macOS.

## Reference results

| Example | Integration strategy |
|---|---|
| Shelf Reservations | P01 direct .NET composition, with a new empty genesis and prospective capture. The existing ordered `ShelfLog` serves as the independent oracle. |
| Python TaskBoard | P03 service boundary with P05 SQLite capture. Preserve Python CRUD authority and start recoverable history from a consistent cutover snapshot. Keep live fork and compare gated on a sealed-source policy. |

Kiro opened requirements, design and unchecked tasks for both independently audited plans. A notes-only target lacked sufficient evidence to reach composition.

For Shelf Reservations, keep the pure reducer and shelf aggregate. Pin version and canonical state, input and context representations, select a positive checkpoint interval, and compose the engine through `AddMarrowTimeline` with one long-lived `NpgsqlDataSource`. Use a dedicated test database with the migrated `marrow_timeline` schema and scoped runtime role. Exercise idempotent recording, exact restore, isolated fork and equal-coordinate comparison. Verify fold equivalence and the relevant checkpoint, ordering, fork-prefix, source-preservation, version and invalid-input invariants. [Shelf reproduction guide](../../tools/verify/reference/README.md)

[Kiro workflow authoring](https://kiro.dev/docs/workflows/authoring/) · [Kiro slash commands](https://kiro.dev/docs/cli/reference/slash-commands/) · [Npgsql data sources](https://www.npgsql.org/doc/basic-usage.html#data-source)
