using System.Text.Json;
using Marrow.Timeline;
using ShelfReservations.Domain;

namespace ShelfReservations.Marrow;

internal sealed record ShelfContext(int Schema = 1);

internal sealed class ShelfTransition : IDeterministicTransition<ShelfState, ShelfCommand, ShelfContext>
{
    public ShelfState Apply(ShelfState previous, long position,
        IReadOnlyList<OrderedInput<ShelfCommand>> inputs, ShelfContext pinnedContext)
    {
        if (pinnedContext.Schema != 1)
            throw new InvalidOperationException("Unsupported shelf context.");

        return inputs.Aggregate(previous, (state, input) => ShelfReducer.Apply(state, input.Payload));
    }
}

internal sealed class ShelfCodecs :
    IStateCodec<ShelfState>, IInputCodec<ShelfCommand>, IContextCodec<ShelfContext>
{
    private sealed record StateWire(int Schema, string Shelf, int Stock, ReservationWire[] Reserved);
    private sealed record ReservationWire(string Customer, int Units);
    private sealed record InputWire(int Schema, string Kind, string? Customer, int? Units);

    internal static readonly ShelfCodecs Instance = new();
    internal static readonly TimelineComponents<ShelfState, ShelfCommand, ShelfContext> V1 =
        new(new("shelf-reservations", "v1", "v1", "v1", "v1"), new ShelfTransition(), Instance, Instance, Instance);

    public byte[] EncodeCanonical(ShelfState state) =>
        JsonSerializer.SerializeToUtf8Bytes(new StateWire(1, state.ShelfId, state.OnHand,
            state.Reservations.OrderBy(x => x.Key, StringComparer.Ordinal)
                .Select(x => new ReservationWire(x.Key, x.Value)).ToArray()));

    public byte[] EncodeCanonical(ShelfCommand input) =>
        JsonSerializer.SerializeToUtf8Bytes(input switch
        {
            AddStock a => new InputWire(1, "add", null, a.Units),
            RemoveStock r => new InputWire(1, "remove", null, r.Units),
            Reserve r => new InputWire(1, "reserve", r.CustomerId, r.Units),
            ReleaseReservation r => new InputWire(1, "release", r.CustomerId, null),
            _ => throw new InvalidOperationException("Unsupported shelf command.")
        });

    public byte[] EncodeCanonical(ShelfContext context) => JsonSerializer.SerializeToUtf8Bytes(context);

    ShelfState IStateCodec<ShelfState>.Decode(ReadOnlySpan<byte> bytes)
    {
        var wire = JsonSerializer.Deserialize<StateWire>(bytes);
        if (wire is not { Schema: 1, Reserved: not null } || string.IsNullOrWhiteSpace(wire.Shelf)
            || wire.Stock < 0 || wire.Reserved.Any(r => r is null || string.IsNullOrWhiteSpace(r.Customer) || r.Units <= 0)
            || wire.Reserved.Select(r => r.Customer).Distinct(StringComparer.Ordinal).Count() != wire.Reserved.Length
            || wire.Reserved.Sum(r => (long)r.Units) > wire.Stock)
            throw new JsonException("Invalid shelf state.");

        var state = new ShelfState(wire.Shelf, wire.Stock,
            wire.Reserved.ToDictionary(r => r.Customer, r => r.Units, StringComparer.Ordinal));
        CheckCanonical(bytes, EncodeCanonical(state));
        return state;
    }

    ShelfCommand IInputCodec<ShelfCommand>.Decode(ReadOnlySpan<byte> bytes)
    {
        var wire = JsonSerializer.Deserialize<InputWire>(bytes);
        ShelfCommand command = wire switch
        {
            { Schema: 1, Kind: "add", Customer: null, Units: > 0 } => new AddStock(wire.Units.Value),
            { Schema: 1, Kind: "remove", Customer: null, Units: > 0 } => new RemoveStock(wire.Units.Value),
            { Schema: 1, Kind: "reserve", Units: > 0 } when !string.IsNullOrWhiteSpace(wire.Customer) =>
                new Reserve(wire.Customer, wire.Units.Value),
            { Schema: 1, Kind: "release", Units: null } when !string.IsNullOrWhiteSpace(wire.Customer) =>
                new ReleaseReservation(wire.Customer),
            _ => throw new JsonException("Invalid shelf command.")
        };
        CheckCanonical(bytes, EncodeCanonical(command));
        return command;
    }

    ShelfContext IContextCodec<ShelfContext>.Decode(ReadOnlySpan<byte> bytes)
    {
        var context = JsonSerializer.Deserialize<ShelfContext>(bytes);
        if (context is not { Schema: 1 })
            throw new JsonException("Unsupported shelf context.");
        CheckCanonical(bytes, EncodeCanonical(context));
        return context;
    }

    private static void CheckCanonical(ReadOnlySpan<byte> input, byte[] canonical)
    {
        if (!input.SequenceEqual(canonical))
            throw new JsonException("Noncanonical shelf data.");
    }
}
