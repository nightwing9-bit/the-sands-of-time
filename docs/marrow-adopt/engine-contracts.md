# Engine contracts and dependency boundary

The source targets `net10.0` and pins SDK `10.0.402` with `latestFeature` roll forward. The solution groups core, Infrastructure, domain and domain-contract assemblies, API/Realtime/Worker composition, and independent test projects. The dependency graph and package pins are in the Intelligence catalog. The engine operates independently of the existing domain implementations and hosts. [SDK pin](../../global.json) · [Solution](../../TheSandsOfTime.slnx) · [Architecture tests](../../tests/Architecture/ModuleArchitectureTests.cs)

| Assembly | Actual boundary | Adoption dependency |
|---|---|---|
| Marrow.Kernel | Base class library only. Supplies typed `Result<TValue,TError>`, canonical binary helpers and other shared primitives. | Transitive from Timeline. Reference directly when intentionally compiling against Kernel primitives. |
| Marrow.Timeline | Public lifecycle, history model, transition/codecs and version registration. References Kernel and no external package. `PersistentTimelineEngine`, persistence port and checkpoint records are internal. | Minimal project reference for domain-facing contracts. |
| Marrow.Infrastructure | Friend of Timeline. Supplies the shipped PostgreSQL implementation and public DI extension. References both core projects, Microsoft.AspNetCore.App, Npgsql 10.0.3, JwtBearer 10.0.14 and StackExchange.Redis 3.4.31. | Reference in the composition project for the shipped engine. Timeline operations use PostgreSQL and do not themselves require Redis, auth middleware or realtime. |
| GhostLap, Revenant and domain contracts | Domain logic, adapter types, project-specific wire shapes and persistence. Each domain references its contract assembly, Kernel and Timeline. | Existing examples. No target requirement to reference them. |
| Hosts.Api, Hosts.Realtime, Hosts.Worker | Executable composition and domain policies. | Example wiring for the target's own host. |
| `@sands/contracts`, Timeline UI | Typed application wire contracts and a shared presentation adapter/scrubber. | Optional frontend references subject to target compatibility. |

[Timeline project](../../src/Marrow.Timeline/Marrow.Timeline.csproj) · [Infrastructure project](../../src/Marrow.Infrastructure/Marrow.Infrastructure.csproj) · [UI adapter](../../web/packages/timeline-ui/src/adapter.ts)

The exact public v1 lifecycle in `Marrow.Timeline` is:

```csharp
public interface ITimelineEngine<TState, TInput, TContext>
{
    Task<Result<TimelineId, TimelineError>> CreateSourceAsync(
        CreateSourceRequest<TState, TContext> source, string operationKey, CancellationToken ct);
    Task<Result<AppendReceipt, TimelineError>> AppendAsync(
        TimelineId history, long expectedLastPosition, StepRecord<TInput> nextStep,
        string operationKey, CancellationToken ct);
    Task<Result<CompletionReceipt, TimelineError>> CompleteAsync(
        TimelineId history, long expectedLastPosition, CancellationToken ct);
    Task<Result<VerifiedState<TState>, TimelineError>> RestoreAsync(
        TimelineId history, long position, CancellationToken ct);
    Task<Result<VerifiedReplay<TState>, TimelineError>> ReplayAsync(
        TimelineId history, CancellationToken ct);
    Task<Result<TimelineId, TimelineError>> ForkAsync(
        TimelineId source, long forkPosition, string operationKey,
        TContext pinnedBranchContext, CancellationToken ct);
    Task<Result<IReadOnlyList<AlignedState<TState>>, TimelineError>> CompareAlignedAsync(
        TimelineId source, TimelineId alternative, IReadOnlyList<long> positions,
        CancellationToken ct);
}
```

`IDeterministicTransition<TState,TInput,TContext>.Apply(TState previous, long position, IReadOnlyList<OrderedInput<TInput>> inputs, TContext pinnedContext)` returns `TState`. The three codecs take their respective state, input or context in `EncodeCanonical` and receive a `ReadOnlySpan<byte>` in `Decode`. Domain adapters provide the shape and implement all four interfaces. `TimelineComponents` pairs them with a `TimelineVersionKey`. The immutable `TimelineVersionRegistry` implements exact-key resolution. [Lifecycle](../../src/Marrow.Timeline/TimelineEngine.cs) · [Transition and codecs](../../src/Marrow.Timeline/Codecs.cs) · [Versioning](../../src/Marrow.Timeline/Versioning.cs)

Use `inspect_engine_contracts` for the exact public types and internal contrast points, including `ITimelineStore` and `StoredCheckpoint`. To instantiate the shipped implementation, compose via `AddMarrowTimeline<TState,TInput,TContext>`. It uses positive checkpoint spacing, a registry of every required version and a pre-provisioned PostgreSQL schema. The optional data source factory receives the provider at singleton creation. Read actor identity and authorization at the host boundary and keep request values in scoped handlers or operation inputs. [DI registration](../../src/Marrow.Infrastructure/Timeline/TimelineServiceCollectionExtensions.cs) · [Journal migration](../../scripts/db/migrations/marrow_timeline/0001_timeline_journal.sql) · [Internal store port](../../src/Marrow.Timeline/Internal/ITimelineStore.cs)

The reviewed project ships no published Marrow NuGet distribution, external SDK packaging, native JavaScript/Python bindings, provider plug-in or generic Marrow engine service. Existing application endpoints are domain-specific.
