using Marrow.Infrastructure.Timeline;
using Marrow.Kernel.Results;
using Marrow.Timeline;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using ShelfReservations.Domain;

namespace ShelfReservations.Marrow;

// A private operator-only proof. The subject is established at composition, not by request data.
internal sealed class ShelfHost : IAsyncDisposable
{
    private static readonly CancellationToken Ct = CancellationToken.None;
    private readonly ServiceProvider provider;
    private readonly ITimelineEngine<ShelfState, ShelfCommand, ShelfContext> engine;
    private readonly string subject;
    private readonly string ownership;

    internal ShelfHost(string connection, string ownership, string subject, int interval, bool historicalVersion = true)
    {
        this.subject = subject;
        this.ownership = ownership;
        var components = ShelfCodecs.V1;
        if (!historicalVersion)
            components = components with { Versions = components.Versions with { ReducerVersion = "v2-test" } };

        var services = new ServiceCollection();
        services.AddSingleton(_ => NpgsqlDataSource.Create(connection));
        services.AddMarrowTimeline([components], interval);
        provider = services.BuildServiceProvider();
        engine = provider.GetRequiredService<ITimelineEngine<ShelfState, ShelfCommand, ShelfContext>>();
    }

    internal async Task<TimelineId> Create(string shelf, string key)
    {
        var id = Require(await engine.CreateSourceAsync(new(subject, ShelfCodecs.V1.Versions,
            ShelfState.Empty(shelf), new ShelfContext(), "shelf-rules-v1", "empty-shelf-v1"), key, Ct));
        Register(id);
        return id;
    }

    internal async Task<VerifiedState<ShelfState>> Append(VerifiedState<ShelfState> projection,
        ShelfCommand command, string intent)
    {
        Own(projection.Timeline);
        var head = Require(await engine.ReplayAsync(projection.Timeline, Ct));
        if (projection.HistoryStatus != HistoryStatus.Recording || head.Status != HistoryStatus.Recording ||
            head.FinalPosition != projection.Position || head.FinalStateHash != projection.StateHash)
            throw new InvalidOperationException("Shelf projection is not appendable.");

        if (command is AddStock add && (long)add.Units + projection.State.OnHand > int.MaxValue)
            throw new InvalidOperationException("Stock exceeds shelf capacity.");
        _ = ShelfReducer.Apply(projection.State, command);
        var key = $"{projection.Timeline.Value:N}/append/{intent}";
        var step = new StepRecord<ShelfCommand>(head.FinalPosition + 1, [new(key, 0, command)]);
        var receipt = Require(await engine.AppendAsync(projection.Timeline, head.FinalPosition, step, key, Ct));
        return Require(await Restore(receipt.Timeline, receipt.Position));
    }

    internal Task<Result<VerifiedState<ShelfState>, TimelineError>> Restore(TimelineId id, long position)
    {
        Own(id);
        return engine.RestoreAsync(id, position, Ct);
    }

    internal Task<Result<VerifiedReplay<ShelfState>, TimelineError>> Replay(TimelineId id)
    {
        Own(id);
        return engine.ReplayAsync(id, Ct);
    }

    internal Task<Result<CompletionReceipt, TimelineError>> Complete(TimelineId id, long head)
    {
        Own(id);
        return engine.CompleteAsync(id, head, Ct);
    }

    internal async Task<TimelineId> Fork(TimelineId source, long position, CompletionReceipt receipt, string key)
    {
        Own(source);
        var replay = Require(await Replay(source));
        if (receipt.Timeline != source || receipt.Status != HistoryStatus.Verified ||
            replay.Status != receipt.Status || replay.FinalPosition != receipt.FinalPosition ||
            replay.FinalStateHash != receipt.FinalStateHash || replay.LastRecordHash != receipt.LastRecordHash)
            throw new InvalidOperationException("Source completion receipt mismatch.");

        var child = Require(await engine.ForkAsync(source, position, $"{source.Value:N}/fork/{key}", new(), Ct));
        Register(child);
        return child;
    }

    internal Task<Result<IReadOnlyList<AlignedState<ShelfState>>, TimelineError>> Compare(
        TimelineId source, TimelineId alternate, IReadOnlyList<long> positions)
    {
        Own(source);
        Own(alternate);
        return engine.CompareAlignedAsync(source, alternate, positions, Ct);
    }

    private string OwnerPath(TimelineId id) => Path.Combine(ownership, id.Value.ToString("N"));

    private void Register(TimelineId id)
    {
        var path = OwnerPath(id);
        if (!File.Exists(path))
        {
            var temporary = Path.Combine(ownership, Guid.NewGuid().ToString("N"));
            try
            {
                File.WriteAllText(temporary, subject);
                try { File.Move(temporary, path); }
                catch (IOException) when (File.Exists(path)) { }
            }
            finally { File.Delete(temporary); }
        }
        Own(id);
    }

    private void Own(TimelineId id)
    {
        var path = OwnerPath(id);
        if (!File.Exists(path) || File.ReadAllText(path) != subject)
            throw new UnauthorizedAccessException("Shelf history is unavailable to this subject.");
    }

    internal static T Require<T>(Result<T, TimelineError> result) =>
        result.IsSuccess ? result.Value : throw new InvalidOperationException(result.Error.ToString());

    public ValueTask DisposeAsync() => provider.DisposeAsync();
}
