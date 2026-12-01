namespace ShelfReservations.Domain;

/// <summary>Authoritative in-memory state of one shelf. Quantities are whole units.</summary>
public sealed record ShelfState(
    string ShelfId,
    int OnHand,
    IReadOnlyDictionary<string, int> Reservations)
{
    public int Reserved => Reservations.Values.Sum();
    public int Available => OnHand - Reserved;

    public static ShelfState Empty(string shelfId) =>
        new(shelfId, 0, new Dictionary<string, int>());
}
