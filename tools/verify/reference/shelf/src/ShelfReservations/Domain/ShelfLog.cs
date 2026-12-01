namespace ShelfReservations.Domain;

/// <summary>Append-only ordered command log for one shelf. Sequence starts at 1 and is gap-free.</summary>
public sealed class ShelfLog
{
    private readonly List<LoggedCommand> _entries = new();
    public string ShelfId { get; }
    public ShelfLog(string shelfId) => ShelfId = shelfId;
    public IReadOnlyList<LoggedCommand> Entries => _entries;

    public ShelfState Current { get; private set; } = default!;
    public ShelfLog Start() { Current = ShelfState.Empty(ShelfId); return this; }

    public LoggedCommand Append(ShelfCommand command)
    {
        var next = ShelfReducer.Apply(Current, command);
        var logged = new LoggedCommand(_entries.Count + 1, command);
        _entries.Add(logged);
        Current = next;
        return logged;
    }
}
