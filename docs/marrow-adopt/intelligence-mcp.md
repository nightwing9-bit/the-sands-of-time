# Marrow Intelligence MCP

`marrow-intelligence@0.1.0` exposes Stage 07 engine knowledge via local stdio. It shares the Runtime MCP's existing Node 20+ toolkit package, SDK 1.32.2, Zod 4.6.7 and lockfile. Workspace configuration launches `node tools/marrow-runtime-mcp/launch.mjs intelligence`. The launcher checks installed pins and reports preparation on stderr if dependencies are missing. Startup performs no installation.

From the checkout root:

```sh
npm --prefix tools/marrow-runtime-mcp run prepare-local
node tools/marrow-runtime-mcp/intelligence/catalog-validation.mjs
node --test tools/marrow-runtime-mcp/intelligence/tests/intelligence.test.mjs
node --test tools/marrow-runtime-mcp/tests/*.test.mjs
kiro-cli chat --v3
```

Preparation reuses a ready installation. A fresh toolkit installation requires the existing explicit preparation step. In an ordinary Kiro session, use `/mcp` to check for eight running Intelligence tools and load the exact tool selector on demand. Project launch profiles exclude workspace MCP configuration, so they retain their existing explicit selections. The workspace entry has empty automatic approvals.

To use another caller directory, invoke the launcher by absolute path with `intelligence` as a separate argument. The default source root is relative to the installed server files. When source resides separately, set the operator-controlled `MARROW_ENGINE_ROOT` to the absolute engine root. Quote paths with spaces. The root must contain the solution, SDK pin and Timeline project and carry every fingerprinted evidence file. Stage 09 will package the entry point, launcher, preparation files and lockfile, Intelligence modules and catalog, exact evidence tree, adoption docs and steering. The Stage 07 workspace registration is checkout-local.

## Tool schemas

Objects reject extra fields. Catalog selectors contain 1–64 ASCII letters, digits, dots, underscores or hyphens and start alphanumerically. Pages default to four results at offset zero, with `limit` 1–6 and `offset` 0–99. `nextOffset` is null at the end.

| Tool | Fields | Result |
|---|---|---|
| `list_capabilities` | Optional `id`, `category`, `domain`, `offset`, `limit` | Implemented behavior, preconditions, examples, tests and unsupported boundaries. Categories include history, branching, comparison, versioning, persistence and boundary. |
| `inspect_engine_contracts` | Optional `id`, `category`, `offset`, `limit` | Declaration excerpts, namespaces, projects, visibility, behavior and test anchors. Categories are lifecycle, history, adapter and persistence. |
| `inspect_domain_adapters` | Optional `domain` of `ghost-lap`, `revenant`, `both` (default) | Actual domain state, ordering, persistence, engine invocation and comparison. |
| `get_integration_requirements` | Target profile projection below | Conditional prerequisites, required contracts and projects, missing evidence, conflicts and options. |
| `inspect_history_model` | Optional `topic` of `ordering`, `restore`, `branching`, `comparison`, `versioning`, `invalid`, `coordinates` | Core semantics and domain coordinates with source/test references. Omission gives an overview. |
| `get_invariant_catalog` | Optional `id`, `scope`, `offset`, `limit` | Preconditions, outcomes, generators and test anchors. Scopes are core, history, checkpoints, branching, comparison, ghost-lap, revenant and integration. |
| `recommend_adapter_pattern` | Target profile projection below | Primary and applicable patterns, required work, gaps and invariant IDs. |
| `verify_dependency_boundary` | Required `mode`, `components`. Optional `references` | Compare selected projects and declared direct edges to actual references. Reports recognized, transitive, unnecessary, missing, conflicts, unknown count and verdict. |

Target projection accepts optional `language` (csharp/javascript/typescript/python/other/unknown), `backend` (dotnet/non-dotnet/none/unknown), `framework` (selector such as net10.0), `frontend` (react/other/none/unknown), `history` (ordered/partial/none/unknown), `state` (event-sourced/mutable-crud/simulation/other/unknown), `persistence` (postgres/other/none/unknown), `versions` (pinned/unpinned/unknown) and `features` (one to five of record/restore/replay/fork/compare).

Dependency proposals use `mode` of contracts-only/shipped-engine/proposed-service/native-binding, `components` of 1–10 project IDs, and at most 16 `references` with strict `{from,to}` selector pairs. Known edge checks are verified against source. Even a successful boundary verdict is conditional for the target.

The envelope has `schemaVersion`, `tool`, `ok`, `code`, `catalogVersion`, `sourceIdentity`, `message` and `data`. The SDK client negotiated MCP `2025-11-25` and received native structured content plus equivalent JSON text, which Kiro surfaced. Non-OK results use MCP `isError`. Stable codes include `INVALID_INPUT`, `NOT_FOUND`, `UNSUPPORTED`, `INCOMPATIBLE`, `UNVERIFIED`, `ENGINE_ROOT_MISSING`, `STALE_CATALOG`, `CATALOG_INVALID`, `RESULT_LIMIT` and `INTERNAL_ERROR`. Serialized arguments have a 4096-character limit and serialized result envelopes have an 18,000-byte limit per representation. No tool launches shell commands or accepts a file path. Repository-relative evidence names are drawn from the bundled catalog. Absolute paths and input values are omitted from validation errors.

## Catalog grounding and maintenance

[engine.json](../../tools/marrow-runtime-mcp/intelligence/catalog/engine.json) contains schema version 1, catalog version 1.0.0, Timeline API v1, baseline identity, project graph, contracts, capabilities, domain examples, patterns and invariants. Each evidence reference carries a repository-relative path, literal anchor, inclusive line span and source/test kind. Whole-file SHA-256 values are stored once in `sourceHashes` and attached to each result reference. Source tests are evidence of existing coverage. Toolkit protocol test outcomes are recorded separately.

Every factual call checks schema, unique IDs, classification, cross-references, allowlisted source paths, file hashes, line anchors, declarations and literal project/SDK settings. A missing root or stale evidence withholds result facts and lists the problem without exposing absolute paths. The check is textual and does not compile C#, evaluate MSBuild or certify semantic correctness. Whole-file fingerprints are byte-sensitive, including checkout line-ending transformations.

To update a catalog entry after reviewed engine changes, run the validation command above, inspect the reported file and dependent catalog entries, update the assertions, anchors and exact declaration excerpt, and compute that file's new hash. For example:

```sh
shasum -a 256 src/Marrow.Timeline/TimelineEngine.cs
nl -ba src/Marrow.Timeline/TimelineEngine.cs
node tools/marrow-runtime-mcp/intelligence/catalog-validation.mjs
node --test tools/marrow-runtime-mcp/intelligence/tests/intelligence.test.mjs
```

Update the baseline identifiers when moving to a new reviewed engine revision and increment the catalog version. Increment the schema version if consumers must accept a new shape. A hash refresh follows source and assertion review, including tests and project edges. No server path rewrites catalog data.
