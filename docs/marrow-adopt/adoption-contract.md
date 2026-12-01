# Stage 08 adoption contract

The [native Stage 08 workflow](workflow.md) uses this contract to plan a personalized Kiro specification. Values are backed by target-relative source references. Use null, `unknown` or explicit unresolved entries when evidence is incomplete. A suggested pattern remains conditional until reviewed against the target.

## Cartographer output

Use a JSON object with `schemaVersion: 1`, `runId`, `targetId`, `summary` and these fields. Subsequent handoffs also carry `previousSha256` from the preceding receipt.

| Field | Shape and required evidence |
|---|---|
| `profile` | Optional bounded fields accepted by the [Intelligence tools](intelligence-mcp.md#tool-schemas). Include observed values only, or set supported unknown values. |
| `runtime` | `[{component, language, framework, version, evidenceIds}]` for actual runtime and manifest pins. |
| `layers` | `[{id, responsibility, dependencies, evidenceIds}]` including frontend/backend and composition. |
| `authority` | `{owner, stateModel, mutationPaths, evidenceIds}` with actor/tenant model and all known write entry points. |
| `history` | `{initialState, eventOrInputShape, completeness, partition, ordering, coordinate, evidenceIds}`. Note capture holes and the first recoverable coordinate. |
| `storage` | `{provider, transactionBoundary, capture, concurrency, retryIdentity, evidenceIds}`. |
| `versions` | `{state, input, context, transition, compatibility, evidenceIds}`. |
| `goals` | `[{feature, domainMeaning, acceptanceCondition, evidenceIds}]`. |
| `evidence` | `[{id, path, symbol, lines, observation}]` with stable target-relative locations. |
| `unknowns` | `[{field, why, evidenceNeeded}]`. |

Target-specific names and source observations stay in the local handoff. Send only the `profile` projection to recommendation tools and public framework questions to Context7.

## Architecture and adapter output

The Architect emits `{schemaVersion, primaryPattern, additionalPatterns, reusedProjects, reusedContracts, dependencyProposal, dependencyVerdict, adaptedComponents, newAdapters, newInfrastructure, historyModel, domainGaps, unsupported, invariantIds, risks, unknowns, targetEvidenceIds, engineReferences, engineCatalogVersion, context7}`. The dependency proposal follows `verify_dependency_boundary`; the verdict retains its code and the recognized graph. Cite public contract IDs in `reusedContracts` and public contract or capability IDs in `engineReferences`. Include exact service scope and ownership for P03, capture and backfill boundaries for P04/P05, or explicit evidence needed for P06.

The Adapter Designer extends the decision with `{stateShape, inputShape, contextShape, transitionRules, coordinates, ordering, checkpointPolicy, versionRegistration, restoreContract, forkPolicy, comparisonSemantics, persistence, authorization, retryAndConcurrency, errors, testScenarios, targetEvidenceIds, engineReferences, unknowns}`. Tie each design decision to relevant source or a labeled proposal. Keep hypothetical adapter calls tied to existing contract names.

The Spec Composer drafts native requirements, design and tasks and a companion blueprint. The helper validates and publishes them to the run’s allocated target spec directory. Requirements include objective acceptance conditions. Design traces API and dependency references, separately lists new work, and preserves relevant Kiro configuration. Tasks link to requirements and order implementation/verification dependencies. The Temporal Auditor emits `{attempt, verdict, specSha256, findings:[{id, severity, claim, evidence, invariantIds, affected, requiredCorrection, status}], coverage:[{invariantId, state, evidence}], residualUnknowns}`. Stage 08 coverage uses state `proposed`.

## Agent resource and tool bindings

Bind manual steering explicitly in custom agent `resources` using `file://.kiro/steering/<name>.md`. Keep tool visibility narrow and feature-design-only for this workflow.

| Native agent | Intelligence tools and Context7 | Steering and local resources | Inputs and minimum authority |
|---|---|---|---|
| `application-cartographer` | `list_capabilities` to interpret temporal goals. | `marrow-adoption`, this contract and MCP schema. | Read-only target manifests, composition, mutation and persistence source. Emit Cartographer JSON. |
| `marrow-architect` | `list_capabilities`, `get_integration_requirements`, `recommend_adapter_pattern`, `verify_dependency_boundary`, `inspect_domain_adapters`. Context7 for public runtime/DI/transport behavior. | `marrow-adoption`, `marrow-domain-adapter-architecture`, integration patterns and engine contracts. | Read Cartographer profile and cited target facts. Emit the private architecture handoff without application edits. |
| `domain-adapter-designer` | `inspect_engine_contracts`, `inspect_domain_adapters`, `inspect_history_model`, `get_invariant_catalog`. | `marrow-domain-adapter-architecture`, `marrow-temporal-verification`, engine contracts, history and invariants. | Read target state/input/mutation evidence and architecture. Emit design details without modifying the application. |
| `spec-composer` | `inspect_engine_contracts`, `get_invariant_catalog`. | `marrow-adoption` and this contract. | Read architecture, adapter decisions and local Kiro specs. Permit writes only to the selected spec artifacts. |
| `temporal-auditor` | `verify_dependency_boundary`, `inspect_engine_contracts`, `inspect_history_model`, `get_invariant_catalog`. | `marrow-temporal-verification`, `marrow-domain-adapter-architecture`, history and invariant resources. | Read-only target evidence and produced specification. Emit independent verdict and required corrections. |

The knowledge layer checks the reviewed Marrow baseline and describes evidence gaps. It cannot inspect target projects, infer missing historical inputs, verify an external dependency graph, prove semantic compatibility or attest unexecuted tests. Stage 09's distribution requirements are in the [MCP operating guide](intelligence-mcp.md).
