namespace ShelfReservations.Domain;

/// <summary>Every state change is one of these commands. Sequence numbers are assigned by ShelfLog.</summary>
public abstract record ShelfCommand;
public sealed record AddStock(int Units) : ShelfCommand;
public sealed record Reserve(string CustomerId, int Units) : ShelfCommand;
public sealed record ReleaseReservation(string CustomerId) : ShelfCommand;
public sealed record RemoveStock(int Units) : ShelfCommand;

public sealed record LoggedCommand(long Sequence, ShelfCommand Command);
