# Integration patterns

Use `get_integration_requirements` and `recommend_adapter_pattern` on an evidence-backed target profile. Combine P04 or P05 with an architecture pattern when the history calls for it. The results take the supplied profile as a premise.

## P01 · Direct compatible C#/.NET

Use `Marrow.Timeline` for the domain boundary and `Marrow.Infrastructure` for shipped runtime composition. Kernel arrives transitively. Map target state, input and context to `IDeterministicTransition` and the three canonical codec interfaces. Supply version registrations through `AddMarrowTimeline` and use the [engine lifecycle](engine-contracts.md) to commit genesis, append, complete, restore and fork. Provision a separate PostgreSQL data source/schema and choose checkpoint spacing by coordinate. Document application-side authorization, write/capture transactions, child identities, retention and idempotency. Verify exact reconstruction and checkpoint equivalence before exposing restored state.

Use one Infrastructure singleton per closed shape with a long-lived data source and share-safe adapters. Resolve request identity and request-scoped dependencies in endpoints or scoped handlers. Supply request values as operation inputs. Enable scope validation and include a composition test that actually resolves the engines and exercises any data-source factory. Scope validation catches captive dependencies from root resolution, but build-time validation alone does not exercise arbitrary factory bodies. This recommendation combines the source registration with public DI guidance. [Registration](../../src/Marrow.Infrastructure/Timeline/TimelineServiceCollectionExtensions.cs) · [Microsoft ASP.NET Core 10.0 DI](https://learn.microsoft.com/en-us/aspnet/core/fundamentals/dependency-injection?view=aspnetcore-10.0) · [.NET DI guidelines](https://learn.microsoft.com/en-us/dotnet/core/extensions/dependency-injection/guidelines)

Stage 07 consulted Context7 through Kiro on public ASP.NET Core and .NET DI lifetimes, scope validation and singleton thread safety. Context7 returned docs from `/dotnet/aspnetcore.docs` and `/dotnet/docs` and explicitly fell back to their current indexes for requests specifying version `10.0`. Microsoft Learn's ASP.NET Core 10.0 view corroborated the request-scope guidance. The tagged .NET 10.0.0 sources independently confirmed root-cache locking and the call-site validator's treatment of factories. Context7 received only the public framework questions. [.NET 10.0.0 singleton resolution](https://github.com/dotnet/runtime/blob/v10.0.0/src/libraries/Microsoft.Extensions.DependencyInjection/src/ServiceLookup/CallSiteRuntimeResolver.cs#L66) · [.NET 10.0.0 call-site validation](https://github.com/dotnet/runtime/blob/v10.0.0/src/libraries/Microsoft.Extensions.DependencyInjection/src/ServiceLookup/CallSiteValidator.cs#L99)

## P02 · Frontend with a .NET authority

Apply P01 on the backend. Expose only application-meaningful operations through typed HTTP/realtime contracts. Include history/branch identity, allowed coordinates, server-confirmed response coordinates, typed errors and fork idempotency. Abort or discard obsolete seek results. A frontend may use the existing scrubber pattern or its own equivalent aligned to server coordinates. Use canonical decimal strings for the existing Int64 position convention to avoid JavaScript precision loss. [Browser adapter](../../web/packages/timeline-ui/src/adapter.ts) · [Position contract](../../web/packages/contracts/src/position.ts)

## P03 · Proposed service boundary for Node, Python or another runtime

Host the C# shape and shipped PostgreSQL engine in a new .NET service or process if target requirements permit it. Design ownership and capture between the current application and service, authentication and tenant isolation, serialization/pinned wire schemas, retry/concurrency ordering, stable operation keys, partial commit handling, version retention, error translation and comparison contracts. The baseline contains no generic Marrow service or native language binding. Existing domain APIs are examples of composition only.

## P04 · Existing ordered history

Audit genesis, mutation coverage, partitioning, ordering, identifiers and producer/schema versions. A timestamp can carry business meaning, while the engine needs a contiguous logical sequence. Map an append-only stream into canonical steps and prove replay equivalence on representative prefixes before using older data. Preserve historical interpretation and explicit gaps.

## P05 · Mutable CRUD

Identify every authoritative write path and choose a transactional capture or other durable consistency boundary. Establish a complete genesis snapshot at a known coordinate and define deterministically ordered changes, stable input IDs, payload versions, checkpoints and the semantics of child writes. Exercise partial failure, concurrent writes, duplicate capture and out-of-band mutations. Record the earliest restorable coordinate that the evidence supports. An initial snapshot will not recover earlier states when the requisite history is missing.

## P06 · Unsupported or insufficient evidence

Keep the design decision open until runtime, authority, mutation paths, history, coordinates, persistence and intended features are established. Verify framework compatibility explicitly. A target unable to support the shipped PostgreSQL path needs a separate data store plan or engine extension because the existing persistence seam is internal. Record evidence that would unblock the decision in the [Stage 08 contract](adoption-contract.md).
