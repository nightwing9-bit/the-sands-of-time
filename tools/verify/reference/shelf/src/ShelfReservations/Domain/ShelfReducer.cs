namespace ShelfReservations.Domain;

/// <summary>Pure transition: same state and command always give the same result. No clock, no randomness.</summary>
public static class ShelfReducer
{
    public static ShelfState Apply(ShelfState state, ShelfCommand command) => command switch
    {
        AddStock a when a.Units > 0 => state with { OnHand = state.OnHand + a.Units },
        RemoveStock r when r.Units > 0 && r.Units <= state.Available => state with { OnHand = state.OnHand - r.Units },
        Reserve r when r.Units > 0 && r.Units <= state.Available && !state.Reservations.ContainsKey(r.CustomerId) =>
            state with { Reservations = new Dictionary<string, int>(state.Reservations) { [r.CustomerId] = r.Units } },
        ReleaseReservation r when state.Reservations.ContainsKey(r.CustomerId) =>
            state with { Reservations = state.Reservations.Where(kv => kv.Key != r.CustomerId).ToDictionary(kv => kv.Key, kv => kv.Value) },
        _ => throw new InvalidOperationException("Command rejected by shelf rules."),
    };
}
