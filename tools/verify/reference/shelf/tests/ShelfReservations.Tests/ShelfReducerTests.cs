using ShelfReservations.Domain;
using Xunit;

public class ShelfReducerTests
{
    [Fact]
    public void Reserve_cannot_exceed_available_units()
    {
        var s = ShelfReducer.Apply(ShelfState.Empty("s"), new AddStock(3));
        Assert.Throws<InvalidOperationException>(() => ShelfReducer.Apply(s, new Reserve("c", 4)));
    }
}
